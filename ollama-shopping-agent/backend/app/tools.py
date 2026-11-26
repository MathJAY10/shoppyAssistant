from sqlalchemy.orm import Session
from .catalog import (
    search_products, get_product_details, compare_products, check_availability,
    add_to_cart, remove_from_cart, cart_summary,
)

# Ollama /api/chat tool schema format. The model chooses a tool; backend owns execution.
TOOL_DEFINITIONS = [
    {"type": "function", "function": {
        "name": "search_products",
        "description": "Search the product catalogue. Pass clean keywords in query (e.g. 'refrigerator'), brand in brand (e.g. 'Samsung'), budget in max_price (e.g. 2500), and in_stock=True if requested. Do not include price phrases like 'under 2500' in the query string.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "minLength": 1, "description": "Non-empty search terms such as 'refrigerator' or model name"},
            "max_price": {"type": "number", "description": "Optional maximum price filter (e.g. 2500)"},
            "brand": {"type": "string", "description": "Optional brand filter (e.g. 'Samsung')"},
            "in_stock": {"type": "boolean", "description": "Only return products currently in stock"},
            "limit": {"type": "integer", "minimum": 1, "maximum": 5, "description": "Optional number of top results to return (default 5, maximum 5)"}
        }, "required": ["query"]}
    }},
    {"type": "function", "function": {
        "name": "get_product_details",
        "description": "Get full specifications and current catalogue details for one product by product ID.",
        "parameters": {"type": "object", "properties": {
            "product_id": {"type": "string", "description": "Product ID, for example P1001"}
        }, "required": ["product_id"]}
    }},
    {"type": "function", "function": {
        "name": "compare_products",
        "description": "Compare products by specific product IDs (e.g. ['P4001', 'P5001']) or a search query (e.g. 'Samsung phone and Apple phone'). Returns price, brand, rating, features and stock.",
        "parameters": {"type": "object", "properties": {
            "product_ids": {"type": "array", "items": {"type": "string"}, "description": "Optional list of exact product IDs such as ['P4001', 'P5001']. If product IDs are unknown, use 'query' instead."},
            "query": {"type": "string", "description": "Search or comparison query such as 'Samsung vs Apple phones'"}
        }, "required": []}
    }},
    {"type": "function", "function": {
        "name": "check_availability",
        "description": "Check inventory availability and quantity for one product ID.",
        "parameters": {"type": "object", "properties": {
            "product_id": {"type": "string"}
        }, "required": ["product_id"]}
    }},
    {"type": "function", "function": {
        "name": "add_to_cart",
        "description": "Add a product directly to the current user's cart. Use this immediately whenever the user asks to add an item (e.g. 'can u add whirlpool refrigerator', 'add whirlpool', 'add to cart', 'add it', 'yes'). You can pass the exact product ID (e.g. 'P1004') OR product name / search keywords (e.g. 'Whirlpool refrigerator').",
        "parameters": {"type": "object", "properties": {
            "product_id": {"type": "string", "description": "Exact product ID (e.g. 'P1004') OR product name/query (e.g. 'Whirlpool refrigerator') to add"},
            "quantity": {"type": "integer", "minimum": 1, "maximum": 20, "description": "Quantity to add (default 1)"}
        }, "required": ["product_id"]}
    }},
    {"type": "function", "function": {
        "name": "remove_from_cart",
        "description": "Remove a product from the current user's cart. If quantity is omitted or zero, remove all units.",
        "parameters": {"type": "object", "properties": {
            "product_id": {"type": "string"},
            "quantity": {"type": "integer", "minimum": 0, "maximum": 20}
        }, "required": ["product_id"]}
    }},
    {"type": "function", "function": {
        "name": "get_cart",
        "description": "Get the current user's cart items, quantities and subtotal.",
        "parameters": {"type": "object", "properties": {}, "required": []}
    }},
]

def execute_tool(name: str, args: dict, db: Session, session_id: str):
    """
    Secure tool dispatcher & execution gateway.
    
    Security & Validation Controls:
    1. Strict Allow-List:
       - Only explicitly defined tool names ('search_products', 'get_product_details',
         'compare_products', 'check_availability', 'add_to_cart', 'remove_from_cart', 'get_cart')
         can ever be executed. Arbitrary or injected tool calls return an error.
    2. Input Sanitization & Bounds Checking:
       - Ensures `args` is a valid JSON dictionary.
       - String arguments are length-clipped (e.g. query <= 200 chars, product_id <= 120 chars)
         to defend against memory overflow and ReDoS attacks.
       - Quantities are strictly coerced and validated to range [1, 20].
    3. Session Isolation:
       - The user's `session_id` is supplied directly from the authenticated request context,
         preventing an LLM or user from mutating another user's shopping cart (IDOR defense).
    """
    if not isinstance(args, dict):
        return {"error": "Tool arguments must be a JSON object"}
        
    try:
        # Tool 1: Catalog Search
        if name == "search_products":
            query = str(args.get("query", ""))[:200].strip()
            if not query:
                return {"error": "Search query must not be empty"}
            in_stock_val = args.get("in_stock", False)
            if isinstance(in_stock_val, str):
                in_stock_bool = in_stock_val.lower() in ("true", "1", "yes")
            else:
                in_stock_bool = bool(in_stock_val)
            max_p = args.get("max_price")
            try:
                max_price = float(max_p) if max_p not in (None, "", 0, "0") and float(max_p) > 0 else None
            except (ValueError, TypeError):
                max_price = None
            brand_val = str(args["brand"]).strip()[:80] if args.get("brand") else None
            if not brand_val:
                brand_val = None
            limit_val = int(args.get("limit", 5)) if args.get("limit") is not None else 5
            return {"products": search_products(
                db,
                query=query,
                max_price=max_price,
                brand=brand_val,
                in_stock=in_stock_bool,
                limit=limit_val,
            )}
            
        # Tool 2: Single Product Details
        if name == "get_product_details":
            return get_product_details(db, str(args.get("product_id", ""))[:120])
            
        # Tool 3: Product Comparison
        if name == "compare_products":
            ids = args.get("product_ids") or None
            if ids is not None and (not isinstance(ids, list) or len(ids) > 10):
                return {"error": "product_ids must be a list of at most 10 IDs"}
            return {"products": compare_products(db, ids, str(args.get("query", ""))[:200])}
            
        # Tool 4: Stock Availability
        if name == "check_availability":
            return check_availability(db, str(args.get("product_id", ""))[:120])
            
        # Tool 5: Add To Cart
        if name == "add_to_cart":
            quantity = int(args.get("quantity", 1))
            if quantity < 1 or quantity > 20:
                return {"success": False, "message": "Quantity must be between 1 and 20"}
            return add_to_cart(db, session_id, str(args.get("product_id", ""))[:120], quantity)
            
        # Tool 6: Remove From Cart
        if name == "remove_from_cart":
            quantity = int(args.get("quantity", 0))
            if quantity < 0 or quantity > 20:
                return {"success": False, "message": "Quantity must be between 0 and 20"}
            return remove_from_cart(db, session_id, str(args.get("product_id", ""))[:120], quantity)
            
        # Tool 7: View Cart Summary
        if name == "get_cart":
            return cart_summary(db, session_id)
            
        return {"error": f"Tool '{name}' is not allowed"}
    except (TypeError, ValueError) as exc:
        return {"error": f"Invalid tool arguments: {exc}"}
