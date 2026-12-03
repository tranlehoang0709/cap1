# AIVA-IoT — Deployment Guide (revision 2, review baseline)

**Date:** 02/12/2026. **Status:** Design-based runbook, pending repository/runtime verification. The source repository, release commit, manifests, environment examples and runtime logs were not included in the supplied ZIP. This guide distinguishes documented defaults from commands that require checking the repository. Never deploy with assumed credentials or unverified migrations.

## 1. Components and environment

| Component | Documented stack | Recorded development default (Architecture Design, Allocation View) |
|---|---|---|
| Web UI / BFF | Next.js, TypeScript, Three.js | 3100; `/login`, `/user/*`, `/admin/*`; BFF `/api/backend` |
| Backend | NestJS, TypeScript, mysql2 | 3000 |
| AI_SERVER | Python, FastAPI | 8002; device WebSocket `/ws/robot` |
| Database | MySQL 8 | 3306; schema `aiva_iot` |
| Local AI runtime | Optional configured OpenAI-compatible/llama.cpp runtime | 8001 in the architecture document; actual host/port configuration must be checked |
| Device | Xiaozhi ESP32-S3, ESP-IDF/C++ | Wi-Fi; INMP441, MAX98357A, TFT as documented |
| External dependencies | SMTP and configured cloud AI providers | Provider-specific endpoints; configured credentials |

Ports are recorded design defaults, not verified release ports or a count of physical machines. Local AI-04/AI-19 and OTA ADM-13/DEV-10 are P0 Sprint 4 scope with runtime/hardware conditions. P2 Internet Search, RAG and advanced memory remain conditional/deferred.

## 2. Before startup

1. Record the approved branch, commit, OS, Node/npm, Python, MySQL and ESP-IDF versions from the repository manifests and selected environment. Do not assume latest versions are compatible.
2. Obtain the release checkout in an isolated working directory. Inspect `package.json`, lockfiles, Python requirements, firmware build configuration, README and environment examples. Confirm commands and paths before executing. No credentials belong in source control or this guide.
3. Prepare a separate test database and a limited database account. Back up the target database before authorized changes; compare the approved 37-table design (31 core + 6 PA) to schema metadata and migration history. Use the project's documented migration command only after review. Do not apply schema changes merely to match the document.

## 3. Configuration register

The following are configuration **categories**, not asserted environment variable names. Copy the actual names from the release environment template and record only non-secret defaults in the handover.

| Service | Required configuration |
|---|---|
| Backend | DB host/port/schema/account; session/JWT configuration; SMTP host/port/credentials; allowed frontend origin; provider key storage; AI_SERVER URL; internal service authentication |
| Frontend | Backend/BFF target, web origin, session/cookie settings and port |
| AI_SERVER | Backend API URL/service credentials; device WebSocket settings; STT, LLM and TTS provider endpoints/model selection; provider timeouts; optional local runtime endpoint |
| Firmware | Approved ESP32-S3 target, Wi-Fi provisioning, backend/pairing endpoint, WebSocket address, TLS trust, audio/display configuration and persistent device credentials |

Use environment-specific secrets and avoid sharing tokens, passwords, Wi-Fi credentials or real customer data. Rotate any exposed secrets.

## 4. Startup order and checks

| Order | Step | Check |
|---|---|---|
| 1 | Start MySQL; confirm authorized schema and connection | Metadata, migration history, connectivity |
| 2 | Install and start Backend with repository scripts | Health endpoint from source; authorized API and DB connectivity |
| 3 | Install and start Frontend with repository scripts | `/login`, correct BFF target, Admin/User permission separation |
| 4 | If local AI is selected, start configured runtime and approved model | Model/provider readiness, capacity and controlled inference |
| 5 | Install AI_SERVER dependencies and start its documented entry point | Health/readiness and configured STT/LLM/TTS availability; authorized Backend connection |
| 6 | Build and flash approved firmware on the selected test board | Serial log, Wi-Fi, pairing/ownership, WebSocket authentication and reconnect |
| 7 | Verify integrated workflows in isolated environment | Login, data isolation, voice, PA confirmation, audio and OTA when authorized |

For Node services, `npm ci` is appropriate **only if** the selected checkout has a compatible `package-lock.json`. Inspect `npm run` for the actual build/dev/start scripts; do not guess the project-specific names. For Python, use an isolated virtual environment and install from the verified dependency file, then run the documented FastAPI entry point. For firmware, use the project's selected ESP-IDF or build wrapper and correct target/serial port. Exact working directories, commands and environment variable names remain pending source review.

## 5. Troubleshooting and release handover

| Symptom | Verify |
|---|---|
| Web login fails | Backend health, database connectivity, BFF URL, cookie/origin configuration and OTP/SMTP |
| AI health available but voice unavailable | Actual model readiness, provider credentials/quotas, STT/TTS configuration and internal authorization |
| Robot fails to connect | Wi-Fi, device identity, ownership, WebSocket route, TLS trust and clock |
| Audio or OTA fails | Selected board, peripheral pins, firmware version, integrity, authorized device and serial logs |
| Data schema differs | Stop and record the mismatch; request approval before migration |

Record exact checkout, commands, non-secret config values, endpoint checks, hardware, runtime, deployment topology, known limitations and evidence in the release handover. The architecture mean response target ≤3 seconds and planned 20-device benchmark are design targets only; do not report them as achieved without measurement. The four Test Case workbooks were excluded from this revision.
