# Prompt 31I.2 — Calendar & Reminder acceptance

PASS_TEST = dispatcher, actual test Backend and isolated MySQL or HTTP claim on that instance.
PASS_RUNTIME = observed on the real Xiaozhi and connected runtime.
MySQL fixture: localhost:43316, schema-only copy of the 37 runtime tables, fixture owners 9/10 and devices 4/5. Backend: localhost:43000.

| Case | PASS_TEST / FAIL | Xiaozhi runtime | Evidence |
| --- | --- | --- | --- |
| Calendar CREATE and 30-minute Reminder CREATE | PASS_TEST | PASS_RUNTIME 31H | Production event 20, reminder 3, WEB and VOICE pending |
| Calendar named query / reminder timing query | PASS_TEST | NOT TESTED 31I.1 | Test positive control: 15:00–16:00 / 14:50, offset 10, pending |
| UPDATE proposal and confirmed time change | PASS_TEST | NOT TESTED | Event 22 unchanged ID, 07:00–08:00 → 09:00–10:00; SQL unchanged before confirmation |
| Relative reminder follows event | PASS_TEST | NOT TESTED | Reminder 4 06:30 → 08:30, offset 30; WEB 5 and VOICE 6 pending and unchanged IDs |
| Offset 15 | PASS_TEST | NOT TESTED | Reminder 4 08:45, both channels pending |
| Disable and enable | PASS_TEST | NOT TESTED | Reminder pending → disabled → pending; both channels pending → cancelled → pending |
| Rename | PASS_TEST | NOT TESTED | Event 22 retains reminder 4 and delivery IDs |
| Change date then reject | PASS_TEST | NOT TESTED | Proposal produced, reject returns stopped; entire SQL snapshot unchanged |
| Cross-owner reminder lookup | PASS_TEST | NOT TESTED | Other fixture owner could not resolve the event |
| Cancel reminder, keep event | PASS_TEST | NOT TESTED | Reminder 4 and both deliveries cancelled; event remains scheduled; query labels old reminder cancelled |
| Cancel event with active reminder | PASS_TEST | NOT TESTED | Event 22 soft deleted; newly active reminder 5 and its WEB/VOICE deliveries cancelled |
| Read and claim after cancellation | FAIL before fix → PASS_TEST after fix | NOT TESTED | Queries exclude deleted event; when data fixture simulates due time, actual HTTP claims return only positive control reminder 8, repeats empty; deliveries 5–8 still cancelled with zero attempts |
 
No 31I.1 conversation turns in the latest real Xiaozhi capture window. Handshake alone is not a business PASS. Existing 31H baseline remains credited.
WEB claim before fix: HTTP 500, ER_BAD_FIELD_ERROR for p.deleted_at in the runtime 37-table layout. After fix the cached taskPlanSchema contract conditionally includes this predicate while preserving cancelled plan status filtering. Build and 80 targeted tests passed.
Baseline failures previously reported in 31I/31I.1 remain out of scope. Application runtime was not restarted or deployed for the Backend fix.
