import json
import re
from typing import AsyncGenerator
import httpx
from sqlalchemy.orm import Session
from .config import OLLAMA_BASE_URL, OLLAMA_MODEL, OLLAMA_TIMEOUT_SECONDS, MAX_TOOL_ITERATIONS
from .tools import TOOL_DEFINITIONS, execute_tool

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

    except Exception as exc:
        import traceback
        traceback.print_exc()
        yield f"data: {json.dumps({'type': 'error', 'error': f'{type(exc).__name__}: {exc}'})}\n\n"
