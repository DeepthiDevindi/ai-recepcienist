# AI Receptionist | Sri Lanka

[Phase 4 startup, dashboard, architecture and offline verification](docs/PHASE_4.md)

**Phase 1** See [browser voice setup and acceptance](docs/PHASE_1.md) for current commands, one-shot permissions and measurement limits. The initial baseline below describes Phase 0.

Phase 0 provides a local FastAPI service, PostgreSQL with vector search support and a typed company read interface. Phase 1 adds the English voice worker and Angular Voice Lab. Only an authorized session can start inference.

Start with [development setup](docs/DEVELOPMENT_SETUP.md), [architecture](docs/ARCHITECTURE.md) and the [roadmap](docs/ROADMAP.md). The repository root is the existing project6 workspace. Future components use README boundaries until implementation.

GET /health reports process health. GET /ready requires the local database and installed vector extension (503 otherwise). GET /api/v1/status reports phase and API version. Development OpenAPI UI is at /docs.
