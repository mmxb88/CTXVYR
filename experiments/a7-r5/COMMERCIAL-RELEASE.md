# Commercial pilot — release gates

## Product scope
Proposed first product: a local, Linux-first, developer-facing memory and context layer for AI agents. Use the already distributed MIT a7 core; add the R8 read-only routing candidate only after integration admission. Direct answers cover exact, host-selected project/time/key queries. Structured model restatements require explicit prepare/verify calls. Do not market general hallucination elimination, autonomous key selection, arbitrary natural-language routing, or action authorization.

## Evidence as of 2026-12-05
- R8 router: 18/18 functional checks and 2/2 targeted pin checks passed locally with the unchanged CPU/network/memory guard and verified 47 a7 Python runtime sources. The latter tests include valid candidates with the wrong project pin or old revision pin, plus positive controls.
- Model calls: zero. This is direct retrieval, not a model performance benchmark.
- Synthetic fixtures only; no simultaneous writer/reader stress qualification.
- R3 measured 67.54% fewer input tokens and 66.92% less cumulative inference time on eight synthetic paired tasks; both arms scored 0/8 exact answers with the 135M model. R7 separately resolved 8/8 structured tasks and accepted 7/8 model restatements. These are different experiments, not guarantees for customer workloads.
- a7 distribution remains unchanged. R8 is not installed in that distribution.

## Release-blocking gates, in order
1. Package the router as an opt-in integrated SDK surface, with strict host trust boundary and request-bound verification, fail-closed behavior and documented API contract. Validate concurrent readers/writers, stale pins, resource limits, malformed requests and recovery. Keep the existing public release intact until admission.
2. Produce a fresh versioned Linux candidate with reproducible hashes, isolated clean installation and end-to-end smoke tests against an actual agent client. Record compatibility explicitly; do not require Windows/macOS for the initial Linux pilot.
3. Provide a five-minute getting-started example, example project journal, API and troubleshooting guide, privacy/security limitations, support contact and release notes. No real customer secrets in examples.
4. Verify the existing public landing page, installation links, optional supporter checkout and cancellation flow. No new paid infrastructure or price changes. Current optional supporter offer (30 days free then USD 0.99/month) is an existing proposal; do not assert that live billing works without verification. MIT core remains free.
5. Recruit pilot users with consent, obtain real-world usability and performance feedback, and fix blocking issues. Collect minimal aggregate measurements only. Publish clearly labeled evidence and launch the commercial pilot only when the above gates pass.

## Out of scope for the initial pilot
New model acquisitions, broad model rankings, repeated historical benchmarks without a release-blocking change, autonomous execution, multi-tenant hosted service, native Windows/macOS claims, and unapproved expenses. Expand scope after the pilot.

## R8 reproduction
Run test_router.py with the authenticated a7 wheel as its positional argument, then test_pin.py in the same verified installed runtime, under the independent original sandbox. No model is required. The pin is not authentication and must be held by the trusted host together with the request scope. R8 does not itself qualify concurrent access, prevent false journal contents, or enforce authorization.
