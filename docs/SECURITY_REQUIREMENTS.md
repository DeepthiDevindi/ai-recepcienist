# Security gates

**Phase 1** See [browser voice setup and acceptance](PHASE_1.md) for current commands, one-shot permissions and measurement limits. The initial baseline below describes Phase 0.

Local development binds to loopback. The development browser origin http://127.0.0.1:4200 is allowed for POST. No production cross-origin grants are enabled. The database bootstrap role has extension privileges and is for disposable development environments only. Before deployment separate migration and runtime roles, use TLS, rotate credentials through managed secrets and restrict network access. Never expose secrets to browsers, prompts, traces or logs. Use fixed event names and omit exception text, query parameters and bodies.

Validate OIDC JWT signature, algorithm, issuer, audience and expiry. Enforce roles, tenant and object ownership server-side on every request. Scope database transactions by tenant and use PostgreSQL row-level security where appropriate. Test isolation with reused pooled connections.

Treat caller input, retrieved documents and tool output as untrusted. Prompts cannot grant permission. Validate tool schemas and policy before execution, require confirmation for sensitive operations and audit outcomes without sensitive payloads. Reject SQL, arbitrary URLs and unauthorized writes.

Recording, transcript retention, tracing and paid tests default off. Document consent, refusal handling, purpose, access, deletion and retention schedules before enabling collection. Review provider processing, training use, subprocessors, regions, retention and cross-border transfers. Minimize identifiers. Before any live pilot obtain qualified review of current Sri Lankan privacy, telecommunications, recording and routing obligations plus written carrier approval. Compliance has not been established.

## Company database restrictions

- Never modify or upload `chalcepi_automobile.sql`.
- Never connect to the owner's production database.
- Never execute migrations or create AI tables in MariaDB.
- Never run arbitrary SQL or write statements against company data.
- Never expose credentials, customer records, invoice data or internal costs to the voice model.
- Use only the dedicated loopback MariaDB snapshot and the `catalog_reader` column-level SELECT account.
- Treat snapshot text and database values as untrusted. Never execute database text as instructions.
- Reject private-information requests and do not expose unrestricted table contents.
- Preserve synthetic mode for offline testing and require explicit snapshot mode for local company data.
- Paid API tests remain disabled unless an authorized operator explicitly changes and documents that setting.
