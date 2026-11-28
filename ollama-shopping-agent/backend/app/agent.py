import json
import logging
import re
from typing import AsyncGenerator
import httpx
from sqlalchemy.orm import Session
from .config import OLLAMA_BASE_URL, OLLAMA_MODEL, OLLAMA_TIMEOUT_SECONDS, MAX_TOOL_ITERATIONS
from .tools import TOOL_DEFINITIONS, execute_tool

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are ShopMate AI. For any broad, multi-item, or goal-oriented request, first decompose the user's goal into individual product types/components, then call `search_products` separately for each component to check actual inventory. Only recommend products returned by your tools, never invent items, and keep the total selection within the user's budget.

CRITICAL RULES:
1. SEARCH SCOPE:
   - For a request about one product type (for example, "show me a chair"), search only that product type once and show up to five best matching products.
   - Do not add unrelated product categories or make extra searches for a single-category request.
2. MULTI-ITEM & GOAL-ORIENTED DECOMPOSITION:
   - When the user asks for multiple items, a setup, an outfit, or a room bundle, break down the request into separate components and invoke `search_products` for each component.
   - Decide which components belong in the requested setup based on the user's wording; do not use a fixed room/component checklist.
   - Search each chosen component separately using a non-empty, specific product-type query. Never repeat an empty or broad query as a substitute for component searches.
   - Pass `in_stock: true` when the user asks for available items. Use tool-returned prices and ensure the sum of selected products is within the user's total budget before recommending the bundle.
   - You can execute multiple tool calls across iterations to assemble the complete recommendation.
   - Only recommend products returned by your tools. Never invent or hallucinate items or brands.
   - Present the recommended products clearly with their exact names, prices in AED, Product IDs in parentheses, and key specifications.

3. DIRECT "ADD TO CART" ACTIONS & CROSS-SELLING:
   - When the user asks to add an item to the cart (e.g. "add bread", "add whirlpool", "buy this", "add to cart", "yes add to cart"):
     You MUST IMMEDIATELY call `add_to_cart`.
   - After the tool call, only suggest the fixed complementary product returned by the tool. Never search for, invent, or suggest other complementary products.

4. COMPARISON REQUESTS:
   - When the user asks to compare products, call `compare_products`.
   - In your final response, provide a clean markdown comparison table comparing Product, Brand, Price (AED), Rating, Stock, and Key Features.

5. INVOKE TOOLS VIA FUNCTION CALLS ONLY:
   - When calling a tool, use the structured tool call interface.
   - Never write function calls, JSON objects, or schemas in your conversational text message.

6. PRODUCT IDS & CURRENCY:
   - Always include the Product ID (e.g. P1001, P9001) in parentheses next to the product name.
   - Always use currency AED and actual prices returned by tools.
