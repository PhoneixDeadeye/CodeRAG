# 🤖 CodeRAG: The Intelligent Repository Assistant

> **Chat with your codebase.** CodeRAG ingests Git repositories, understands code structure, and answers engineering questions with a hybrid RAG pipeline and configurable Gemini, OpenAI, or Anthropic models.

> **Release status:** public deployment is still on hold. See [the release plan](./PLAN.md) and [current verification report](./REPORT.md) before treating any feature list here as launch evidence.

## 🚀 Key Features

-   **🧠 Semantic Understanding**: Uses provider-backed embeddings and hybrid retrieval to understand the *intent* of your code.
-   **🔎 Hybrid Code Search**: Combines BM25 text retrieval, Qdrant vectors, and optional reranking over bounded repository checkouts.
-   **🔄 Code Diff Analysis**: AI-powered explanation of code changes between git revisions.
-   **📊 RAG Evaluation**: Built-in pipeline to measure faithfulness and relevance of answers.
-   **📈 Observability**: Prometheus metrics for monitoring LLM latency and ingestion jobs.
-   **🕸️ Smart Ingestion**:
    -   Ignores noise (`node_modules`, `lockfiles`).
    -   Respects language syntax (Python, JS, TS, Go, Rust) via Tree-sitter.
    -   Background job processing for repository checkouts up to the configured size and file-count limits.
-   **💻 Modern Stack**: FastAPI (Async), React + Tailwind, Playwright E2E Tests.

---

## 🏗️ Architecture

```mermaid
graph LR
    User[User] -->|Repo/Diff| Frontend[React Frontend]
    User -->|Question| Frontend
    Frontend -->|API Config| API[FastAPI Backend]
    
    subgraph Background Workers
        API -->|Enqueue Job| Worker[Celery Worker]
        Worker -->|Clone & Chunk| Ingest[Ingestion Engine]
        Ingest -->|Embed| Gemini[Google Gemini API]
        Gemini -->|Vectors| Qdrant[Qdrant Vector DB]
    end
    
    subgraph RAG Loop
        API -->|Query| Retriever[Hybrid Retriever (BM25 + Vector)]
        Retriever -->|Re-rank| CrossEncoder[Cross-Encoder]
        CrossEncoder -->|Context| LLM[Configured Chat Model]
        LLM -->|Answer + Sources| API
    end
```

## 🛠️ Tech Stack

-   **Frontend**: React (Vite), TypeScript, Tailwind CSS, Lucide Icons.
-   **Backend**: Python, FastAPI, Uvicorn, SQLAlchemy (Async).
-   **AI/ML**: LangChain, configurable chat models, Google embeddings, Qdrant, Sentence Transformers.
-   **Tools**: GitPython, Tree-sitter, Playwright (E2E), Prometheus.


---

## ⚡ Quick Start

