# Product requirements

Develop a commercially reliable AI telephone receptionist platform for Sri Lankan service companies.

The application must eventually allow customers to call an ordinary Sri Lankan telephone number and communicate naturally with an AI receptionist instead of a human receptionist.

The AI must understand customer questions, retrieve accurate information from existing company databases, respond naturally, maintain conversation context and execute authorized business workflows.

The initial implementation will support English. Sinhala and Tamil support will be introduced in later phases without rebuilding the core architecture.

This project is being developed by a single developer. Prioritize accuracy, reliability, maintainability, security and practical implementation.

Use authorized, fresh company facts and ask for clarification when identity or intent is uncertain. Confirm sensitive fields before action. Fail safely on timeouts and offer human help. Keep modules independently testable within a single repository. Require repeatable installs, tenant isolation, minimal retention, observable latency and reproducible regression tests. Each increment must fit a single maintainer's review and operational capacity. See ROADMAP.md for delivery gates.
