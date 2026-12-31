# Stack and evidence

**Phase 1** See [browser voice setup and acceptance](PHASE_1.md) for current commands, one-shot permissions and measurement limits. The initial baseline below describes Phase 0.

Phase numbers indicate first planned use. Resolution means Python package metadata agreed in uv.lock. It does not establish provider access, media quality or runtime interoperability.

| Phase | Selection and purpose | Evidence |
|---|---|---|
| 0 | Python 3.12, uv, FastAPI, Pydantic Settings and Pydantic for configuration and HTTP schemas, Uvicorn for serving, HTTPX for ASGI tests | Local environment and lock |
| 0 | SQLAlchemy sessions, psycopg driver, Alembic transactional migrations, PostgreSQL 17 with pgvector 0.8.1 in Docker Compose | Local integration test requires migrated service |
| 0 | Structured Python logging, Pytest, pytest-asyncio, Ruff | Local checks |
| 0 | Git history, GitHub hosting and GitHub Actions automation | Local Git only, CI defined |
| 0 | Windows development with Docker Desktop and WSL2 | WSL2 detected |
| 1 | LiveKit Cloud rooms and LiveKit Agents 1.9.7, Silero VAD, LiveKit Turn Detector, optional Krisp noise cancellation | Agents and matching Silero and detector plugins resolved. Cloud registration and local construction verified. Live audio and Krisp activation pending |
| 1 | Streaming Deepgram Nova-3 recognition, OpenAI GPT API reasoning and tool calls, ElevenLabs Flash/Turbo speech | Matching LiveKit plugins 1.9.7 resolved with OpenAI 3.77.0. Metadata access verified, audio pending |
| 1, 7 | Angular 22, TypeScript 6.0, RxJS 7, Angular Material and Reactive Forms, HTML5 and SCSS for browser controls, LiveKit JavaScript SDK for audio | Node 24.18.1 meets Angular 22 range ^24.15.0. Angular 22.3.4 build passed with LiveKit client 2.26.3 |
| 1, 7 | Playwright browser checks, ESLint and Prettier for frontend quality | Deferred |
| 2 | JiWER and custom speech and conversation datasets, LiveKit Agent Testing, LiveKit Analytics and LangSmith for evaluation and tracing | Deferred pending privacy review |
| 3 | Company APIs or read-only MySQL, MariaDB, PostgreSQL or Microsoft SQL Server adapters for live facts | Synthetic contract only |
| 3, 8 | OpenID Connect, JWT validation, role-based access control, tenant isolation, PostgreSQL row-level security and HTTPS/TLS | Required before real data access, untested |
| 4 | OpenAI Embeddings with pgvector and PostgreSQL full-text search for Hybrid RAG | Retrieval deferred |
| 5 | LangGraph 1.3.6 for controlled workflows and LangChain Core 1.9.8 for messages and tools | Resolved together, runtime bridge pending |
| 6 | SLT-Mobitel Enterprise SIP Trunk, Asterisk PBX, PJSIP and LiveKit SIP for call routing, Linphone for testing | Carrier and lab checks pending |
| 7 | Chart.js for usage and quality charts | Deferred |
| 8 | Ubuntu LTS, Docker and Nginx for hosting and reverse proxy | Production unverified |

References for rechecking before implementation include [Angular versions](https://angular.dev/reference/versions), LiveKit plugin guides for [Deepgram](https://docs.livekit.io/agents/models/stt/deepgram/), [OpenAI](https://docs.livekit.io/agents/models/llm/openai/) and [ElevenLabs](https://docs.livekit.io/agents/models/tts/elevenlabs/), [LangGraph](https://docs.langchain.com/oss/python/langgraph/quickstart) and [pgvector](https://github.com/pgvector/pgvector). Use the locked package metadata for exact transitive versions. Do not install extras until their phase.
