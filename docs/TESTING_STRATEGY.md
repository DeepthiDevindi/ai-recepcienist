# Verification

**Phase 1** See [browser voice setup and acceptance](PHASE_1.md) for current commands, one-shot permissions and measurement limits. The initial baseline below describes Phase 0.

Use the commands in DEVELOPMENT_SETUP.md. Unit tests exercise ASGI lifespan, safe failures, settings and synthetic tenant boundaries offline. Integration tests require the migrated Compose service and check live readiness, revision and a vector operation. CI starts a fresh service and runs the same checks. Keep remote CI untriggered during setup.

Later add Playwright browser tests, LiveKit Agent Testing with simulated tools, held-out speech and conversation suites, and controlled SIP tests. Require explicit approval and budget before paid evaluation. Never automatically retry paid requests. Track failures by dataset version and block releases using ACCURACY_REQUIREMENTS.md.