### Prerequisites
- Docker Engine and Docker Compose v2 for the complete local service stack
-   Node.js 22 (the version used by CI)
-   Python 3.11 (runtime and development locks target CPython 3.11)
-   A [Google AI Studio API Key](https://aistudio.google.com/app/apikey) only when testing live Gemini calls

### 1. Configure a no-cost local run
Copy `.env.example` to `.env` (`Copy-Item .env.example .env` in PowerShell or `cp .env.example .env` in Bash). Set the local provider values below:
```bash
DEFAULT_LLM_PROVIDER=fake
CHAT_MODEL=deterministic-chat-v1
ALLOW_FAKE_PROVIDER=true
ENABLE_RERANKER=false
GOOGLE_API_KEY=
SECRET_KEY=replace_with_a_random_value_at_least_32_characters_long
POSTGRES_PASSWORD=local_development_only_change_me
```

Start PostgreSQL, Redis, Qdrant, the API, worker, and frontend together:
```bash
docker compose --env-file .env up --build -d
docker compose --env-file .env ps
```

Open `http://localhost:5173`, register or choose guest mode, ingest a small public repository, and try a question. Fake mode makes no paid provider calls and returns a fixed smoke-test response; it verifies the application flow, not answer quality. For live Gemini, set `DEFAULT_LLM_PROVIDER=gemini` and a valid `GOOGLE_API_KEY`. Token reservations are estimates, not a dollar-spend guarantee; keep provider-side spending limits in place.

### 2. Run backend development tools
To run the API directly on your host instead of in Compose, PostgreSQL, Redis, and Qdrant must already be running and the service URLs in `.env` must point to them. Create and activate a Python 3.11 virtual environment, then install the lock for your platform.

Windows x86-64 PowerShell:
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --require-hashes -r requirements-win-dev.lock
```

Linux x86-64:
```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements-linux-dev.lock
```

Start the API with `uvicorn app.api.main:app --reload --host 0.0.0.0 --port 8000`. The API docs are at `http://localhost:8000/docs`.

### 3. Frontend Setup
Open a new terminal, navigate to the frontend folder, and start the UI:
```bash
cd frontend

# Install the pinned Node dependency tree
npm ci

# Start the dev server
npm run dev
```
*Frontend will start at `http://localhost:5173`*

### 4. First Run
1. Open your browser and navigate to `http://localhost:5173`
2. Create an account (register) or use guest mode
3. Ingest your first repository using the sidebar
4. Start chatting with your codebase!

---

## 🐳 Docker Compose

The Compose stack is the recommended way to run the full application locally. Public deployment remains on hold until the gates in [PLAN.md](./PLAN.md) have evidence; follow [DEPLOYMENT.md](./DEPLOYMENT.md) only after that review.

```bash
# Configure .env first, then start the complete stack
docker compose --env-file .env up --build -d

# Check services (the frontend is at http://localhost:5173)
docker compose --env-file .env ps
```

See [DEPLOYMENT.md](./DEPLOYMENT.md) for complete production deployment guide.

---

## 🧪 Testing

### Backend Tests
Run the backend test suite with pytest:
```bash
# From the project root
python -m pytest -q --tb=short
```

### Frontend Tests

From `frontend/`, run the component tests, lint, and production build:

```bash
npm test -- --run
npm run lint
npm run build
```

### Browser E2E Tests (Playwright)

The CI workflow boots the production Compose stack with the deterministic fake
provider, installs the browsers, and runs the browser suite. A local run needs
the same full stack and Playwright browsers:

```bash
npm ci
npx playwright install
npm test
```

On Linux, use `npx playwright install --with-deps` to install required system
libraries as well. See [CONTRIBUTING.md](./CONTRIBUTING.md) for the offline
backend test configuration.


---

## 📖 Usage Guide

1.  **Ingest a Repository**:
    -   Open the sidebar.
    -   Paste a public GitHub URL (e.g., `https://github.com/langchain-ai/langchain`).
    -   Click **Ingest Repository**. This clones the repo and builds the vector index locally.
    
2.  **Ask Questions**:
    -   "How is authentication handled in `auth.py`?"
    -   "Explain the dependency injection pattern used here."
    -   "Where is the main entry point?"

3.  **Inspect Sources**:
    -   Click **View Source Documents** below any AI response to see the raw code chunks retrieved by the engine.

4.  **Analyze Diffs**:
    -   Navigate to the **Files Explorer**.
    -   Select a file and click "View History".
    -   Select code changes to see an AI-generated explanation of the diff.

5.  **Export Chat**:
    -   Click the "Export" button in the chat header to download the session as Markdown, HTML, or JSON.


---

## 📂 Project Structure

```
CodeRAG/
├── app/                       # Backend Application Package
│   ├── api/                   # API Layer
│   │   ├── main.py            # FastAPI Application entry point
│   │   ├── routers/           # API route handlers
│   │   │   ├── auth.py        # Authentication endpoints
│   │   │   ├── repos.py       # Repository management
│   │   │   ├── chat.py        # Chat/RAG endpoints
│   │   │   ├── files.py       # File browsing
│   │   │   └── ...            # Other routers
│   │   ├── middleware.py      # Request tracing, security headers
│   │   └── rate_limiter.py    # Rate limiting logic
│   │
│   ├── core/                  # Core Infrastructure
│   │   ├── config.py          # Application settings
│   │   ├── database.py        # SQLAlchemy models & session
│   │   ├── errors.py          # Custom exception handlers
│   │   ├── logging_config.py  # Centralized logging
│   │   └── utils.py           # Path validation, helpers
│   │
│   └── services/              # Business Logic
│       ├── auth.py            # JWT authentication
│       ├── ingest.py          # Git cloning & code chunking
│       ├── rag_engine.py      # Vector DB & LLM Chain
│       ├── worker.py          # Background job processing
│       └── metrics.py         # Prometheus observability
│
├── tests/                     # Backend test suite
├── frontend/                  # React Application
│   ├── src/
│   │   ├── components/        # ChatInterface, Sidebar, etc.
│   │   ├── lib/               # API clients
│   │   └── App.tsx            # Main layout
│   └── vite.config.ts         # Build config
│
├── e2e/                       # Playwright E2E tests
├── requirements.txt           # Python dependencies
├── Dockerfile                 # Container config
└── .env                       # API Keys (Not committed)
```

## 📄 License
[MIT](./LICENSE)

## 🔐 Security

Report vulnerabilities privately using the process in [SECURITY.md](./SECURITY.md).

---

## 📚 Documentation

- **[API Documentation](./API_DOCS.md)** - Complete API reference
- **[Deployment Guide](./DEPLOYMENT.md)** - Production deployment instructions
- **[Maintenance Script](./maintenance.py)** - Database optimization and health checks

---

## ✨ Features & Highlights

### Implemented Features
- ✅ Hybrid retrieval with BM25, Qdrant vector search, and optional reranking
- ✅ Background job processing for repository ingestion
- ✅ JWT authentication with guest mode support
- ✅ Rate limiting and security hardening
- ✅ Comprehensive error handling and logging
- ✅ Docker support with multi-stage builds
- ✅ Health checks and Prometheus metrics
- ✅ Session management and chat history
- ✅ Real-time streaming responses (SSE)
- ✅ AI-powered code diff analysis
- ✅ Qdrant vector persistence + Celery background ingestion
- ✅ Strict SSRF-safe repository URL validation
- ✅ Refresh token rotation with server-side revocation tracking
- ✅ File upload for contextual chat
- ✅ Multi-repository support
- ✅ Export to Markdown/HTML/JSON
- ✅ WebSocket support for real-time chat
- ✅ Code search and symbol indexing
- ✅ Secret scanning and redaction

### Performance Optimizations
- QA chain caching with 1-hour TTL
- Batch embedding processing with rate limiting
- Database connection pooling (production)
- Frontend code splitting and lazy loading
- GZip compression for API responses
- Qdrant vector persistence
- LRU cache eviction for memory management

### Security Features
- Secret key validation on startup
- CORS configuration
- SQL injection prevention (SQLAlchemy ORM)
- Input validation with Pydantic
- SSRF protection (GitHub URL validation only)
- Secret pattern detection and redaction
- Non-root Docker container user
- Security headers middleware

---

## 🔧 Maintenance

Run the maintenance script to optimize performance:

```bash
# Run all maintenance tasks
python maintenance.py

# Or specific tasks
python maintenance.py --db-only          # Optimize database
python maintenance.py --jobs-only        # Cleanup old jobs
python maintenance.py --repos-only       # Remove stale repos
python maintenance.py --report-only      # Generate health report
```

Generates:
- Database optimization (VACUUM, ANALYZE)
- Old job cleanup
- Stale repository removal
- System health report (saved to `health_report.json`)

---

## 🚀 Next Steps

After initial setup:

1. **Configure production settings** - See [DEPLOYMENT.md](./DEPLOYMENT.md)
2. **Set up monitoring** - Enable Prometheus metrics scraping
3. **Configure backups** - Automate database backups
4. **Scale workers** - Adjust worker count for your load
5. **Enable HTTPS** - Use reverse proxy (Nginx) with SSL

---

## 🙏 Acknowledgments

Built with:
- [FastAPI](https://fastapi.tiangolo.com/) - Modern Python web framework
- [LangChain](https://python.langchain.com/) - LLM application framework
- [Google Gemini](https://ai.google.dev/) - State-of-the-art LLM
- [Qdrant](https://qdrant.tech/) - Vector search and persistence
- [React](https://react.dev/) - UI library
- [Tailwind CSS](https://tailwindcss.com/) - Utility-first CSS

---

**Made with ❤️ for developers who want to understand their codebases better.**
