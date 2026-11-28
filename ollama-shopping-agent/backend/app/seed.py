import json
from pathlib import Path
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from .models import CartItem, Product

SEED_FILE = Path(__file__).parent / "data" / "products.json"

def seed_products(db: Session):
    data = json.loads(SEED_FILE.read_text(encoding="utf-8"))
    normalized = []
    for item in data:
        product = dict(item)
        product["features_json"] = json.dumps(product.pop("features", []), ensure_ascii=False)
        images = product.pop("images", [])
        product["images_json"] = json.dumps(images, ensure_ascii=False)
        product["image_url"] = product.get("image_url") or (images[0] if images else "")
        normalized.append(product)

    existing = {product.id: product for product in db.scalars(select(Product)).all()}
    wanted_ids = {product["id"] for product in normalized}
    changed = set(existing) != wanted_ids
    if not changed:
        for values in normalized:
            current = existing[values["id"]]
            if any(getattr(current, key) != value for key, value in values.items() if key != "id"):
                changed = True
                break

    if changed:
        db.execute(delete(CartItem))
        db.execute(delete(Product))
        db.add_all(Product(**product) for product in normalized)
    db.commit()
