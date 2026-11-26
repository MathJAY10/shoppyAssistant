import json
import logging
from sqlalchemy import select, or_
from sqlalchemy.orm import Session
from .models import Product, CartItem
from .vector_search import (
    OLLAMA_EMBEDDING_MIN_SIMILARITY,
    EmbeddingUnavailableError,
    semantic_product_ids,
    set_vector_search_status,
    vector_search_supported,
)

logger = logging.getLogger(__name__)

STOPWORDS = {
    "and", "or", "between", "with", "vs", "versus", "the", "a", "an", "to", "in", "for", "of",
    "compare", "find", "show", "get", "me", "under", "below", "above", "around", "aed", "dhs",
    "dirham", "dirhams", "budget", "price", "stock", "that", "is", "are", "have", "has", "available",
    "item", "items", "product", "products", "good", "best", "cheap", "affordable", "than", "less"
}

SYNONYMS = {
    "phone": "smartphone",
    "phones": "smartphone",
    "mobile": "smartphone",
    "chairs": "chair",
    "cellphone": "smartphone",
    "fridge": "refrigerator",
    "fridges": "refrigerator",
    "refregerator": "refrigerator",
    "refregerators": "refrigerator",
    "refrigerators": "refrigerator",
    "smartphones": "smartphone",
    "laptop": "laptop",
    "laptops": "laptop",
    "headphone": "headphones",
    "headphones": "headphones",
    "earphone": "headphones",
    "earphones": "headphones",
    "screen": "monitor",
    "display": "monitor",
    "toast": "bread",
    "loaf": "bread",
    "breads": "bread",
    "butters": "butter",
    "desks": "desk",
    "chairs": "chair",
    "printers": "printer",
    "scanners": "printer",
    "sofas": "sofa",
    "couch": "sofa",
    "couches": "sofa",
    "televisions": "tv",
    "tvs": "tv",
    "tables": "table",
    "frames": "frame",
    "kurtas": "kurta",
    "sherwanis": "sherwani",
    "shoes": "shoe",
    "juttis": "mojri",
    "watches": "watch",
    "perfumes": "perfume",
    "fragrance": "perfume",
    "turbans": "turban",
    "pagdis": "pagdi",
    "safas": "safa",
}

KNOWN_BRANDS = {
    "samsung": "Samsung",
    "apple": "Apple",
    "sony": "Sony",
    "lg": "LG",
    "whirlpool": "Whirlpool",
    "dell": "Dell",
    "google": "Google",
    "flexispot": "FlexiSpot",
    "ergomax": "ErgoMax",
    "logitech": "Logitech",
    "hp": "HP",
    "anker": "Anker",
    "baker": "Baker's Choice",
    "lurpak": "Lurpak",
    "bonne": "Bonne Maman",
    "homestyle": "HomeStyle",
    "artdecor": "ArtDecor",
    "manyavar": "Manyavar",
    "royalcraft": "RoyalCraft",
    "titan": "Titan",
    "ajmal": "Ajmal",
}

KNOWN_CATEGORIES = {
    "refrigerator": "Refrigerator",
    "fridge": "Refrigerator",
    "refregerator": "Refrigerator",
    "laptop": "Laptop",
    "laptops": "Laptop",
    "headphones": "Headphones",
    "headphone": "Headphones",
    "earphones": "Headphones",
    "smartphone": "Smartphone",
    "smartphones": "Smartphone",
    "phone": "Smartphone",
    "phones": "Smartphone",
    "mobile": "Smartphone",
    "monitor": "Monitor",
    "monitors": "Monitor",
    "mouse": "Accessories",
    "keyboard": "Accessories",
    "dock": "Accessories",
    "hub": "Accessories",
    "printer": "Printer",
    "bread": "Grocery",
    "butter": "Grocery",
    "jam": "Grocery",
    "grocery": "Grocery",
}

COMPLEMENTARY_MAP = {
    "P7001": "P7002",  # Bread -> Butter
    "P2001": "P8004",  # MacBook Air -> Logitech MX Master Mouse/Keyboard
    "P2002": "P8004",  # Dell Inspiron -> Logitech MX Master Combo
    "P8001": "P8002",  # Standing Desk -> Ergonomic Office Chair
    "P8003": "P8006",  # 4K Monitor -> USB-C Docking Hub
    "P4001": "P3001",  # Galaxy S24 Ultra -> Sony Noise Canceling Headphones
    "P5001": "P3001",  # iPhone 15 Pro Max -> Sony Headphones
    "P5002": "P3001",  # iPhone 15 -> Sony Headphones
}

