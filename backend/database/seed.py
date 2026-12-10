"""Load the product catalog into a new, empty database."""

import json
from pathlib import Path

from database.connection import get_database
from models.product import create_product_document

CATALOG_PATH = Path(__file__).resolve().parent.parent / "data" / "products.json"


async def seed_if_empty() -> None:
    """Fill the products collection on first start. Does nothing if it has data."""
    db = get_database()
    if await db.products.count_documents({}, limit=1):
        return

    products = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    await db.products.insert_many([create_product_document(p) for p in products])
    print(f"[OK] Loaded {len(products)} products into the empty database")
