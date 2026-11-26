# 🛒 ShoppyAssistant — Local-First AI Shopping Agent

ShoppyAssistant is a full-stack, local-first conversational e-commerce shopping agent powered by **Ollama (`llama3.2`)**, **FastAPI**, and **React + Vite**.

Unlike basic chatbots that simply generate text, ShoppyAssistant executes **real-time function/tool calling** to query a live product catalog, perform side-by-side comparisons, verify inventory stock, and manage isolated shopping carts.

---

## 🌟 Key Features

- **⚡ Real-Time Streaming (SSE)**: Words and product cards stream progressively to the browser using Server-Sent Events.
- **🛠️ Autonomous Tool Calling**: Ollama decides when and which tools to call (`search_products`, `compare_products`, `get_product_details`, `check_availability`, `add_to_cart`, `remove_from_cart`, `get_cart`).
- **🛡️ Built-in Security Guardrails (`guardrails.py`)**: Intercepts prompt injection attempts, system prompt extraction, and off-topic requests (code generation, homework, politics) with zero overhead.
- **🔄 Auto-Recovery & Self-Healing**:
  - Automatically catches and executes leaked JSON function calls if smaller models output them in text.
  - Multi-turn pronoun resolution: resolves vague references like *"add it"*, *"yes add to cart"* to the intended product ID from conversation history.
  - Auto-injects cart actions if the model attempts to compare when the user explicitly asked to add an item.
- **🔍 Intelligent NLP Search**: Strips conversational stopwords (`under`, `budget`, `find`), maps colloquial synonyms (`fridge` → `refrigerator`, `phone` → `smartphone`), and isolates brands and categories automatically.
- **🎨 Modern Dark UI**: Two-column layout with a sticky discovery panel, internal thin scrollbar, and slide-out cart drawer.
- **🧪 100% Tested**: Automated Pytest test suite covering search, comparisons, stock, cart, and guardrails.

---

## 🏛️ Architecture

```
User (Browser :5173) ──► React + Vite UI
                             │
                             ▼  POST /api/chat (SSE Stream)
                     FastAPI Backend (:8000)
                             │
              ┌──────────────┴──────────────┐
              ▼                             ▼
       Guardrail Filter               Agent Brain
       (guardrails.py)                (agent.py)
              │                             │
              │ (Safe)                      ▼
              └────────────────────► Ollama (:11434 / :18080)
                                            │ (Tool Call)
                                            ▼
                                   Catalog Business Logic
                                      (catalog.py)
                                            │
                                            ▼
                                  SQLite / PostgreSQL
                                    (shopping.db)
```

---

## 📋 Prerequisites

Before running the application, make sure you have:

1. **Ollama** installed: [https://ollama.com/download](https://ollama.com/download)
2. **Python 3.10+**
3. **Node.js 18+** & npm
4. *(Optional)* **Docker & Docker Compose**

---

## 🚀 Quick Start (Local Setup)

### Step 1: Start Ollama & Pull the Model

Open your terminal and pull the default model:
```bash
ollama pull llama3.2
```

Ensure the Ollama server is running (default port is `11434`):
```bash
ollama serve
```

---

### Step 2: Start the Backend (FastAPI)

#### On Windows (PowerShell):
```powershell
cd backend

# Create virtual environment
python -m venv .venv

# Activate virtual environment
.\.venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt

# Start FastAPI server
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

#### On macOS / Linux (Bash):
```bash
cd backend

# Create virtual environment
python3 -m venv .venv

# Activate virtual environment
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Start FastAPI server
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

* **API Health Check**: http://localhost:8000/api/health
* **Swagger API Docs**: http://localhost:8000/docs

---

### Step 3: Start the Frontend (React + Vite)

Open a **new terminal**:

```bash
cd frontend

# Install node dependencies
npm install

# Start Vite dev server
npm run dev
```

* **Frontend UI**: http://localhost:5173

---

## 🐳 Option 2: Run with Docker Compose

If you have Docker Desktop installed, you can spin up the full stack (PostgreSQL + FastAPI + Vite Frontend):

```bash
# Copy environment template
cp .env.example .env

# Build and start all containers
docker compose up --build
```

Docker Compose serves the frontend at http://localhost:5174 by default, keeping it separate from a local Vite server on port `5173`. Set `FRONTEND_PORT` to use another available host port.
The Docker backend API is available at http://localhost:8002 by default, keeping it separate from a local backend on port `8000`. Set `BACKEND_PORT` to use another available host port; the frontend container continues to reach the backend over Docker's internal network.
The Docker backend connects to Ollama at `http://host.docker.internal:18080` by default. Set `OLLAMA_DOCKER_BASE_URL` if Ollama is exposed on a different host port; `OLLAMA_BASE_URL` is for running the backend directly on the host.
PostgreSQL uses the pgvector-enabled `pgvector/pg16` image. Compose uses PostgreSQL by default even if `DATABASE_URL` is set to SQLite for local development; set `DOCKER_DATABASE_URL` only to override the Compose backend's connection. Before starting the stack, install the configured local Ollama embedding model with `ollama pull nomic-embed-text` (or pull the model set in `.env`). On backend startup, product descriptions and features are embedded and indexed; changes are re-indexed automatically. Hybrid search combines semantic similarity with the existing lexical search and continues with lexical results if the embedding model is unavailable. The API health response reports the hybrid-search status.

To stop containers:
```bash
docker compose down
```

PostgreSQL is exposed on host port `5439` by default to avoid conflicts with a local PostgreSQL service on `5432`. Set `POSTGRES_PORT` in `.env` if you need a different host port.

---

## ⚙️ Environment Variables

Create or edit `.env` in this directory (see `.env.example`):

| Variable | Default Value | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./shopping.db` | Database connection string (SQLite zero-config or PostgreSQL) |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama API endpoint (`http://host.docker.internal:11434` in Docker) |
| `OLLAMA_MODEL` | `llama3.2:latest` | Target Ollama model name (e.g. `llama3.2`, `qwen2.5:3b`) |
| `OLLAMA_TIMEOUT_SECONDS` | `120` | Request timeout for LLM inference |
| `MAX_TOOL_ITERATIONS` | `6` | Maximum tool-calling loop steps per message |
| `OLLAMA_EMBEDDING_MODEL` | `nomic-embed-text` | Ollama model used to embed product and search text |
| `OLLAMA_EMBEDDING_DIMENSIONS` | `768` | Embedding vector dimensions returned by the configured model |
| `OLLAMA_EMBEDDING_TIMEOUT_SECONDS` | `60` | Request timeout for embedding generation |
| `OLLAMA_EMBEDDING_MIN_SIMILARITY` | `0.55` | Minimum cosine similarity for adding a semantic product match |

---

## 🧪 Running Automated Tests

Run the full pytest suite from the backend directory:

```bash
cd backend
python -m pytest tests/
```

All 11 unit tests verify:
- Function schemas and tool definitions
- Intelligent catalog search & synonym normalization
- Filtering out wrong brands/categories
- Product comparisons (single and multi-id queries)
- Cart operations (add, view, remove, stock boundaries)
- Guardrails against prompt injection and jailbreaks
