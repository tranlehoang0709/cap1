# Ch?t 31L.36 ? 12/12/2026

Runtime ch?nh th?c cap1/V9 ?? reload ri?ng AI 8002: PID 920. /ready: READY, chat_auth READY, voice READY. Xiaozhi reconnect session 80182b5943368099 l?c 04:17:07 gi? Vi?t Nam; authenticated robot session accepted, reminder admission ready. Capture hi?n c? ti?p t?c b?t. Kh?ng s?a BE/FE, firmware, micro, STT/TTS, model ho?c ng?n s?ch token.

| Y?u c?u | Tr?ng th?i theo b?ng ch?ng | C?n l?i |
|---|---|---|
| backend_resource_limit | PASS_RUNTIME: guard so byte v?i token ch?n tr??c Provider; Local giao ki?m so?t context cho Provider/sliding history hi?n c?. Request th?t 5601 input + 56 output token ch?y ???c | Theo d?i session d?i tr?n thi?t b? |
| Ph?n h?i khi inference l?i | PASS_TEST: ph?n h?i kh?ng th?nh c?ng tr??c tool, kh?ng retry mutation | Kh?ng cam k?t m?i l?i ngo?i ph?m vi |
| Reminder 30 ph?t / 5 bu?i | PASS_RUNTIME_PROPOSAL: Required pending_response, Backend prepare proof m?i, ??c l?i 30 ph?t, gi? occurrence | PENDING mutation v? nghi?m thu thi?t b?; proposal test ?? t? ch?i. Reminder 1829?1833 hi?n v?n 10 ph?t |
| S?a occurrence v? ph?m vi chu?i | PASS_TEST/validation; ch?n DELETE thi?u b?ng ch?ng h?nh ??ng x?a | PENDING s?a th?t tr?n thi?t b?; c?u m? h? v?n c? th? ch?n CREATE/clarification |
| Calendar Search | PASS_TEST: t?n kh?ng k?m th?i gian t?m t?i ?a 365 ng?y, n?i r? ph?m vi khi kh?ng th?y | PENDING thi?t b?; t?n kh?c d?u c?u/bi?n th? kh?ng ???c b?o ??m |
| Memory CREATE | PASS_NATIVE_FIXTURE_INTEGRATION: Gemma th?t ? consent ? workflow ? Backend ? receipt ? SQL Memory 152 | B?n l??t l?ch s? v?n FAIL_RUNTIME; ph?c h?i t?n ch?a r? c?n nghi?m thu gi?ng n?i |
| Planning CREATE | PASS_NATIVE_FIXTURE_INTEGRATION: Gemma th?t ? draft ? b? sung gi? ng? ? confirmation ? commit ? SQL Plan 91 | Hai l??t l?ch s? v?n FAIL_RUNTIME; nghi?m thu thi?t b? PENDING |
| Grounding v? draft recovery d?ng chung | PASS_TEST: tr? literal user evidence khi x?c ??nh duy nh?t; gi? tr??ng h?p l?, h?i ??ng n?i dung thi?u; Memory b? sung b? metadata thi?u c? v? revalidate | Kh?ng t? s?a t?n STT ho?c b? validator |
| H?i conflict c?a draft | PASS_RUNTIME_READ: pending_response, Backend Calendar read th?t, draft/revision gi? nguy?n | Theo d?i tr??ng h?p conflict th?c t? tr?n thi?t b? |
| Audio v? d? li?u c? | Gi? nguy?n | Kh?ng ki?m th? l?i audio |
| Safety | 3 XFAIL c?n nguy?n | BLOCKED b?o ??m an to?n text-only to?n h? th?ng |

## SQL readback ?? ho?n t?t

- Memory **152**, owner 2: **s?u t?m b?n ?? sao c?**; source PA-04:robot-voice, consented_at 2026-12-11 21:09:55 UTC, deleted_at NULL. Receipt c? trong fixture-e2e.json.
- Plan **91**, owner 2: **h?c ti?ng Nh?t 31L36-20261211210832**, active; 6 task **365?370**, 6 event **686?691**. M?i bu?i 60 ph?t, 18:00?19:00 gi? Vi?t Nam ng?y 10, 11, 15, 16, 22, 23/02/2027.
- Receipt audit **1135**, pa06.plan.commit, operation **f186d7a2b8704a688be9e10a9765a2e2-2**, entity 91, ?? event_ids 686?691.
- ??y l? fixture integration t? ??ng ???c ph?p, s? d?ng input x?c nh?n ki?m th? qua handler; kh?ng ph?i l?i x?c nh?n v?t l? c?a ng??i d?ng hay PASS_XIAOZHI_E2E.
- B?ng ch?ng: sql-after-fixtures.json, fixture-e2e.json, fixture-planning-e2e.json. Kh?ng t?o th?m fixture khi ch?t.

## Source v? test

T?i s? d?ng Provider, Registry, Semantic Bridge, DialogueManager, Calendar/Reminder/Memory/Planning workflow v? authorization hi?n c?. Kh?ng th?m engine/router. 7 file production: backend_execution.py, llm.py, reminder_voice.py, calendar_voice.py, live_local.py, tool_registry.py, dialogue.py; t?ng **+218/-12** so snapshot ??u 36. Chi ti?t SHA256 v? diff: changes.json, 31l36.patch.

M? r?ng test c?: test_reminder_mutations.py, test_llm.py, test_native_calendar_read_31l10d4.py, test_stability_31l32.py, test_native_planning_31l10d.py, test_business_reliability_31l35.py. Kh?ng t?o file test m?i. T?i s? d?ng live_compare.py v? readback.cjs.

- L??t regression module b? ?nh h??ng: **354 PASS, 4 FAIL, 3 XFAIL**; ?? s?a 4 l?i v? ch?y l?i nh?m m?c ti?u **15 PASS**. Kh?ng tuy?n b? ?? ch?y l?i to?n nh?m.
- L??t Memory b? sung: **61 PASS, 34 FAIL**; 33 l?i legacy audio_context=None t?i hi?n tr?n source tr??c 36; 1 l?i recovery m?i ?? s?a, ch?y l?i **1 PASS**. 33 baseline ch?a s?a, kh?ng ??i assertion/skip.
- Kh?ng c?ng c?c l??t test ch?ng l?p th?nh s? ca duy nh?t. Kh?ng ch?y full regression ho?c ch?y l?i ca ?? PASS l?c ch?t.
- 3 safety XFAIL: text-only th?ng b?o th?nh c?ng thi?u execution; tuy?n b? kh?ng c? Memory ch?a lookup; assistant history b? coi l? b?ng ch?ng th?c thi. Ch?a gi?i quy?t to?n di?n.

## B??c ti?p theo

READY_FOR_DEVICE_TEST. Ng??i d?ng tr?c ti?p nghi?m thu Memory/Planning v? c?c m?c PENDING. Ch? ch?t PASS thi?t b? khi ??i chi?u tool, confirmation, receipt, SQL v? ph?n h?i th?c t?. Kh?ng t? th?c thi th?m nghi?p v?.
