import hashlib
import json
import math

import httpx
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from .config import (
    OLLAMA_BASE_URL,
    OLLAMA_EMBEDDING_DIMENSIONS,
    OLLAMA_EMBEDDING_MIN_SIMILARITY,
    OLLAMA_EMBEDDING_MODEL,
    OLLAMA_EMBEDDING_TIMEOUT_SECONDS,
)
from .models import Product

EMBEDDING_BATCH_SIZE = 32
_status = {"status": "disabled", "detail": "Vector search requires PostgreSQL."}


class EmbeddingUnavailableError(RuntimeError):
    pass


def vector_search_supported(engine: Engine) -> bool:
    return engine.dialect.name == "postgresql"


def get_vector_search_status() -> dict:
    return dict(_status)


def set_vector_search_status(status: str, detail: str) -> None:
    _status.update({"status": status, "detail": detail})


def initialize_vector_store(engine: Engine) -> None:
    if not vector_search_supported(engine):
        set_vector_search_status("disabled", "Vector search requires PostgreSQL.")
        return

    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        connection.execute(text(
            f"""
            CREATE TABLE IF NOT EXISTS product_embeddings (
                product_id VARCHAR(32) PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
                content_hash VARCHAR(64) NOT NULL,
                embedding vector({OLLAMA_EMBEDDING_DIMENSIONS}) NOT NULL
            )
            """
        ))
        connection.execute(text(
            """
            CREATE INDEX IF NOT EXISTS ix_product_embeddings_hnsw
            ON product_embeddings USING hnsw (embedding vector_cosine_ops)
            """
        ))

    set_vector_search_status("indexing", "Preparing product embeddings.")


def product_embedding_text(product: Product) -> str:
    features = json.loads(product.features_json or "[]")
    return "\n".join((
        f"Product: {product.name}",
        f"Brand: {product.brand}",
        f"Category: {product.category}",
        f"Description: {product.description or ''}",
        f"Features: {', '.join(features)}",
    ))


def _content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _vector_literal(vector: list[float]) -> str:
    if len(vector) != OLLAMA_EMBEDDING_DIMENSIONS:
        raise EmbeddingUnavailableError(
            f"Embedding dimension mismatch: expected {OLLAMA_EMBEDDING_DIMENSIONS}, got {len(vector)}."
        )
    try:
        values = [float(value) for value in vector]
    except (TypeError, ValueError) as exc:
        raise EmbeddingUnavailableError("Ollama returned a non-numeric embedding value.") from exc
    if not all(math.isfinite(value) for value in values):
        raise EmbeddingUnavailableError("Ollama returned a non-finite embedding value.")
    return "[" + ",".join(str(value) for value in values) + "]"


def embed_texts(inputs: list[str]) -> list[list[float]]:
    try:
        with httpx.Client(timeout=OLLAMA_EMBEDDING_TIMEOUT_SECONDS) as client:
            response = client.post(
                f"{OLLAMA_BASE_URL}/api/embed",
                json={"model": OLLAMA_EMBEDDING_MODEL, "input": inputs},
            )
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise EmbeddingUnavailableError(
            f"Ollama embedding request failed for model '{OLLAMA_EMBEDDING_MODEL}': {exc}"
        ) from exc

    if not isinstance(payload, dict):
        raise EmbeddingUnavailableError("Ollama returned an invalid embedding response.")
    embeddings = payload.get("embeddings")
    if not isinstance(embeddings, list) or len(embeddings) != len(inputs):
        raise EmbeddingUnavailableError("Ollama returned an invalid embedding response.")
    for vector in embeddings:
        if not isinstance(vector, list):
            raise EmbeddingUnavailableError("Ollama returned a malformed product embedding.")
        _vector_literal(vector)
    return embeddings


def sync_product_embeddings(db: Session) -> int:
    products = db.query(Product).all()
    existing_hashes = dict(db.execute(text(
        "SELECT product_id, content_hash FROM product_embeddings"
    )).all())

    changed = []
    for product in products:
        content = product_embedding_text(product)
        digest = _content_hash(content)
        if existing_hashes.get(product.id) != digest:
            changed.append((product, content, digest))

    for offset in range(0, len(changed), EMBEDDING_BATCH_SIZE):
        batch = changed[offset:offset + EMBEDDING_BATCH_SIZE]
        vectors = embed_texts([content for _, content, _ in batch])
        db.execute(text(
            """
            INSERT INTO product_embeddings (product_id, content_hash, embedding)
            VALUES (:product_id, :content_hash, CAST(:embedding AS vector))
            ON CONFLICT (product_id) DO UPDATE
            SET content_hash = EXCLUDED.content_hash, embedding = EXCLUDED.embedding
            """
        ), [
            {
                "product_id": product.id,
                "content_hash": digest,
                "embedding": _vector_literal(vector),
            }
            for (product, _, digest), vector in zip(batch, vectors)
        ])
    db.commit()
    set_vector_search_status(
        "ready",
        f"Indexed {len(products)} products; refreshed {len(changed)} embeddings.",
    )
    return len(changed)


def semantic_product_ids(
    db: Session,
    query: str,
    *,
    brand: str | None,
    category: str | None,
    max_price: float | None,
    in_stock: bool,
    limit: int,
    min_similarity: float,
) -> list[str]:
    vector = embed_texts([query])[0]
    filters = []
    parameters = {"embedding": _vector_literal(vector), "limit": limit}
    if brand:
        filters.append("p.brand ILIKE :brand")
        parameters["brand"] = f"%{brand}%"
    if category:
        filters.append("p.category ILIKE :category")
        parameters["category"] = f"%{category}%"
    if max_price is not None and max_price > 0:
        filters.append("p.price <= :max_price")
        parameters["max_price"] = max_price
    if in_stock:
        filters.append("p.stock > 0")

    where_clause = f"WHERE {' AND '.join(filters)}" if filters else ""
    rows = db.execute(text(
        f"""
        SELECT p.id
        FROM products AS p
        JOIN product_embeddings AS e ON e.product_id = p.id
        {where_clause}
        {"AND" if where_clause else "WHERE"}
            1 - (e.embedding <=> CAST(:embedding AS vector)) >= :min_similarity
        ORDER BY e.embedding <=> CAST(:embedding AS vector), p.rating DESC
        LIMIT :limit
        """
    ), {**parameters, "min_similarity": min_similarity}).all()
    return [row[0] for row in rows]
