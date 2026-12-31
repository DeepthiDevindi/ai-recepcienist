# System boundaries

**Phase 1** See [browser voice setup and acceptance](PHASE_1.md) for current commands, one-shot permissions and measurement limits. The initial baseline below describes Phase 0.

The browser client, API and worker run locally. The client joins LiveKit Cloud with a scoped token. In the demo the worker imports the read-only synthetic tool module directly. The diagrams show the eventual production boundaries. The planned Linux deployment separates one FastAPI modular monolith from a latency-sensitive LiveKit Agents worker. Nginx terminates browser HTTPS. Keep PostgreSQL private. Restrict PBX signaling and media to authorized peers.

```mermaid
flowchart LR
  Caller --> SLT[SLT-Mobitel SIP trunk] --> PBX[Asterisk PJSIP] --> SIP[LiveKit SIP] --> Room[LiveKit Cloud]
  Browser -->|WebRTC| Room
  Browser -->|HTTPS| Nginx --> API[FastAPI]
  Room --> Worker[LiveKit Agents] --> Audio[Krisp where supported, Silero VAD and turn detection]
  Audio --> STT[Deepgram Nova-3] --> GPT[OpenAI GPT]
  GPT -->|tool request via worker| API
  API -->|verified result| Validate[Response validation]
  GPT --> Validate --> TTS[ElevenLabs Flash or Turbo] --> Room
  Room -->|return audio| SIP --> PBX --> SLT --> Caller
```

Browser testing will obtain a short-lived scoped room token through FastAPI and join the same worker without SIP. The worker owns streaming, interruptions, language and ephemeral conversation state. FastAPI authenticates every tool invocation and owns transactions. Only validated results may support factual answers.

```mermaid
flowchart TD
  API[Versioned API] --> Policy[Identity, tenant and role checks]
  Policy --> Tools[Approved business tools and LangGraph]
  Tools --> Adapter[CompanyReader] --> Company[Company API or read-only database]
  Tools --> Retrieval[Hybrid knowledge retrieval]
  Retrieval --> AppDB[Application PostgreSQL]
  Policy --> Repositories --> AppDB
  API --> Metrics[Redacted events and evaluation]
```

Application storage will hold tenant and user configuration, receptionist settings, documents, embeddings, call metadata, consented transcripts, evaluation and audit records. Company operational truth stays external. Alembic owns only the local app schema. See the five decisions in adr/.
