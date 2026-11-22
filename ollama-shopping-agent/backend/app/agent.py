import json
import re
from typing import AsyncGenerator
import httpx
from sqlalchemy.orm import Session
from .config import OLLAMA_BASE_URL, OLLAMA_MODEL, OLLAMA_TIMEOUT_SECONDS, MAX_TOOL_ITERATIONS
from .tools import TOOL_DEFINITIONS, execute_tool

SYSTEM_PROMPT = """You are ShopMate, a helpful ecommerce shopping assistant.
You have real-time live tools for searching products, product details, comparison, stock availability and cart operations.
Always use tools whenever the user asks for catalogue facts, suggestions, comparisons, stock, or cart actions. Never guess facts.

CRITICAL RULES:
1. DIRECT "ADD TO CART" ACTIONS:
   - When the user asks to add an item to the cart (e.g. "can u add whirlpool refrigerator", "add whirlpool", "add to cart", "add it", "yes add to cart", "put P1004 in cart"):
     You MUST IMMEDIATELY call `add_to_cart`.
     You can pass either the Product ID (e.g. 'P1004') OR the product name / search keywords (e.g. 'Whirlpool refrigerator') directly as `product_id`.
   - NEVER show comparisons, never list product specs to compare, and never ask "Which one would you like to add?" when the user has already told you which product to add!
   - DO NOT confuse an "add" command with a comparison. If the user says "add whirlpool refrigerator", add Whirlpool to the cart immediately.
   - In your final response, confirm that the item has been added to the cart, mention its price and current cart summary.
2. COMPARISON REQUESTS:
   - ONLY show comparisons or call `compare_products` when the user explicitly asks to "compare", "what is the difference", or "suggest more options".
3. INVOKE TOOLS VIA FUNCTION CALLS ONLY:
   - When calling a tool, you MUST use the structured tool call interface.
   - NEVER write function calls, JSON objects, or schemas in your conversational text message.
   - NEVER say "Here is a function call", "we need to call a function", or output {"name": ...} in text.
4. Product IDs:
   - Always include the Product ID (e.g. P1001, P1004) in parentheses next to the product name.
5. Multi-turn Follow-ups:
   - When the user says "add it", "add to cart", "yes", or references a product from previous messages, locate its Product ID from conversation history and invoke `add_to_cart`.
6. Currency and facts:
   - Always use the currency (AED) and prices returned by tools. Be concise, organized, and friendly.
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
                
                if not tool_calls:
                    return {
                        "answer": assistant_message.get("content", "").strip() or "I couldn't generate a response.",
                        "tool_trace": trace,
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
                messages.append({
                    "role": "tool",
                    "tool_name": name,
                    "content": json.dumps(result, ensure_ascii=False),
                })

    return {
        "answer": "I reached the maximum number of tool steps. Please narrow the request or ask me to continue.",
        "tool_trace": trace,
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

                asst_message = {"role": "assistant"}
                if assistant_content:
                    asst_message["content"] = assistant_content
                if tool_calls:
                    asst_message["tool_calls"] = tool_calls
                messages.append(asst_message)

                if not tool_calls:
                    yield f"data: {json.dumps({'type': 'done', 'answer': assistant_content.strip(), 'tool_trace': trace, 'model': OLLAMA_MODEL, 'iterations': iteration + 1})}\n\n"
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
                    yield f"data: {json.dumps({'type': 'tool_end', 'tool': name, 'result': result})}\n\n"

                    messages.append({
                        "role": "tool",
                        "tool_name": name,
                        "content": json.dumps(result, ensure_ascii=False),
                    })

            limit_text = "I reached the maximum number of tool steps. Please narrow the request or ask me to continue."
            yield f"data: {json.dumps({'type': 'token', 'content': limit_text})}\n\n"
            yield f"data: {json.dumps({'type': 'done', 'answer': limit_text, 'tool_trace': trace, 'model': OLLAMA_MODEL, 'iterations': MAX_TOOL_ITERATIONS, 'limit_reached': True})}\n\n"

    except Exception as exc:
        import traceback
        traceback.print_exc()
        yield f"data: {json.dumps({'type': 'error', 'error': f'{type(exc).__name__}: {exc}'})}\n\n"