def product_dict(p: Product):
    """
    Serializes a SQLAlchemy Product model instance into a clean dictionary format.
    Safely deserializes the JSON-encoded `features_json` string into a list.
    """
    return {
        "id": p.id,
        "name": p.name,
        "brand": p.brand,
        "category": p.category,
        "price": p.price,
        "currency": p.currency,
        "rating": p.rating,
        "review_count": p.review_count,
        "stock": p.stock,
        "features": json.loads(p.features_json or "[]"),
        "description": p.description,
    }

def search_products(db: Session, query: str = "", max_price: float | None = None, brand: str | None = None, in_stock: bool = False, limit: int = 5):
    """
    TOOL: search_products
    
    Searches the product catalog dynamically across name, description, and category
    with optional max_price, in_stock, and limit constraints.
    """
    detected_brand = brand.strip() if brand else None
    detected_category = None
    remaining_terms = []

    # Step 1: Tokenize and normalize search terms
    if query.strip():
        for t in query.lower().split():
            clean_t = "".join(ch for ch in t if ch.isalpha())
            if not clean_t or len(clean_t) <= 1 or clean_t in STOPWORDS:
                continue
            canonical = SYNONYMS.get(clean_t, clean_t)
            
            # Detect brand if not already provided
            if clean_t in KNOWN_BRANDS and not detected_brand:
                detected_brand = KNOWN_BRANDS[clean_t]
            # Detect category if not already detected
            if clean_t in KNOWN_CATEGORIES and not detected_category:
                detected_category = KNOWN_CATEGORIES[clean_t]
            elif canonical in KNOWN_CATEGORIES and not detected_category:
                detected_category = KNOWN_CATEGORIES[canonical]
            
            # Keep descriptive keyword
            if clean_t not in KNOWN_BRANDS and clean_t not in KNOWN_CATEGORIES and canonical not in KNOWN_CATEGORIES:
                remaining_terms.append(canonical)

    # Step 2: Build parameterized query across name, description, category, and features
    stmt = select(Product)
    if detected_brand:
        stmt = stmt.where(Product.brand.ilike(f"%{detected_brand}%"))
    if detected_category:
        stmt = stmt.where(Product.category.ilike(f"%{detected_category}%"))
    if max_price is not None and max_price > 0:
        stmt = stmt.where(Product.price <= max_price)
    if in_stock:
        stmt = stmt.where(Product.stock > 0)

    # Dynamic search across name, description, category, and features
    for term in remaining_terms[:5]:
        stmt = stmt.where(or_(
            Product.name.ilike(f"%{term}%"),
            Product.description.ilike(f"%{term}%"),
            Product.category.ilike(f"%{term}%"),
            Product.features_json.ilike(f"%{term}%"),
        ))

    # Step 3: Keep lexical matches and blend in semantically similar products.
    bounded_limit = max(1, min(limit, 5))
    lexical_results = [
        product_dict(product)
        for product in db.scalars(stmt.order_by(Product.rating.desc()).limit(50)).all()
    ]
    if len(remaining_terms) == 1:
        intent_term = remaining_terms[0].lower()
        lexical_results = [
            product for product in lexical_results
            if intent_term in product["name"].lower()
            or intent_term in product["category"].lower()
        ]
    if (
        not query.strip()
        or not (remaining_terms or detected_brand or detected_category)
        or not vector_search_supported(db.get_bind())
    ):
        return lexical_results[:bounded_limit]

    try:
        semantic_ids = semantic_product_ids(
            db,
            query,
            brand=detected_brand,
            category=detected_category,
            max_price=max_price,
            in_stock=in_stock,
            limit=50,
            min_similarity=max(OLLAMA_EMBEDDING_MIN_SIMILARITY, 0.62 if lexical_results else 0),
        )
    except EmbeddingUnavailableError as exc:
        logger.warning("Hybrid search is using lexical results only: %s", exc)
        set_vector_search_status("degraded", str(exc))
        return lexical_results[:bounded_limit]

    semantic_results = []
    for product_id in semantic_ids:
        product = db.get(Product, product_id)
        if product:
            semantic_results.append(product_dict(product))
    return combine_hybrid_results(lexical_results, semantic_results, bounded_limit)


def combine_hybrid_results(lexical_results: list[dict], semantic_results: list[dict], limit: int) -> list[dict]:
    scores = {}
    products = {}
    for ranked_results in (lexical_results, semantic_results):
        for rank, product in enumerate(ranked_results, start=1):
            product_id = product["id"]
            products[product_id] = product
            scores[product_id] = scores.get(product_id, 0.0) + 1 / (60 + rank)
    return sorted(
        products.values(),
        key=lambda product: (scores[product["id"]], product["rating"]),
        reverse=True,
    )[:limit]

