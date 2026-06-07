# Multi-Agent Dispatcher

A prototype multi-agent AI dispatcher built with FastAPI, PostgreSQL, Redis, and React.

It demonstrates:

- AI task classification and decomposition into agent workflows
- Research, code, and data agent orchestration
- Vector memory storage with pgvector embeddings
- SSE-based chat streaming and a React frontend
- Docker Compose deployment with nginx reverse proxy

## Key Features

- **AI Task Dispatching**: User prompts are classified and routed to one or more specialized agents.
- **Memory Retrieval**: Relevant past turns are stored as embeddings and retrieved for context.
- **Streaming Chat**: User messages trigger an async dispatch run with live SSE updates.
- **Multi-Agent Coordination**: Supports research, code, and data agents using structured LLM outputs.
- **Frontend UI**: React UI for conversation management, streaming chat, and agent activity.
- **Containerized Deployment**: Docker Compose includes API, frontend, nginx, PostgreSQL, and Redis.

## Tech Stack

- Backend: Python, FastAPI, SQLAlchemy, Alembic
- Database: PostgreSQL with `pgvector`
- Cache / queue: Redis
- AI: Anthropic + OpenAI embeddings
- Frontend: React, Vite
- Reverse proxy: nginx

## Repository Structure

- `app/` — FastAPI application and AI orchestration logic
- `frontend/` — React application source
- `alembic/` — database migrations
- `docker-compose.yml` — container orchestration
- `Dockerfile` — API container build
- `requirements.txt` — Python dependencies
- `tests/` — backend test coverage

## Getting Started

### Prerequisites

- Docker & Docker Compose
- Python 3.11 (for local development)
- OpenAI API key
- Anthropic API key

### Local Development

1. Copy the environment file:

```bash
cp .env.example .env
```

2. Update `.env` with your keys and environment settings.

3. Build and start containers:

```bash
docker compose build
docker compose up -d
```

4. Apply database migrations:

```bash
docker compose run --rm api alembic upgrade head
```

5. Open the app in your browser:

```text
http://localhost/
```

### Running Tests

From the repository root:

```bash
python -m pytest tests
```

## Environment Variables

Required values in `.env`:

```env
OPENAI_API_KEY=your_openai_api_key
ANTHROPIC_API_KEY=your_anthropic_api_key
DATABASE_URL=postgresql+asyncpg://agentchat:agentchat@postgres:5432/agentchat
ALEMBIC_DATABASE_URL=postgresql+psycopg://agentchat:agentchat@postgres:5432/agentchat
REDIS_URL=redis://redis:6379
JWT_SECRET=change-me-in-production
JWT_EXPIRE_MINUTES=10080
```

## How It Works

1. The frontend sends a chat request to `/api/chat`.
2. The backend stores the user message and retrieves relevant memory embeddings.
3. A dispatcher classifies the task, decomposes it, validates dependencies, and executes agents.
4. Agents run asynchronously and can stream progress via SSE.
5. The final assistant answer is saved and returned to the frontend.

## Notes

- This project is designed as a portfolio example, showcasing AI orchestration and full-stack integration.
- The frontend currently communicates through an nginx proxy, so all API calls go to `/api`.
- For additional features, you can extend the memory system, improve agent streaming, or add user/session persistence.

## License

MIT License.
