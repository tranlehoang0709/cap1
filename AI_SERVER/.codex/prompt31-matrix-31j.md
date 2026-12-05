# Prompt 31J — Recurring Calendar & Conflict Acceptance

| Case | Status | Evidence |
| --- | --- | --- |
| Daily/weekly voice CREATE | FAIL | Dispatcher on two fresh authenticated fixture sessions produced COLLECTING_INFO with no recurrence_rule. Calendar _create_payload and Backend voice CREATE INSERT omit recurrence_rule. |
| Seven daily occurrences and weekly query | PASS_TEST | Seeded daily and weekly masters via isolated SQL, then real schedule.query returned seven daily 06:00–07:00 slots in 07–13 December and the weekly occurrence in range. |
| All seven reminders at series creation | BLOCKED | No verified recurring voice CREATE flow. |
| One bound reminder and moved occurrence | PASS_TEST | Event 26, original 2026-12-08T23:00:00.000Z, reminder 9 and WEB/VOICE 15/16. Move 06:00–07:00 to 07:00–08:00, reminder from 05:50 to 06:50 with offset 10. |
| Discard series edit | PASS_TEST | Proposal scopes remaining six occurrences, rejection leaves anchor and exception intact, no event.update HTTP. |
| Cancel moved/ordinary occurrence and series | PASS_TEST | Authenticated prepare/confirm, event.delete and readback. Overrides use original UTC keys; reminder and both deliveries cancelled, attempt_count 0; separate weekly master retained. |
| Recurring UPDATE conflict 0%, 20%, 30%, 40% | PASS_TEST | Real Backend 10-slot fixtures: no warning at 0%, count at 20% and 30%, recommendation only at 40%; generic confirmation did not mutate; explicit conflict consent at 40% committed once (HTTP 201), repeated consent did not write. |
| New series conflict, series title, conflict change/reconfirmation, owner crossover and cancelled delivery claim specifically for 31J | NOT TESTED end-to-end | Existing relevant regression suites: Python 34 and Backend 54 passed at 31J baseline. |
| Real Xiaozhi voice | NOT TESTED | No representative 31J turns recorded. Keep runtime isolated from mutation fixtures. |

All test writes used the existing isolated 37-table fixture on port 43316 with a separate Backend on 43000. No application source or schema changed.
