import json
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.orm import Session
from .models import Product

SEED_FILE = Path(__file__).parent / "data" / "products.json"

def seed_products(db: Session):
    data = json.loads(SEED_FILE.read_text(encoding="utf-8"))
    for item in data:
        prod_id = item["id"]
        existing = db.get(Product, prod_id)
        features = json.dumps(item.pop("features", []))
        item["features_json"] = features
        if existing:
            for k, v in item.items():
                setattr(existing, k, v)
        else:
            db.add(Product(**item))
    db.commit()
