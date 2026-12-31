# Phase 2 readiness

## English

English browser voice is ready for offline validation and remains at the live paid-approval boundary.
The existing snapshot adapter, tool validation and deterministic response templates are preserved.

## Sinhala

Provider metadata verification found:

- Deepgram Nova-3 reports streaming Sinhala (`si`/`si-LK`) support.
- The configured ElevenLabs Flash v2.5 API model metadata does not advertise Sinhala.
- Therefore Sinhala live voice is explicitly disabled in configuration and UI.
- Sinhala STT preparation and refusal templates exist, but live Sinhala accuracy is not verified.
- No unsupported TTS fallback is configured.

## Provider metadata

The provider preflight performs metadata-only requests for OpenAI, Deepgram and ElevenLabs.
It does not send media or prompts and does not run paid speech inference.

## Cost boundary

Paid API testing remains disabled.
Live testing requires explicit authorization and a provider-compatible Sinhala TTS model where applicable.