def get_product_details(db: Session, product_id: str):
    """
    TOOL: get_product_details
    
    Fetches comprehensive details for a single product.
    
    Logic:
    1. Primary lookup: Checks database directly by primary key (e.g. 'P1001').
    2. Fallback lookup: If the input is not a direct product ID (e.g. LLM passed a product name like
       'Samsung Galaxy S24'), it falls back to a catalog search to find the matching item.
    3. Return payload: Returns the product dictionary including a 'products' list so that frontend
       UI panels can immediately render the matched product card.
    """
    pid = str(product_id).strip()
    p = db.get(Product, pid.upper())
    
    # Fallback search if exact ID did not hit
    if not p:
        matches = search_products(db, query=pid)
        if matches:
            p = db.get(Product, matches[0]["id"])
            
    if p:
        d = product_dict(p)
        return {**d, "products": [d]}
    return {"error": f"Product '{product_id}' not found"}

def compare_products(db: Session, product_ids: list[str] | None = None, query: str = ""):
    """
    TOOL: compare_products
    
    Enables side-by-side comparison of multiple products.
    
    Logic:
    1. ID-based comparison:
       - Iterates over `product_ids`. For exact IDs, fetches product directly.
       - If an ID is actually a descriptive name (e.g., 'Samsung phone'), searches for it.
       - Deduplicates and returns up to 8 matched products.
    2. Query-based comparison (e.g., 'Samsung phone vs Apple phone', 'between Sony and Bose'):
       - Cleans leading 'between' and splits the query along comparative conjunctions (vs, versus, and, or).
       - Runs targeted searches for each side of the comparison and merges results.
    3. Fallback:
       - If no specific split is found, searches the catalog for the combined query.
    """
    matched = []
    
    # Mode 1: Comparing by a list of product IDs or names
    if product_ids:
        for pid in product_ids:
            p = db.get(Product, str(pid).strip().upper())
            if p:
                matched.append(product_dict(p))
            else:
                # Fallback: if 'pid' was a description instead of a database code
                results = search_products(db, query=str(pid).strip())
                if results:
                    matched.extend(results[:3])
        if matched:
            seen = set()
            deduped = []
            for item in matched:
                if item["id"] not in seen:
                    seen.add(item["id"])
                    deduped.append(item)
            return deduped[:8]

    # Mode 2: Natural language comparison query
    q = (query or "").strip()
    if not q:
        return search_products(db)[:8]

    import re
    cleaned = re.sub(r'^(between\s+)', '', q, flags=re.IGNORECASE).strip()
    parts = [p.strip() for p in re.split(r'\s+(?:vs\.?|versus|and|or)\s+', cleaned, flags=re.IGNORECASE) if p.strip()]

    # If comparison has at least 2 distinct sides (e.g. ['Samsung phone', 'Apple phone'])
    if len(parts) >= 2:
        combined = []
        seen_ids = set()
        for part in parts:
            matches = search_products(db, query=part)
            for item in matches[:4]:
                if item["id"] not in seen_ids:
                    seen_ids.add(item["id"])
                    combined.append(item)
        if combined:
            return combined[:8]

    # Fallback to standard search if parsing was singular
    return search_products(db, query=query)[:8]

def check_availability(db: Session, product_id: str):
    """
    TOOL: check_availability
    
    Checks inventory stock and availability status for a product.
    
    Logic:
    1. Looks up the product by primary key or by name fallback.
    2. Checks whether stock > 0 and returns the exact available quantity.
    3. Includes product metadata in 'products' to update frontend view panels.
    """
    pid = str(product_id).strip()
    p = db.get(Product, pid.upper())
    if not p:
        matches = search_products(db, query=pid)
        if matches:
            p = db.get(Product, matches[0]["id"])
    if not p:
        return {"error": f"Product '{product_id}' not found"}
    d = product_dict(p)
    return {
        "product_id": p.id,
        "product_name": p.name,
        "available": p.stock > 0,
        "quantity_available": p.stock,
        "products": [d],
    }

def cart_summary(db: Session, session_id: str):
    """
    TOOL: get_cart (cart_summary)
    
    Aggregates the user's active shopping cart items, line totals, and overall subtotal.
    
    Logic:
    1. Queries all CartItem rows matching the user's isolated `session_id`.
    2. Calculates line totals (`price * quantity`) and total item count.
    3. Returns formatted items list, subtotal rounded to 2 decimal places, and currency (AED).
    """
    rows = db.scalars(select(CartItem).where(CartItem.session_id == session_id)).all()
    items, subtotal, count = [], 0.0, 0
    for row in rows:
        p = row.product
        line_total = p.price * row.quantity
        items.append({**product_dict(p), "quantity": row.quantity, "line_total": round(line_total, 2)})
        subtotal += line_total
        count += row.quantity
    return {"items": items, "item_count": count, "subtotal": round(subtotal, 2), "currency": "AED"}

