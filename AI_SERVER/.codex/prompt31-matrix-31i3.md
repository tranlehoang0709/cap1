# Prompt 31I.3

| Case | Evidence | Status |
| --- | --- | --- |
| Day list, named with day, named upcoming, start, end, duration | Dispatcher + HTTP Backend + isolated 37-table MySQL | PASS_TEST |
| Reminder timing | Dispatcher returned 03:39 local and offset 10, matching fixture MySQL 20:39:29 UTC. Control was made due in 31I.2. | PASS_TEST |
| Missing or cancelled event, cross-owner | Dispatcher + isolated Backend/MySQL excluded the target | PASS_TEST |
| Query regressions | 93 Python tests; includes 31F date follow-up, 31I.1, Planning and multi-intent | PASS_TEST |
| Gemma fallback with unresolved reference | Actual model exceeded 5 second deadline | FAIL for this probe |
| Additional natural Task/Plan/Memory forms, duplicate active title, pending preservation against actual MySQL | No dedicated end-to-end evidence | NOT TESTED |
| Latest real Xiaozhi session | STT success and schedule HTTP success are logged, but no raw capture for the reported utterance | NOT TESTED for 31I.3 |
| Deployment | Backend build and health, AI health, Gateway listener and Funnel route verified. Awaiting new device handshake. | NOT TESTED on device |

Baseline replay before the fix reproduced the named query filtering against a title ending in “khi”. The runtime database was not mutated. Fixture services were shut down after testing.

### Final acceptance, 04/12/2026 UTC+7

- 04:09:00, session be5cc9ccda4673e2 authenticated. VOICE enabled, HTTPS origin valid.
- 69064503 — PASS_RUNTIME daily list, Backend schedule.query HTTP 200, Japanese 07:00–08:00 and English 19:00–20:00, playback ACK.
- d49e028f / eb1fa59c — FAIL_RUNTIME, STT lost the Calendar noun and title, then Memory fallback timed out around 5 seconds.
- 5aeb79ac — FAIL_RUNTIME, STT altered title; routing unknown, Recovery clarified. No playback completion ACK.
- c80f66f9 — FAIL_RUNTIME, STT changed activity title and question-initial khi nao was not admitted as Calendar. Fixture now verifies question-initial admission; PASS_TEST, runtime retest pending.
- Start/end/duration, reminder timing, and follow-up retain PASS_TEST where recorded above, NOT TESTED on device in this capture. No mutation observed. Active pending preservation NOT TESTED.

### Final status after the 04:12 restart

- PASS_RUNTIME handshake and VOICE admission in session f4b5f330b1fd85b0 at 04:12:22 UTC+7. Capture armed by startup; no turn capture or additional turn status in this session at last inspection.
- PASS_RUNTIME general date-list from the preceding 31I.3 capture. Named timing query retains PASS_TEST after the final fix; runtime retest NOT TESTED. No new evidence to reclassify earlier STT or routing failures.
- Close 31I at the verified level and start 31J baseline. No further parser compensation for isolated STT errors.
