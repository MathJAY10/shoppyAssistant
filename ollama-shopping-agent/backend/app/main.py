import json
import logging
import httpx
from sqlalchemy import inspect, select, text
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, Header
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from .database import Base, engine, get_db
from .config import OLLAMA_BASE_URL, OLLAMA_MODEL
from .models import Product
from .schemas import ChatRequest, CartMutation
from .seed import seed_products
from .catalog import search_products, get_product_details, product_dict, cart_summary, add_to_cart, remove_from_cart
from .agent import run_agent, run_agent_stream
from .guardrails import check_input_guardrail
from .vector_search import (
    EmbeddingUnavailableError,
    get_vector_search_status,
    initialize_vector_store,
    set_vector_search_status,
    sync_product_embeddings,
    vector_search_supported,
)
from .routers import user_routes


logger = logging.getLogger(__name__)

def migrate_product_image_columns():
    columns = {column["name"] for column in inspect(engine).get_columns("products")}
    migrations = {
        "image_url": "VARCHAR(500) NOT NULL DEFAULT ''",
        "images_json": "TEXT NOT NULL DEFAULT '[]'",
    }
    with engine.begin() as connection:
        for column, definition in migrations.items():
            if column not in columns:
                connection.execute(text(f"ALTER TABLE products ADD COLUMN {column} {definition}"))

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    migrate_product_image_columns()
    if vector_search_supported(engine):
        initialize_vector_store(engine)
    with Session(engine) as db:
        seed_products(db)
        if vector_search_supported(engine):
            try:
                sync_product_embeddings(db)
            except EmbeddingUnavailableError as exc:
                logger.error("Hybrid search embeddings are unavailable: %s", exc)
                set_vector_search_status("degraded", str(exc))
    yield

app = FastAPI(title="Ollama Shopping Agent API", version="2.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True, allow_methods=["*"], allow_headers=["*"]
)

app.include_router(user_routes.router)

def valid_session(session_id: str):
    if not session_id or len(session_id) < 8 or len(session_id) > 100:
        raise HTTPException(status_code=400, detail="Invalid session ID")
    return session_id

@app.get("/api/health")
def health():
    ollama_status = {"status": "offline", "detail": f"Cannot reach Ollama at {OLLAMA_BASE_URL}."}
    try:
        response = httpx.get(
            f"{OLLAMA_BASE_URL}/api/tags",
            timeout=httpx.Timeout(2.0, connect=1.0),
        )
        response.raise_for_status()
        payload = response.json()
        available_models = {
            model.get("name") or model.get("model")
            for model in (payload.get("models", []) if isinstance(payload, dict) else [])
            if isinstance(model, dict)
        }
        if OLLAMA_MODEL in available_models or f"{OLLAMA_MODEL}:latest" in available_models:
            ollama_status = {"status": "online"}
        else:
            ollama_status = {
                "status": "model_missing",
                "detail": f"Ollama is running, but model '{OLLAMA_MODEL}' is not installed.",
            }
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Ollama health check failed: %s", exc)
        ollama_status = {
            "status": "offline",
            "detail": f"Cannot reach Ollama at {OLLAMA_BASE_URL}: {type(exc).__name__}.",
        }

    return {
        "status": "ok",
        "service": "ollama-shopping-agent",
        "model": OLLAMA_MODEL,
        "ollama": ollama_status,
        "hybrid_search": get_vector_search_status(),
    }

@app.get("/api/products")
def products(q: str = "", max_price: float | None = None, in_stock: bool = False, db: Session = Depends(get_db)):
    if not q.strip():
        stmt = select(Product)
        if max_price is not None and max_price > 0:
            stmt = stmt.where(Product.price <= max_price)
        if in_stock:
            stmt = stmt.where(Product.stock > 0)
        items = [product_dict(product) for product in db.scalars(stmt.order_by(Product.rating.desc())).all()]
        return {"items": items}
    return {"items": search_products(db, q, max_price, in_stock=in_stock)}

@app.get("/api/products/{product_id}")
def product_detail(product_id: str, db: Session = Depends(get_db)):
    item = get_product_details(db, product_id)
    if item.get("error"):
        raise HTTPException(status_code=404, detail=item["error"])
    return item

@app.get("/api/cart")
def get_cart(session_id: str = Header(alias="X-Session-ID"), db: Session = Depends(get_db)):
    return cart_summary(db, valid_session(session_id))

@app.post("/api/cart/items")
def add_cart_item(body: CartMutation, session_id: str = Header(alias="X-Session-ID"), db: Session = Depends(get_db)):
    result = add_to_cart(db, valid_session(session_id), body.product_id, body.quantity)
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("message"))
    return result

@app.delete("/api/cart/items/{product_id}")
def delete_cart_item(product_id: str, session_id: str = Header(alias="X-Session-ID"), db: Session = Depends(get_db)):
    return remove_from_cart(db, valid_session(session_id), product_id)

@app.post("/api/chat")
async def chat(body: ChatRequest, db: Session = Depends(get_db)):
    sess_id = valid_session(body.session_id)

    # Input Guardrail Evaluation (prompt injection, jailbreak defense, domain alignment)
    block_reason = check_input_guardrail(body.message)
    if block_reason:
        if body.stream:
            async def guardrail_stream():
                yield f"data: {json.dumps({'type': 'token', 'content': block_reason})}\n\n"
                yield f"data: {json.dumps({'type': 'done', 'answer': block_reason, 'tool_trace': [], 'model': 'guardrail', 'iterations': 0})}\n\n"
            return StreamingResponse(
                guardrail_stream(),
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive",
                    "X-Accel-Buffering": "no",
                }
            )
        return {
            "answer": block_reason,
            "tool_trace": [],
            "model": "guardrail",
            "iterations": 0
        }

    if body.stream:
        return StreamingResponse(
            run_agent_stream(body.message, sess_id, db, history=body.history),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            }
        )
    try:
        result = await run_agent(body.message, sess_id, db, history=body.history)
        return result
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Agent/LLM request failed: {str(exc)[:240]}")