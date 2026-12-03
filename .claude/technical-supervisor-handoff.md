# Technical Supervisor handoff (no secrets)

Updated: 2026-12-03 (Manager session)

## Repo
Branch tichhopv5, HEAD e1c4f711 (verified). Uncommitted: Codex changes in
AI_SERVER (llama.py, runtime_config.py, llm_config.py, local_stt_config.py,
robot_config.py, lan_robot.py, robot_websocket.py), CMake/Kconfig of xiaozhi-esp32,
new board dir esp32-s3-n16r8, new tests (test_dev_robot_hybrid_router.py,
test_llm_model_id_windows.py, test_local_remote_security.py,
test_robot_gateway_local_mode.py), reports/, .audit-docs/, .claude/.
live_local.py is being modified by the Coder (current round).
No commit/push allowed.

## Owner goal and scope
See technical-supervisor.md. Only AI_SERVER + ESP32. No BE/FE/MySQL.

## Approved by Owner (2026-12-03 prompt)
- Restart llama-server with original config; fallbacks A/B/C only if OOM.
- Narrow fix of robot_websocket.py so ai_mode=="local" uses transcript_handler
  / Hybrid Router (reuse live_local.py; no second router).
- ESP32 over LAN, firmware connection config only; TCP 8081 only for Private +
  LocalSubnet; no firewall disable; no TLS/auth disable.
- Conditional flash via COM4 (no erase_flash, no NVS wipe).
- Start only: llama-server 8001, ngrok (current URL), AI_SERVER 8002, gateway 8081.
- Follow-up prompt: may check/install a compatible ESP-IDF if needed (prefer F:),
  not default 6.0.x. No network profile change.

## Verified facts
- llama-server original config (ctx 8192, ngl 999, Vulkan, np auto=4) loads OK after reboot;
  health 200; unauthenticated 401; Vietnamese chat 523 ms. Logs: reports/llama-attempts/.
- ngrok https://thickness-outshine-gathering.ngrok-free.dev -> 8001: health 200, /v1/models OK.
- Cause of P0: robot_websocket.py local branch builds AIOrchestrator without
  transcript_handler; create_local_robot needs Backend session.
- Tester: tests/test_dev_robot_hybrid_router.py AC-01..AC-11; pre-fix 8 FAIL
  (transcript_handler is None) + 2 PASS baseline. Run with
  AI_SERVER_BACKEND_MODE=development-mock and .venv python.
- Firmware USB provisioning `ws <url>` accepts only wss:// (usb_provision.h);
  default N16R8_LOCAL_URL is old Cloudflare tunnel. ws:// LAN needs firmware change.
- /ws/dev-robot is served by scripts/run_dev.py (allowed_networks default
  loopback, bearer token); run_robot_gateway.py is Tailscale/integrated only.
- COM4 = CH343 present. Both active NICs (192.168.1.91, 192.168.42.31) are Public profile.
- ESP-IDF v6.0.2 FOUND (Owner confirmed): IDF_PATH=F:\ngonnguvisual\v6.0.2\esp-idf,
  IDF_TOOLS_PATH=F:\ngonnguvisual\Espressif; `. .\export.ps1` then `idf.py --version` OK.
  (Earlier "not found" was wrong: only C:/E: were searched.)
- Pending Owner choice: transport (ws:// LAN vs Funnel vs self-signed) and a
  8081 firewall rule on the Public-profile Ethernet card.

## Supervisor directive (2026-12-03)
- P1 source: live_local.py semantic_fallback catches every analyzer.analyze exception ->
  generic reply; only error_type in trace. Need AC for root cause per exception class.
- ESP32 least change: ws:// LAN needs usb_provision.h + local_connection.h edit (+ESP-IDF);
  Owner must pick transport. Do not disable TLS.

## Open items
P0 coder fix in progress -> Tester independent run + regressions.
P1 Analyzer "Toi chua xac dinh duoc yeu cau": test full pipeline incl. planning_flow.
P1 ESP32 WSS: decide TLS cert strategy vs ws:// firmware change; toolchain.
P2 real voice E2E and benchmark.

## 2026-12-03 Review WIP Coder: /ws/dev-robot -> Hybrid Router (HEAD e1c4f711, chua ban giao)
- live_local.py: tach transcript_handler thanh make_local_transcript_handler (refactor thuan, create_local_robot goi lai, hanh vi /ws/robot giu nguyen ve logic).
- robot_websocket.py:252-316 nhanh ai_mode=="local" moi: gate development-mock, fail-closed STT/TTS load, reuse handle_local_voice_transcript + CalendarVoiceWorkflow(schedule_query_only=True), BackendScheduleAdapter("","") -> unavailable. 1 orchestrator/session.
- Ghi chu: test thieu AC03 (unclear -> Gemma Analyzer -> validation); imports trong ham; PA01_TRACE log chi so ky tu. Cho Coder ban giao + Tester chay test_dev_robot_hybrid_router + regression live_local/lan_robot.

## 2026-12-03 Supervisor review: ngrok -> /ws/dev-robot (Owner: no Tailscale/Cloudflare/Caddy; Gemma direct 127.0.0.1:8001/v1)
- Board N16R8 (config.local.json variant `-local`): AIVA_DEV_VOICE=y, NO AIVA_LAN_BOOTSTRAP (Kconfig depends on BOARD_TYPE_AIVA_IOT_S3_ST7789 -> impossible on N16R8), NO DUAL_CONNECTION_MODE. Firmware sends `Authorization: Bearer <nvs websocket/token>` only.
- usb_provision.h verbs: proof/ws/record/stop/reboot. `ws <wss-url>` forces token="" -> with DEV_VOICE, missing_token => connect refused (SERVER_ERROR). No USB verb sets token. => USB-only provisioning CANNOT authenticate to /ws/dev-robot. Board ctor writes only url/version when url empty (no token).
- Server: /ws/dev-robot non-integrated => Bearer == AI_SERVER_ROBOT_TOKEN; loopback peer passes default allowed_networks; ws scheme OK on this path. AI_SERVER_BACKEND_MODE default is `integrated` -> must set development-mock.
- P1: local_connection.h contains a hardcoded dev token (secret in source, untracked dir); rotate when changing; never commit.
- Minimal fix needs reflash: extend `ws <url> <token>` (or new `token` verb) in usb_provision.h; then USB set url=wss://<ngrok-domain>/ws/dev-robot + token. Flash/NVS write requires Owner approval.
