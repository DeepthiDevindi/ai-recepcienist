# English browser acceptance

The local demo uses a dedicated LiveKit worker, a development FastAPI token endpoint and an Angular client. Registration and model metadata are independent of actual media acceptance. See voice-metrics.log for numeric events, never for transcripts.

## Startup

Run from the repository root. The existing development .env must contain the LiveKit URL and API credentials, Deepgram and OpenAI keys, OPENAI_LLM_MODEL=gpt-4.1-mini, the ElevenLabs key and voice ID, ELEVENLABS_MODEL_ID=eleven_flash_v2_5 and optionally ENABLE_KRISP=true. Keep ENABLE_PAID_API_TESTS=false outside an explicitly approved test. Do not print .env.

```powershell
uv sync --locked --extra voice
docker compose up -d --wait db
uv run --locked --extra voice alembic upgrade head
uv run --locked --extra voice python -m backend.main
```

In another terminal run `uv run --locked --extra voice python -m voice_agent.worker`. Wait for worker_registered. In a third terminal run `cd frontend`, `npm.cmd ci` on first install, then `npm.cmd start`. Use http://127.0.0.1:4200 only. Do not restart running copies. All three processes must share the same local checkout. A plain uv sync without --extra voice removes optional packages.

## Authorization and data flow

Use a trusted single-user machine. Production has no token route. POST /api/v1/voice/session accepts only a loopback peer, exact host and browser origin, a custom header and an empty body. CORS is scoped to that origin in development. This protects against unrelated browser origins. Local processes can impersonate the browser. Do not expose ports or forward them.

Only after explicit approval and offline verification, arm one session with ENABLE_PAID_API_TESTS=true in .env. No server restart is required. Token creation immediately resets the file flag to false and issues a 60-second room-scoped microphone grant with explicit dispatch. The worker consumes a one-use ignored .env.session permit before inference. If a connection fails before consumption, leave the flag off and diagnose the stale permit before any separately authorized retry. No automatic paid retry. Never share browser network traces.

The worker uses LiveKit Agents 1.9.7, local Silero and LiveKit TurnDetector v1-mini, optional Krisp BVC, Deepgram nova-3 English, GPT-4.1 mini via the OpenAI SDK, and streaming ElevenLabs Flash v2.5. The LiveKit llm_node accepts only a forced structured tool call. Raw assistant text cannot reach TTS. Each turn uses at most six short context messages and a per-session product reference. Product replies are constructed from the same backend Python service inside the worker for this fictional fixture. External data and authenticated network tools remain deferred. Short controlled replies trade open-ended phrasing for factual checks. Ask again with the product name if a follow-up is ambiguous.

The browser holds text in memory until Clear, refresh or another session. Recording and session reporting are disabled in the worker. Providers receive the data needed to run the conversation and may retain operational records under account policies. Use fictional information only.

## One manual run

Use headphones, click Start conversation, grant microphone permission and confirm audible AI identification. Ask each question once. Compare the visible transcript with what was spoken and note pronunciation, clarity and pauses.

| Say | Expected fictional answer |
|---|---|
| Do you have cement? | 245 bags, 50 kg each |
| How much is one bag? | 2,350 rupees |
| What about twenty bags? | 47,000 rupees |
| Are you open on Sunday? | 9 AM to 1 PM |
| Do you have a cordless drill? | Cannot confirm |
| What products do you have? | Interrupt mid-answer with “What is the PVC pipe price?” and check that playback stops and the answer switches to 780 rupees per length |

Pause briefly within a question and leave a few seconds of silence. Check for premature or spurious turns. Verify mute, unmute, End conversation, microphone release and session_end. Stop after any failure. Inspect only the redacted events and report subjective quality separately.

## Budget and measurement

One session expires 300 seconds after token issuance. Further guards limit GPT to 12 requests with 100 completion tokens each, at most 300 characters per input message, and synthesized replies to 1,600 characters plus a short greeting. Speculative generation is disabled. The USD 1 estimate is a planning ceiling, not a provider billing control. At illustrative conservative rates of USD 0.20 per thousand synthesized characters, USD 0.01 per minute of recognition, USD 0.40/1.60 per million GPT input/output tokens and USD 0.05 per minute reserved for media and noise processing, 1,750 characters, five minutes and 100,000/1,200 GPT tokens total about USD 0.69. Check actual account plans and rounding. See [ElevenLabs](https://elevenlabs.io/pricing/api), [Deepgram](https://deepgram.com/pricing), [OpenAI](https://developers.openai.com/api/docs/models/gpt-4.1-mini) and [LiveKit](https://livekit.io/pricing).

The worker reports seconds for recognition finalization, GPT, tool, synthesis first audio and SDK end-to-end latency when available. The latter does not measure speaker output at the browser. Use the last cumulative STT seconds and TTS character counts, and sum GPT token events. Missing metrics are unknown. Reconcile charges separately with provider dashboards. No acceptance measurements have been recorded in this document.

## Validation

Run `uv run --locked --extra voice pytest -q`, `uv run --locked --extra voice ruff check .`, and `uv run --locked --extra voice ruff format --check .`. In frontend use `npm.cmd run build` and `npm.cmd test`. Only the separate `python -m voice_agent.preflight` command with the project interpreter checks provider metadata. It sends no speech or inference requests.
