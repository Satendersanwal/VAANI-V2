"""Product service — catalog browsing, search, and filtering."""

import math
import re
from typing import Optional

from fastapi import HTTPException, status

from database.connection import get_database


def _serialize_product(doc: dict) -> dict:
    """Convert a MongoDB product document to API response format."""
    doc.pop("_id", None)
    return doc


def _price_filter(price_min: Optional[float], price_max: Optional[float]) -> dict:
    """Price range filter. A few catalog rows have no price, so never show those."""
    price: dict = {"$gt": 0}
    if price_min is not None:
        price["$gte"] = price_min
    if price_max is not None:
        price["$lte"] = price_max
    return price


async def get_products(
    page: int = 1,
    limit: int = 20,
    category: Optional[str] = None,
    brand: Optional[str] = None,
    price_min: Optional[float] = None,
    price_max: Optional[float] = None,
    rating_min: Optional[float] = None,
    sort_by: Optional[str] = None,
) -> dict:
    """Get paginated, filterable product list."""
    db = get_database()
    query: dict = {"price": _price_filter(price_min, price_max)}

    if category:
        query["category"] = {"$regex": re.escape(category), "$options": "i"}
    if brand:
        query["brand"] = {"$regex": re.escape(brand), "$options": "i"}
    if rating_min is not None:
        query["rating"] = {"$gte": rating_min}

    # Sorting
    sort_spec = [("_id", -1)]  # default: newest
    if sort_by == "price_asc":
        sort_spec = [("price", 1)]
    elif sort_by == "price_desc":
        sort_spec = [("price", -1)]
    elif sort_by == "rating":
        sort_spec = [("rating", -1)]
    elif sort_by == "reviews":
        sort_spec = [("reviews", -1)]

    total = await db.products.count_documents(query)
    skip = (page - 1) * limit

    cursor = db.products.find(query).sort(sort_spec).skip(skip).limit(limit)
    products = [_serialize_product(doc) async for doc in cursor]

    return {
        "products": products,
        "total": total,
        "page": page,
        "limit": limit,
        "total_pages": math.ceil(total / limit) if total > 0 else 0,
    }


async def get_product_by_id(product_id: str) -> dict:
    """Get a single product by its ID field (not _id)."""
    db = get_database()
    doc = await db.products.find_one({"id": product_id})
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Product not found: {product_id}",
        )
    return _serialize_product(doc)


async def search_products(
    query: str,
    category: Optional[str] = None,
    color: Optional[str] = None,
    price_min: Optional[float] = None,
    price_max: Optional[float] = None,
    rating_min: Optional[float] = None,
    page: int = 1,
    limit: int = 20,
    sort_by: Optional[str] = None,
    brand: Optional[str] = None,
) -> dict:
    """Search products using text search or regex fallback."""
    db = get_database()

    # Build the filter
    filters: dict = {"price": _price_filter(price_min, price_max)}
    # Conditions that each need their own $or are combined under $and.
    clauses: list[dict] = []

    if category:
        filters["category"] = {"$regex": re.escape(category), "$options": "i"}
    if brand:
        filters["brand"] = {"$regex": re.escape(brand), "$options": "i"}
    if color:
        color_regex = {"$regex": rf"\b{re.escape(color)}\b", "$options": "i"}
        clauses.append({"$or": [
            {"name": color_regex},
            {"about": color_regex},
            {"description": color_regex},
        ]})
    if rating_min is not None:
        filters["rating"] = {"$gte": rating_min}
    if clauses:
        filters["$and"] = clauses

    # Try $text search first, fall back to regex
    try:
        text_filter = {"$text": {"$search": query}, **filters}
        total = await db.products.count_documents(text_filter)
        if total > 0:
            skip = (page - 1) * limit
            sort_spec = [("score", {"$meta": "textScore"})]
            if sort_by == "price_asc":
                sort_spec = [("price", 1)]
            elif sort_by == "price_desc":
                sort_spec = [("price", -1)]
            elif sort_by == "rating":
                sort_spec = [("rating", -1)]

            cursor = (
                db.products.find(text_filter, {"score": {"$meta": "textScore"}})
                .sort(sort_spec)
                .skip(skip)
                .limit(limit)
            )
            products = []
            async for doc in cursor:
                doc.pop("score", None)
                products.append(_serialize_product(doc))

            return {
                "products": products,
                "total": total,
                "page": page,
                "limit": limit,
                "total_pages": math.ceil(total / limit) if total > 0 else 0,
            }
    except Exception:
        pass

    # Regex fallback — search across multiple fields
    regex = {"$regex": re.escape(query), "$options": "i"}
    text_match = {"$or": [
        {"name": regex},
        {"brand": regex},
        {"category": regex},
        {"about": regex},
        {"description": regex},
    ]}
    regex_filter = {**filters, "$and": [*clauses, text_match]}

    total = await db.products.count_documents(regex_filter)
    skip = (page - 1) * limit

    sort_spec_fallback = [("rating", -1)]
    if sort_by == "price_asc":
        sort_spec_fallback = [("price", 1)]
    elif sort_by == "price_desc":
        sort_spec_fallback = [("price", -1)]
    elif sort_by == "rating":
        sort_spec_fallback = [("rating", -1)]

    cursor = db.products.find(regex_filter).sort(sort_spec_fallback).skip(skip).limit(limit)
    products = [_serialize_product(doc) async for doc in cursor]

    return {
        "products": products,
        "total": total,
        "page": page,
        "limit": limit,
        "total_pages": math.ceil(total / limit) if total > 0 else 0,
    }


async def get_categories() -> list[str]:
    """Get all distinct product categories."""
    db = get_database()
    categories = await db.products.distinct("category")
    return sorted(categories)