def add_to_cart(db: Session, session_id: str, product_id: str, quantity: int = 1):
    """
    TOOL: add_to_cart
    
    Safely adds a product to the cart or increments its quantity in an existing cart line.
    
    Logic & Safety Controls:
    1. Flexible ID / Name Resolution:
       - First attempts direct primary key lookup (e.g., 'P1004').
       - If not found, attempts search by raw text query.
       - Strips conversational prefix/suffix phrases (e.g. 'can u add', 'to cart') and searches again.
    2. Stock & Inventory Validation:
       - Checks if product exists in catalog.
       - Checks if stock > 0 (prevents ordering out-of-stock items).
       - Validates that (existing quantity in cart + requested quantity) <= available stock.
    3. Database Transaction & Safety:
       - Updates existing CartItem row or inserts a new CartItem row.
       - Commits transaction; automatically rolls back on database failure to prevent corrupted session state.
    4. Feedback & UI Synchronization:
       - Returns success status, updated cart summary, and product data to refresh the UI.
    """
    pid = str(product_id).strip()
    p = db.get(Product, pid.upper())
    
    # Fallback 1: Search by raw input
    if not p:
        matches = search_products(db, query=pid)
        if matches:
            p = db.get(Product, matches[0]["id"])
            
    # Fallback 2: Clean conversational phrases and search
    if not p:
        import re
        clean_query = re.sub(r'^(?:can\s+u\s+|can\s+you\s+|please\s+)?(?:add|put|buy)\s+', '', pid, flags=re.IGNORECASE).strip()
        clean_query = re.sub(r'\s+(?:to\s+(?:the\s+)?cart|in\s+(?:the\s+)?cart)$', '', clean_query, flags=re.IGNORECASE).strip()
        if clean_query and clean_query != pid:
            matches = search_products(db, query=clean_query)
            if matches:
                p = db.get(Product, matches[0]["id"])
                
    if not p:
        return {"success": False, "message": f"Product '{product_id}' not found"}
    if p.stock < 1:
        return {"success": False, "message": f"{p.name} is out of stock"}

    # Inventory ceiling check
    row = db.scalar(select(CartItem).where(CartItem.session_id == session_id, CartItem.product_id == p.id))
    new_quantity = (row.quantity if row else 0) + quantity
    if new_quantity > p.stock:
        return {"success": False, "message": f"Only {p.stock} unit(s) are available; cart was not changed"}

    try:
        if row:
            row.quantity = new_quantity
        else:
            db.add(CartItem(session_id=session_id, product_id=p.id, quantity=quantity))
        db.commit()
    except Exception as exc:
        db.rollback()
        return {"success": False, "message": f"Database error adding to cart: {str(exc)[:100]}"}

    d = product_dict(p)
    return_products = [d]
    rec_dict = None
    comp_id = COMPLEMENTARY_MAP.get(p.id)
    if comp_id:
        comp_prod = db.get(Product, comp_id)
        comp_in_cart = db.scalar(
            select(CartItem).where(
                CartItem.session_id == session_id,
                CartItem.product_id == comp_id,
            )
        )
        if comp_prod and comp_prod.stock > 0 and not comp_in_cart:
            rec_dict = product_dict(comp_prod)
            return_products.append(rec_dict)

    return {
        "success": True,
        "message": f"Added {quantity} × {p.name} to cart",
        "cart": cart_summary(db, session_id),
        "product": d,
        "products": return_products,
        "recommendation": rec_dict,
    }

def remove_from_cart(db: Session, session_id: str, product_id: str, quantity: int = 0):
    """
    TOOL: remove_from_cart
    
    Removes or decrements a product from the user's active cart.
    
    Logic & Safety Controls:
    1. Scoped Lookup:
       - Only searches CartItem rows belonging to the requesting `session_id` (strict IDOR protection).
       - Matches by exact product ID or product name substring in cart.
    2. Decrement or Full Delete:
       - If `quantity` > 0 and < current cart quantity, decrements line quantity.
       - If `quantity` is 0 or >= current cart quantity, removes line item completely.
    3. Database Transaction & Safety:
       - Commits transaction with automatic `db.rollback()` on error.
    """
    pid = str(product_id).strip()
    row = db.scalar(select(CartItem).where(CartItem.session_id == session_id, CartItem.product_id == pid.upper()))
    
    # Substring search over current cart items if direct ID did not match
    if not row:
        user_items = db.scalars(select(CartItem).where(CartItem.session_id == session_id)).all()
        for item in user_items:
            if pid.lower() in item.product.name.lower():
                row = item
                break
                
    if not row:
        return {"success": False, "message": "That product is not in this cart", "cart": cart_summary(db, session_id)}

    try:
        if quantity and quantity < row.quantity:
            row.quantity -= quantity
        else:
            db.delete(row)
        db.commit()
    except Exception as exc:
        db.rollback()
        return {"success": False, "message": f"Database error updating cart: {str(exc)[:100]}", "cart": cart_summary(db, session_id)}

    return {"success": True, "message": "Cart updated", "cart": cart_summary(db, session_id)}
