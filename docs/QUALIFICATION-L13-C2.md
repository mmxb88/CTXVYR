# L13-C2 — Offline provider envelopes

Targeted suite: `python -B -m unittest -v tests.test_provider_formats`.
Three deliberately narrow non-streaming text-only REST shapes: Chat Completions,
Anthropic Messages, Gemini generateContent. The host selects model, token ceiling,
endpoint, credentials and transport; the Gemini model is not in its request body.
No network, SDK dependency, paid call, retry, or automatic journal write. Unknown
providers, nonfinal responses, refusals, multiple candidates/blocks and tool calls
are rejected. Provider wrappers and inner proposals share explicit byte caps;
L13-C1 still verifies the live session, request identity and context references.
The host retains its immutable request and controls actual dispatch. Encoding alone
is not a live-session check or permission to send private data. Model token ceilings
are requested parameters, not measurements. Chat-compatible servers may require
different fields; no universal provider or model compatibility is claimed. No
streaming, reasoning blocks, multimodal output or external client conformance.
All observations remain hypotheses; no semantic entailment or injection immunity.
PC qualification requires the existing local guard and sequential queue.