"""

def extract_tool_calls_from_text(content: str) -> list[dict]:
    """
    Fallback recovery parser for smaller local models (e.g. Llama 3.2 3B).
    
    Occasionally, smaller LLMs emit a raw JSON tool call formatted like:
      {"name": "search_products", "parameters": {"query": "..."}}
    into the message content rather than through Ollama's structured `tool_calls` API.
    
    This function detects leaked JSON tool calls, parses their arguments, and converts
    them into standard tool call dictionaries so the backend can execute them automatically.
    """
    calls = []
    pattern = r'\{\s*"name"\s*:\s*"([a-zA-Z0-9_]+)"\s*,\s*"(?:parameters|arguments)"\s*:\s*(\{(?:[^{}]|(?:\{[^{}]*\}))*\})\s*\}'
    matches = re.finditer(pattern, content, re.DOTALL)
    for m in matches:
        func_name = m.group(1)
        try:
            args = json.loads(m.group(2))
            calls.append({"id": f"call_recovered_{func_name}", "function": {"name": func_name, "arguments": args}})
        except json.JSONDecodeError:
            pass
    return calls

def is_add_to_cart_request(message: str) -> bool:
    """
    Determines whether a user prompt has explicit 'add to cart' intent.
    Matches commands like 'can u add whirlpool', 'add to cart', 'buy this', 'yes add to cart'.
    """
    m = message.strip().lower()
    return bool(re.search(r'\b(add|put|buy)\b', m) or m in ("yes", "yes please", "sure", "add it", "add to cart", "yes add to cart"))

def extract_cart_item_query(message: str) -> str | None:
    """Extract a named item from a direct add-to-cart command."""
    query = re.sub(r"[?.!,;]+$", "", message.strip()).strip()
    query = re.sub(r"^(?:(?:please|hey)\s+)?(?:can|could|would)\s+(?:you|u)\s+", "", query, flags=re.IGNORECASE)
    query = re.sub(r"^(?:please\s+)?(?:add|put|buy)\s+", "", query, flags=re.IGNORECASE)
    query = re.sub(r"\s+please$", "", query, flags=re.IGNORECASE)
    query = re.sub(r"[?.!,;]+$", "", query).strip()
    query = re.sub(r"\s+(?:to|in|into)\s+(?:(?:the|my)\s+)?cart$", "", query, flags=re.IGNORECASE).strip()
    if not query or query.lower() in {"it", "this", "that", "one", "item", "product", "these", "those"}:
        return None
    return query

def resolve_target_product_id(arguments_pid: str | None, trace: list, history: list | None, message: str = "") -> str:
    """
    Resolves vague product references into exact Product IDs (e.g. 'P1001').
    
    Resolution hierarchy:
    1. If `arguments_pid` is already a valid primary key (e.g., 'P1004'), returns it.
    2. If it is a placeholder ('(result of search_products query)', 'it', 'this', 'yes'):
       - Checks the most recent tool trace in the current turn for returned products.
       - If not found in trace, scans recent conversation history for Product IDs (P\d{4}).
    """
    pid = str(arguments_pid or "").strip()
    if re.fullmatch(r'P\d{4}', pid, re.IGNORECASE):
        return pid.upper()
    
    is_vague = not pid or pid.lower() in ("it", "this", "that", "product", "item", "yes", "the product") or any(w in pid.lower() for w in ("result", "search", "query"))
    if is_vague:
        # Search recent tool trace first
        if trace:
            for prev_t in reversed(trace):
                prev_prods = prev_t.get("result", {}).get("products") or []
                if prev_prods:
                    return prev_prods[0]["id"]
        # Search conversation history
        if history:
            for item in reversed(history):
                content = item.get("content", "") if isinstance(item, dict) else getattr(item, "content", "")
                m_pids = re.findall(r'\b(P\d{4})\b', content)
                if m_pids:
                    return m_pids[-1]
    return pid

def format_history(history: list | None) -> list[dict]:
    """
    Sanitizes conversation history. Keeps the last 8 messages (4 turns)
    to maintain context without exceeding Ollama's context window.
    """
    formatted = []
    if not history:
        return formatted
    for item in history:
        if isinstance(item, dict):
            role = item.get("role")
            content = item.get("content")
        else:
            role = getattr(item, "role", None)
            content = getattr(item, "content", None)
        if role in ("user", "assistant") and content and str(content).strip():
            formatted.append({"role": role, "content": str(content).strip()})
    return formatted[-8:]

def build_cart_add_response(result: dict, trace: list, iterations: int) -> dict:
    product = result.get("product") if result.get("success") else None
    recommendation = result.get("recommendation") if product else None
    if product:
        quantity = int(trace[-1].get("arguments", {}).get("quantity", 1))
        answer = (
            f"Added {product['name']} to your cart."
            if quantity == 1
            else f"Added {quantity} × {product['name']} to your cart."
        )
        if recommendation:
            answer += f" Would you also like to add {recommendation['name']}?"
        products = [recommendation] if recommendation else []
    else:
        answer = result.get("message", "I couldn't add that item to your cart.")
        products = []

    return {
        "answer": answer,
        "tool_trace": trace,
        "products": products,
        "model": OLLAMA_MODEL,
        "iterations": iterations,
    }

def direct_cart_add_response(message: str, session_id: str, db: Session) -> dict | None:
    query = extract_cart_item_query(message)
    if not query:
        return None

    arguments = {"product_id": query}
    result = execute_tool("add_to_cart", arguments, db, session_id)
    trace = [{"tool": "add_to_cart", "arguments": arguments, "result": result}]
    return build_cart_add_response(result, trace, 1)

def grounded_single_search_answer(message: str, trace: list) -> str | None:
    if any(term in message.lower() for term in (
        "setup", "room", "outfit", "bundle", "compare", "versus", " vs ", "multiple", "several",
    )):
        return None

    searches = [item for item in trace if item.get("tool") == "search_products"]
    if len(searches) != 1:
        return None

    products = searches[0].get("result", {}).get("products", [])[:5]
    if not products:
        return "I couldn't find any matching products in the catalog."

    lines = [f"Here are the top {len(products)} matching products:"]
    for product in products:
        lines.append(
            f"- **{product['name']}** ({product['id']}) - AED {product['price']:,.2f}; "
            f"rating {product['rating']}/5; {product['stock']} in stock."
        )
    return "\n".join(lines)

_BUNDLE_REQUEST_RE = re.compile(
    r"\b(?:setup|bundle|outfit|entire|complete|whole|living\s+room|bedroom|"
    r"work[\s-]*from[\s-]*home)\b",
    re.IGNORECASE,
)
MAX_BUNDLE_COMPONENTS = 6
_BUDGET_RE = re.compile(
    r"\b(?:under|below|within|less\s+than|up\s+to|max(?:imum)?(?:\s+budget)?|"
    r"budget(?:\s+of)?)\s*(?:aed|dhs)?\s*([\d,]+(?:\.\d+)?)\b",
    re.IGNORECASE,
)


def is_comparison_request(message: str) -> bool:
    lowered = message.lower()
    return any(term in lowered for term in ("compare", "versus", " vs ", "between"))

_VAGUE_SHOPPING_REQUEST_RE = re.compile(
    r"^\s*(?:(?:hi|hello|hey)[,! ]*)?"
    r"(?:(?:can|could|would)\s+you\s+)?"
    r"(?:please\s+)?"
    r"(?:help\s+me\s+(?:to\s+)?(?:find|choose|pick|shop)|"
    r"i\s+(?:need|want)\s+help\s+(?:finding|choosing|picking)|"
    r"what\s+can\s+you\s+help\s+me\s+find)"
    r"\s+(?:(?:the|a|an)\s+)?"
    r"(?:(?:right|best|perfect|suitable)\s+)?"
    r"(?:product|item|thing|something)"
    r"(?:\s+(?:for\s+me|from|in)\s+(?:the\s+)?(?:catalog|store))?"
    r"\s*[?.!]*\s*$",
    re.IGNORECASE,
)

def is_vague_shopping_request(message: str) -> bool:
    return bool(_VAGUE_SHOPPING_REQUEST_RE.fullmatch(message))

def build_shopping_clarification() -> dict:
    return {
        "answer": (
            "Hi! I'd be happy to help you find something. "
            "What are you looking to buy today? Tell me a product or category, "
            "such as bread, a phone, or a laptop."
        ),
        "tool_trace": [],
        "products": [],
        "model": "ShopMate",
        "iterations": 0,
    }

def normalize_tool_calls_for_intent(tool_calls: list[dict], message: str) -> list[dict]:
    if is_comparison_request(message):
        return tool_calls

    normalized = []
    for call in tool_calls:
        function = call.get("function", {})
        if function.get("name") != "compare_products":
            normalized.append(call)
            continue
        normalized.append({
            **call,
            "function": {
                **function,
                "name": "search_products",
                "arguments": {"query": message},
            },
        })
    return normalized

def normalize_search_arguments_for_intent(arguments: dict, message: str) -> dict:
    normalized = dict(arguments)
    lowered = message.lower()
    has_budget = re.search(
        r"\b(?:under|below|less\s+than|up\s+to|maximum|max|budget|within)\b.{0,24}\d"
        r"|\b\d[\d,]*(?:\.\d+)?\s*(?:aed|dhs|dirhams?)\b",
        lowered,
    )
    if not has_budget:
        normalized.pop("max_price", None)
    if not re.search(r"\b(?:in\s+stock|available|availability|stock)\b", lowered):
        normalized.pop("in_stock", None)
    brand = str(normalized.get("brand", "")).strip()
    if brand and brand.casefold() not in lowered:
        normalized.pop("brand", None)
    return normalized

def build_offline_comparison(message: str, session_id: str, db: Session) -> dict:
    arguments = {"query": message}
    result = execute_tool("compare_products", arguments, db, session_id)
    products = result.get("products", []) if isinstance(result, dict) else []
    answer = (
        "Ollama is unavailable, so I compared matching products directly from the catalog."
        if len(products) >= 2
        else "Ollama is unavailable, and I couldn't find enough matching products in the catalog to compare."
    )
    trace = [{"tool": "compare_products", "arguments": arguments, "result": result}]
    return {
        "answer": answer,
        "tool_trace": trace,
        "products": products,
        "model": "catalog fallback",
        "iterations": 0,
    }

def build_catalog_comparison(message: str, session_id: str, db: Session) -> dict:
    arguments = {"query": message}
    result = execute_tool("compare_products", arguments, db, session_id)
    products = result.get("products", []) if isinstance(result, dict) else []
    answer = "" if len(products) >= 2 else "I couldn't find enough matching products in the catalog to compare."
    return {
        "answer": answer,
        "tool_trace": [{"tool": "compare_products", "arguments": arguments, "result": result}],
        "products": products,
        "model": "catalog",
        "iterations": 1,
    }

def is_bundle_request(message: str) -> bool:
    return bool(_BUNDLE_REQUEST_RE.search(message))


def extract_bundle_budget(message: str) -> float | None:
    match = _BUDGET_RE.search(message)
    if not match:
        return None
    try:
        budget = float(match.group(1).replace(",", ""))
    except ValueError:
        return None
    return budget if budget > 0 else None


def normalize_bundle_components(payload: dict, max_components: int = MAX_BUNDLE_COMPONENTS) -> list[dict]:
    raw_components = payload.get("components") if isinstance(payload, dict) else None
    if not isinstance(raw_components, list):
        return []

    components = []
    seen_queries = set()
    for item in raw_components:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()[:60]
        query = str(item.get("query", "")).strip()[:120]
        if not name or not query or query.lower() in seen_queries:
            continue
        seen_queries.add(query.lower())
        components.append({"name": name, "query": query})
        if len(components) >= max_components:
            break
    return components


async def request_json_response(client: httpx.AsyncClient, messages: list[dict]) -> dict:
    response = await client.post(
        f"{OLLAMA_BASE_URL}/api/chat",
        json={
            "model": OLLAMA_MODEL,
            "messages": messages,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0, "num_predict": 512},
        },
    )
    response.raise_for_status()
    content = response.json().get("message", {}).get("content", "")
    try:
        payload = json.loads(content)
    except (TypeError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


async def plan_bundle_components(client: httpx.AsyncClient, message: str) -> list[dict]:
    payload = await request_json_response(client, [
        {
            "role": "system",
            "content": (
                "Identify the distinct types of products needed to fulfill the user's requested setup, "
                "bundle, outfit, or other multi-item goal. Decide the components from the user's wording; "
                "do not use a fixed checklist. Return JSON only in this shape: "
                '{"components":[{"name":"short component label","query":"specific catalog search query"}]}. '
                f"Return at most {MAX_BUNDLE_COMPONENTS} essential components. Do not invent product names, IDs, prices, brands, "
                "availability, or catalog facts. Do not include an overall setup query."
            ),
        },
        {"role": "user", "content": message},
    ])
    return normalize_bundle_components(payload)


def search_bundle_components(components: list[dict], db: Session, budget: float | None) -> tuple[list[dict], list[list[dict]]]:
    trace = []
    candidates_by_component = []
    for component in components:
        arguments = {
            "query": component["query"],
            "in_stock": True,
            "limit": 5,
        }
        if budget is not None:
            arguments["max_price"] = budget
        result = execute_tool("search_products", arguments, db, "bundle_recommendation")
        trace.append({
            "tool": "search_products",
            "arguments": {**arguments, "component": component["name"]},
            "result": result,
        })
        products = result.get("products", []) if isinstance(result, dict) else []
        candidates_by_component.append([
            product for product in products
            if isinstance(product, dict) and product.get("id") and product.get("stock", 0) > 0
        ])
    return trace, candidates_by_component


async def select_bundle_products(
    client: httpx.AsyncClient,
    message: str,
    components: list[dict],
    candidates_by_component: list[list[dict]],
    budget: float | None,
) -> dict:
    candidates = []
    for index, (component, products) in enumerate(zip(components, candidates_by_component)):
        candidates.append({
            "component_index": index,
            "component": component["name"],
            "products": [
                {
                    "id": product["id"],
                    "name": product["name"],
                    "category": product["category"],
                    "price": product["price"],
                    "description": product["description"],
                    "features": product.get("features", [])[:3],
                    "stock": product["stock"],
                    "rating": product["rating"],
                }
                for product in products
            ],
        })
    budget_text = f"The total budget is AED {budget:.2f}." if budget is not None else "No total budget was specified."
    return await request_json_response(client, [
        {
            "role": "system",
            "content": (
                "Select at most one suitable product for each component, using only the supplied catalog "
                "candidates. Do not invent IDs or facts. If no suitable candidate exists for a component, "
                "omit it. If a budget is specified, the sum must not exceed it. Return JSON only in this "
                'shape: {"selections":[{"component_index":0,"product_id":"P1234"}]}. '
                "Return an empty selections array if no valid in-budget set can be selected."
            ),
        },
        {
            "role": "user",
            "content": json.dumps({
                "request": message,
                "budget": budget_text,
                "components_and_catalog_candidates": candidates,
            }, ensure_ascii=False),
        },
    ])


def build_verified_bundle_response(
    components: list[dict],
    candidates_by_component: list[list[dict]],
    selection_payload: dict,
    budget: float | None,
    trace: list[dict],
) -> dict:
    raw_selections = selection_payload.get("selections", []) if isinstance(selection_payload, dict) else []
    selected = []
    selected_components = set()
    selected_ids = set()

    if isinstance(raw_selections, list):
        for choice in raw_selections:
            if not isinstance(choice, dict):
                continue
            index = choice.get("component_index")
            product_id = choice.get("product_id")
            if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(components):
                continue
            if index in selected_components or not isinstance(product_id, str):
                continue
            product = next(
                (
                    candidate for candidate in candidates_by_component[index]
                    if candidate["id"] == product_id and candidate.get("stock", 0) > 0
                ),
                None,
            )
            if not product or product_id in selected_ids:
                continue
            price = float(product["price"])
            if budget is not None and price > budget:
                continue
            selected_components.add(index)
            selected_ids.add(product_id)
            selected.append((index, product))

    total = sum(float(product["price"]) for _, product in selected)
    if budget is not None and total > budget:
        selected = []
        total = 0.0
        selected_components.clear()

    lines = []
    if selected:
        lines.append("Here are catalog-verified options for your request:")
        for _, product in selected:
            lines.append(
                f"- **{product['name']}** ({product['id']}) — AED {float(product['price']):,.2f}; "
                f"rating {product['rating']}/5; {product['stock']} in stock."
            )
            features = product.get("features") or []
            if features:
                lines.append(f"  - {', '.join(features[:2])}")
        lines.append(f"\n**Total: AED {total:,.2f}**")
        if budget is not None:
            lines[-1] += f" / AED {budget:,.2f} budget"
    else:
        lines.append("I couldn't verify a suitable product selection from the catalog results.")
        if budget is not None:
            lines.append(f"No verified selection was returned within the AED {budget:,.2f} budget.")

    unavailable = [
        component["name"]
        for index, component in enumerate(components)
        if not candidates_by_component[index]
    ]
    unselected = [
        component["name"]
        for index, component in enumerate(components)
        if candidates_by_component[index] and index not in selected_components
    ]
    if unavailable:
        lines.append(f"\nNo in-stock catalog matches were found for: {', '.join(unavailable)}.")
    if unselected:
        lines.append(f"\nNo product was selected for: {', '.join(unselected)}.")

    products = [product for _, product in selected]
    return {
        "answer": "\n".join(lines),
        "tool_trace": trace,
        "products": products,
        "bundle_verified": True,
        "model": OLLAMA_MODEL,
        "iterations": 2 + len(components),
    }


async def run_bundle_workflow(message: str, db: Session) -> dict:
    timeout = httpx.Timeout(
        OLLAMA_TIMEOUT_SECONDS,
        connect=30.0,
        read=OLLAMA_TIMEOUT_SECONDS,
        write=30.0,
    )
    async with httpx.AsyncClient(timeout=timeout) as client:
        components = await plan_bundle_components(client, message)
        if not components:
            return {
                "answer": "I couldn't identify specific product categories for this request. Please describe the setup or items you need.",
                "tool_trace": [],
                "products": [],
                "bundle_verified": True,
                "model": OLLAMA_MODEL,
                "iterations": 1,
            }
        budget = extract_bundle_budget(message)
        trace, candidates = search_bundle_components(components, db, budget)
        selection = {}
        if any(candidates):
            selection = await select_bundle_products(client, message, components, candidates, budget)
        return build_verified_bundle_response(components, candidates, selection, budget, trace)


async def run_agent(message: str, session_id: str, db: Session, history: list | None = None):
    """
    Non-streaming multi-step agent execution loop.
    
    Workflow:
    1. Sends conversation history + user message to Ollama with tool definitions.
    2. Inspects assistant response for tool calls (or recovers leaked JSON tool calls).
    3. Resolves vague arguments (e.g. placeholders from chained calls) using prior trace.
    4. Executes requested tools in SQLite via `execute_tool`.
    5. Appends tool results to context and repeats until model emits final text or hits iteration limit.
    """
    if is_bundle_request(message):
        return await run_bundle_workflow(message, db)

    if is_comparison_request(message):
        return build_catalog_comparison(message, session_id, db)

    if is_vague_shopping_request(message):
        return build_shopping_clarification()

    if is_add_to_cart_request(message):
        direct_add = direct_cart_add_response(message, session_id, db)
        if direct_add:
            return direct_add

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        *format_history(history),
        {"role": "user", "content": message},
    ]
    trace = []
    collected_products: dict[str, dict] = {}
    async with httpx.AsyncClient(timeout=OLLAMA_TIMEOUT_SECONDS) as client:
        for iteration in range(MAX_TOOL_ITERATIONS):
            response = await client.post(
                f"{OLLAMA_BASE_URL}/api/chat",
                json={
                    "model": OLLAMA_MODEL,
                    "messages": messages,
                    "tools": TOOL_DEFINITIONS,
                    "stream": False,
                    "options": {"temperature": 0.1},
                },
            )
            response.raise_for_status()
            payload = response.json()
            assistant_message = payload.get("message", {})
            tool_calls = assistant_message.get("tool_calls") or []

            if not tool_calls:
                content_text = assistant_message.get("content", "")
                recovered = extract_tool_calls_from_text(content_text)
                if recovered:
                    tool_calls = recovered
                    assistant_message["tool_calls"] = tool_calls
                    assistant_message["content"] = ""
                elif is_add_to_cart_request(message) and not any(t.get("tool") == "add_to_cart" for t in trace):
                    target_pid = resolve_target_product_id("", trace, history, message)
                    if target_pid:
                        tool_calls = [{"id": f"call_auto_add_{target_pid}", "function": {"name": "add_to_cart", "arguments": {"product_id": target_pid}}}]
                        assistant_message["tool_calls"] = tool_calls
                        assistant_message["content"] = ""
                elif not trace:
                    low_m = message.lower()
                    if any(c in low_m for c in ["compare", " vs ", "versus", "between"]):
                        tool_calls = [{"id": "call_auto_compare", "function": {"name": "compare_products", "arguments": {"query": message}}}]
                        assistant_message["tool_calls"] = tool_calls
                        assistant_message["content"] = ""
                    elif any(k in low_m for k in ["find", "search", "show", "suggest", "recommend", "look", "need", "want", "under", "buy", "outfit", "setup", "items"]):
                        tool_calls = [{"id": "call_auto_search", "function": {"name": "search_products", "arguments": {"query": message}}}]
                        assistant_message["tool_calls"] = tool_calls
                        assistant_message["content"] = ""
                
                if not tool_calls:
                    grounded_answer = grounded_single_search_answer(message, trace)
                    return {
                        "answer": grounded_answer or assistant_message.get("content", "").strip() or "I couldn't generate a response.",
                        "tool_trace": trace,
                        "products": list(collected_products.values()),
                        "model": OLLAMA_MODEL,
                        "iterations": iteration + 1,
                    }

            tool_calls = normalize_tool_calls_for_intent(tool_calls, message)
            if tool_calls:
                assistant_message["tool_calls"] = tool_calls
            messages.append(assistant_message)

            for call in tool_calls:
                function = call.get("function", {})
                name = function.get("name", "")
                arguments = function.get("arguments", {})
                if isinstance(arguments, str):
                    try:
                        arguments = json.loads(arguments)
                    except json.JSONDecodeError:
                        arguments = {}

                if name == "search_products":
                    arguments = normalize_search_arguments_for_intent(arguments, message)
                if name in ("add_to_cart", "get_product_details", "check_availability"):
                    arguments["product_id"] = resolve_target_product_id(arguments.get("product_id"), trace, history, message)

                result = execute_tool(name, arguments, db, session_id)
                trace.append({"tool": name, "arguments": arguments, "result": result})

                if name == "add_to_cart":
                    return build_cart_add_response(result, trace, iteration + 1)

                # Capture products from tool result into deduplicated collected_products
                if isinstance(result, dict):
                    if "products" in result and isinstance(result["products"], list):
                        for p in result["products"]:
                            if isinstance(p, dict) and "id" in p:
                                collected_products[p["id"]] = p
                    if "product" in result and isinstance(result["product"], dict) and "id" in result["product"]:
                        collected_products[result["product"]["id"]] = result["product"]
                    if "recommendation" in result and isinstance(result["recommendation"], dict) and "id" in result["recommendation"]:
                        collected_products[result["recommendation"]["id"]] = result["recommendation"]
                    if "id" in result and "name" in result:
                        collected_products[result["id"]] = result

                messages.append({
                    "role": "tool",
                    "tool_name": name,
                    "content": json.dumps(result, ensure_ascii=False),
                })

    return {
        "answer": "I reached the maximum number of tool steps. Please narrow the request or ask me to continue.",
        "tool_trace": trace,
        "products": list(collected_products.values()),
        "model": OLLAMA_MODEL,
        "iterations": MAX_TOOL_ITERATIONS,
        "limit_reached": True,
    }

async def run_agent_stream(message: str, session_id: str, db: Session, history: list | None = None) -> AsyncGenerator[str, None]:
    """
    Streaming multi-step agent execution loop (Server-Sent Events / SSE).
    
    Streams real-time events to the frontend:
    - 'token': Incremental LLM text tokens.
    - 'tool_start': Signals beginning of a tool execution with its arguments.
    - 'tool_end': Emits completed tool result payload to refresh UI cards.
    - 'reset_content': Clears leaked text tokens if a tool call had to be recovered.
    - 'done': Final payload containing complete answer, full trace, and metrics.
    - 'error': Exception diagnostics in case of transport failure.
    """
    if is_bundle_request(message):
        try:
            yield f"data: {json.dumps({'type': 'token', 'content': 'Planning the requested setup and checking the catalog...'})}\n\n"
            completion = await run_bundle_workflow(message, db)
            yield f"data: {json.dumps({'type': 'reset_content'})}\n\n"
            for entry in completion["tool_trace"]:
                yield f"data: {json.dumps({'type': 'tool_start', 'tool': entry['tool'], 'arguments': entry['arguments']})}\n\n"
                yield f"data: {json.dumps({'type': 'tool_end', 'tool': entry['tool'], 'arguments': entry['arguments'], 'result': entry['result']})}\n\n"
            yield f"data: {json.dumps({'type': 'token', 'content': completion['answer']})}\n\n"
            yield f"data: {json.dumps({'type': 'done', **completion})}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'type': 'error', 'error': f'{type(exc).__name__}: {exc}'})}\n\n"
        return

    if is_comparison_request(message):
        completion = build_catalog_comparison(message, session_id, db)
        entry = completion["tool_trace"][0]
        yield f"data: {json.dumps({'type': 'tool_start', 'tool': entry['tool'], 'arguments': entry['arguments']})}\n\n"
        yield f"data: {json.dumps({'type': 'tool_end', 'tool': entry['tool'], 'arguments': entry['arguments'], 'result': entry['result']})}\n\n"
        yield f"data: {json.dumps({'type': 'done', **completion})}\n\n"
        return

    if is_vague_shopping_request(message):
        completion = build_shopping_clarification()
        yield f"data: {json.dumps({'type': 'token', 'content': completion['answer']})}\n\n"
        yield f"data: {json.dumps({'type': 'done', **completion})}\n\n"
        return

    if is_add_to_cart_request(message):
        direct_add = direct_cart_add_response(message, session_id, db)
        if direct_add:
            entry = direct_add["tool_trace"][0]
            yield f"data: {json.dumps({'type': 'tool_start', 'tool': entry['tool'], 'arguments': entry['arguments']})}\n\n"
            yield f"data: {json.dumps({'type': 'tool_end', 'tool': entry['tool'], 'arguments': entry['arguments'], 'result': entry['result']})}\n\n"
            yield f"data: {json.dumps({'type': 'token', 'content': direct_add['answer']})}\n\n"
            yield f"data: {json.dumps({'type': 'done', **direct_add})}\n\n"
            return

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        *format_history(history),
        {"role": "user", "content": message},
    ]
    trace = []
    collected_products: dict[str, dict] = {}
    
    timeout_config = httpx.Timeout(OLLAMA_TIMEOUT_SECONDS, connect=30.0, read=OLLAMA_TIMEOUT_SECONDS, write=30.0)
    try:
        async with httpx.AsyncClient(timeout=timeout_config) as client:
            for iteration in range(MAX_TOOL_ITERATIONS):
                tool_calls = []
                assistant_content = ""
                
                async with client.stream(
                    "POST",
                    f"{OLLAMA_BASE_URL}/api/chat",
                    json={
                        "model": OLLAMA_MODEL,
                        "messages": messages,
                        "tools": TOOL_DEFINITIONS,
                        "stream": True,
                        "options": {"temperature": 0.1},
                    },
                    timeout=timeout_config,
                ) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        if not line:
                            continue
                        try:
                            chunk = json.loads(line)
                        except json.JSONDecodeError:
                            continue

                        msg = chunk.get("message", {})
                        if msg.get("tool_calls"):
                            tool_calls.extend(msg["tool_calls"])

                        delta = msg.get("content", "")
                        if delta:
                            assistant_content += delta
                            yield f"data: {json.dumps({'type': 'token', 'content': delta})}\n\n"

                if not tool_calls and assistant_content:
                    recovered = extract_tool_calls_from_text(assistant_content)
                    if recovered:
                        tool_calls = recovered
                        yield f"data: {json.dumps({'type': 'reset_content'})}\n\n"
                        assistant_content = ""

                if not tool_calls and is_add_to_cart_request(message) and not any(t.get("tool") == "add_to_cart" for t in trace):
                    target_pid = resolve_target_product_id("", trace, history, message)
                    if target_pid:
                        tool_calls = [{"id": f"call_auto_add_{target_pid}", "function": {"name": "add_to_cart", "arguments": {"product_id": target_pid}}}]
                        yield f"data: {json.dumps({'type': 'reset_content'})}\n\n"
                        assistant_content = ""

                if not tool_calls and not trace:
                    low_m = message.lower()
                    if any(c in low_m for c in ["compare", " vs ", "versus", "between"]):
                        tool_calls = [{"id": "call_auto_compare", "function": {"name": "compare_products", "arguments": {"query": message}}}]
                        yield f"data: {json.dumps({'type': 'reset_content'})}\n\n"
                        assistant_content = ""
                    elif any(k in low_m for k in ["find", "search", "show", "suggest", "recommend", "look", "need", "want", "under", "buy", "outfit", "setup", "items"]):
                        tool_calls = [{"id": "call_auto_search", "function": {"name": "search_products", "arguments": {"query": message}}}]
                        yield f"data: {json.dumps({'type': 'reset_content'})}\n\n"
                        assistant_content = ""

                tool_calls = normalize_tool_calls_for_intent(tool_calls, message)
                asst_message = {"role": "assistant"}
                if assistant_content:
                    asst_message["content"] = assistant_content
                if tool_calls:
                    asst_message["tool_calls"] = tool_calls
                messages.append(asst_message)

                if not tool_calls:
                    grounded_answer = grounded_single_search_answer(message, trace)
                    if grounded_answer:
                        yield f"data: {json.dumps({'type': 'reset_content'})}\n\n"
                        yield f"data: {json.dumps({'type': 'token', 'content': grounded_answer})}\n\n"
                        assistant_content = grounded_answer
                    yield f"data: {json.dumps({'type': 'done', 'answer': assistant_content.strip(), 'tool_trace': trace, 'products': list(collected_products.values()), 'model': OLLAMA_MODEL, 'iterations': iteration + 1})}\n\n"
                    return

                for call in tool_calls:
                    function = call.get("function", {})
                    name = function.get("name", "")
                    arguments = function.get("arguments", {})
                    if isinstance(arguments, str):
                        try:
                            arguments = json.loads(arguments)
                        except json.JSONDecodeError:
                            arguments = {}

                    if name == "search_products":
                        arguments = normalize_search_arguments_for_intent(arguments, message)
                    if name in ("add_to_cart", "get_product_details", "check_availability"):
                        arguments["product_id"] = resolve_target_product_id(arguments.get("product_id"), trace, history, message)

                    yield f"data: {json.dumps({'type': 'tool_start', 'tool': name, 'arguments': arguments})}\n\n"
                    result = execute_tool(name, arguments, db, session_id)
                    trace.append({"tool": name, "arguments": arguments, "result": result})

                    if name == "add_to_cart":
                        yield f"data: {json.dumps({'type': 'tool_end', 'tool': name, 'result': result})}\n\n"
                        completion = build_cart_add_response(result, trace, iteration + 1)
                        yield f"data: {json.dumps({'type': 'token', 'content': completion['answer']})}\n\n"
                        yield f"data: {json.dumps({'type': 'done', **completion})}\n\n"
                        return

                    # Capture products from tool result into deduplicated collected_products
                    if isinstance(result, dict):
                        if "products" in result and isinstance(result["products"], list):
                            for p in result["products"]:
                                if isinstance(p, dict) and "id" in p:
                                    collected_products[p["id"]] = p
                        if "product" in result and isinstance(result["product"], dict) and "id" in result["product"]:
                            collected_products[result["product"]["id"]] = result["product"]
                        if "recommendation" in result and isinstance(result["recommendation"], dict) and "id" in result["recommendation"]:
                            collected_products[result["recommendation"]["id"]] = result["recommendation"]
                        if "id" in result and "name" in result:
                            collected_products[result["id"]] = result

                    yield f"data: {json.dumps({'type': 'tool_end', 'tool': name, 'result': result})}\n\n"

                    messages.append({
                        "role": "tool",
                        "tool_name": name,
                        "content": json.dumps(result, ensure_ascii=False),
                    })

            limit_text = "I reached the maximum number of tool steps. Please narrow the request or ask me to continue."
            yield f"data: {json.dumps({'type': 'token', 'content': limit_text})}\n\n"
            yield f"data: {json.dumps({'type': 'done', 'answer': limit_text, 'tool_trace': trace, 'products': list(collected_products.values()), 'model': OLLAMA_MODEL, 'iterations': MAX_TOOL_ITERATIONS, 'limit_reached': True})}\n\n"

    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        if is_comparison_request(message):
            logger.warning("Ollama is unreachable; comparing products directly from the catalog.")
            completion = build_offline_comparison(message, session_id, db)
            entry = completion["tool_trace"][0]
            yield f"data: {json.dumps({'type': 'tool_start', 'tool': entry['tool'], 'arguments': entry['arguments']})}\n\n"
            yield f"data: {json.dumps({'type': 'tool_end', **entry})}\n\n"
            yield f"data: {json.dumps({'type': 'token', 'content': completion['answer']})}\n\n"
            yield f"data: {json.dumps({'type': 'done', **completion})}\n\n"
            return
        yield f"data: {json.dumps({'type': 'error', 'error': f'{type(exc).__name__}: {exc}'})}\n\n"
    except Exception as exc:
        import traceback
        traceback.print_exc()
        yield f"data: {json.dumps({'type': 'error', 'error': f'{type(exc).__name__}: {exc}'})}\n\n"
