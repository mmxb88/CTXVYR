<p align="center"><img src="assets/readme/hero.svg" alt="CTXVYR — local-first context engineering" width="100%"></p>

<p align="center"><b>Research and development workspace</b></p>
<p align="center"><a href="README.fr.md">Français</a> · <a href="https://github.com/mmxb88/CTXVYR-public">Public product and downloads</a> · <a href="docs/ROADMAP.md">Research roadmap</a> · <a href="LICENSE">MIT</a></p>

CTXVYR (formerly AI Context Optimizer) is a local-first context engineering and cognitive integrity project for AI agents. Its objective is to preserve project continuity through a transactional journal, bounded retrieval, evidence tracking and validated recovery.

This repository contains development material and partial source synchronization. For reproducible distribution packages and current release evidence, use the separate [public product repository](https://github.com/mmxb88/CTXVYR-public).

## Current priority

Hosted MCP plugin for ChatGPT, Claude, Gemini, Qwen, DeepSeek, Kimi, GLM, ERNIE and compatible assistants; Windows executable work suspended. Reuse the existing engine, establish remote transport and tenant isolation, then qualify client interoperability and submit for directory review. No hosted connector or directory approval yet. [Release gates](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/agent-plugin-roadmap.md).

[Cross-platform integration matrix](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/agent-platform-matrix.md).

## Start here

To use CTXVYR rather than inspect development sources, choose a path in the product repository:

- [Windows graphical demonstration](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/start-here.md#windows-graphical-demonstration) — three synthetic scenarios.
- [Linux R192 preview](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/start-here.md#linux-r192-preview) — controlled preparation and installation.
- [MCP developer pilot](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/start-here.md#mcp-developer-pilot) · [PyPI alpha](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/start-here.md#pypi-alpha).

[Step-by-step guide](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/start-here.md). Usage instructions are centralized in the product repository to prevent drift.

## 01 — Research objectives

- Preserve goals and constraints across sessions, without silently converting hypotheses into facts.
- Bound context selection and report insufficient capacity explicitly.
- Reconstruct the last validated state, keeping unconfirmed operations pending.
- Separate recorded knowledge from execution authority.

## 02 — System architecture

<img src="assets/readme/architecture.svg" alt="Conceptual journal, retrieval, verification and result flow" width="100%">

<p align="center"><img src="assets/readme/context-continuity.gif" alt="Illustrated context continuity: record, retrieve and resume" width="720"></p>

*Conceptual illustrations, not recordings of live execution.*

The original research scope uses Python and SQLite, with versioned, project-isolated knowledge and evidence. The local MCP interface is an experimental integration; the journal and its imported content are data, never permissions.

## 03 — Structured response verification

<p align="center"><img src="assets/readme/response-verification.gif" alt="Illustration: a matching synthetic value is accepted; an invented value is refused" width="720"></p>

*Illustrative example grounded in the [original engine's Windows router evidence](https://github.com/mmxb88/CTXVYR-public/blob/main/experimental/windows-native-r192/windows-real-router-evidence.json). Not a general natural-language truth detector.*

## 04 — Current distribution and evidence

| Development track | Status and scope |
| --- | --- |
| R192 consolidated Linux | [Public preview and qualification](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/r192-preview.md). Original bundled candidate: 204 checks; pinned third-party acquisition and fresh installation also verified separately on Debian WSL2 x86-64 / Python 3.13.5. |
| Native Windows research | [Authenticated supervised router](https://github.com/mmxb88/CTXVYR-public/blob/main/experimental/windows-native-r192/windows-integrated-router-evidence.json), 8/8 synthetic integration tests. |
| Windows graphical demonstration | [Download and guide](https://github.com/mmxb88/CTXVYR-public/tree/main/dist/windows-router-preview), 8/8 automated GUI tests. Not full native installation. |
| Public PyPI alpha | [0.1.0a6.post1](https://pypi.org/project/ctxvyr/0.1.0a6.post1/), separate experimental distribution. |

These results have different scopes. Production security, universal cognitive accuracy, token savings, full Windows/macOS distribution and Windows desktop compatibility are not established. No private or user research data are included in the published demos.

## 05 — Engineering references

[Development roadmap](docs/ROADMAP.md) · [Public architecture](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/architecture.md) · [Security and limitations](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/security.md) · [Public release notes](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/r192-release-notes.md)

<details>
<summary>Historical development README</summary>

[Preserved original README](docs/README-history-2026-12-06.md). Its initial scope and older status statements are historical.
</details>

---

Created by **Maher Daoud Brikci** · Copyright (c) 2026 · [MIT License](LICENSE)
