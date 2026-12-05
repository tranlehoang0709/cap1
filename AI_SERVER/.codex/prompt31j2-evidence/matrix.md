# 31J.2 final acceptance

| Case | Result | Evidence |
| --- | --- | --- |
| 07–13 Dec, one Calendar and one Reminder confirmation | PASS_TEST | Independent fixture owner 10/device 5; one event.create 201, 7/7 reminders. Owner 9 trajectory confirmed 7 distinct IDs and 14 delivery rows, 05:50 local. |
| Repeat Calendar and Reminder confirmations | PASS_TEST | Repeated signed CREATE returns old event id; repeated series-confirm HTTP returns the stored result, no added rows. |
| Owner isolation / rejection | PASS_TEST | Other owner cannot consume proof (409). Explicit rejection retires proof (later HTTP 409), no reminder. |
| Partial success | PASS_TEST | Equivalent reminder inserted through another dispatcher session after proposal. Batch reports 2/3 created, one failed, no duplicates or replay. |
| Recurring CREATE conflict | PASS_TEST | Real dispatcher/Backend/MySQL for 0/10, 2/10, 3/10 and 4/10. Generic confirmation never wrote in conflicted cases; only 40% recommended changing time. |
| Conflict changes before commit | PASS_TEST | A second real Calendar CREATE committed after original confirmation and before its mutation. 409 with no write, proposal refreshed to 1/2; explicit consent committed. |
| Draft date/time/recurrence revision | PASS_TEST | Changed daily 03–08 Feb 22–23h to Thursdays 04–25 Feb 20–21h. New proof bound four sessions, then one master committed. |
| Rename, move/cancel moved occurrence and whole series | PASS_TEST | Stable IDs after rename and move, only one reminder moved to 06:50; single cancellation affected two deliveries, series cancellation affected all 14. |
| WEB/VOICE claim after cancellation | PASS_TEST | Due-time fixture with positive control. Both real HTTP APIs returned only active reminder; canceled deliveries stayed canceled and all attempt counters zero. |
| Real Xiaozhi | NOT TESTED | Deployment requested; real-device mutation needs an isolated identity. |

72 Python and 84 Backend tests passed. Production schema and data were left in place. No automatic retry of failed or uncertain reminder writes.

Deployment on 04/12/2026 UTC+7: Backend PID 6188 and AI_SERVER PID 11952 READY. Session 513e00d02bd7ccb3 accepted at 04:40:55, VOICE enabled and origin valid. Capture armed for 20 turns or 15 minutes, no voice mutation on production. Physical device was authenticated on the production connection; fixture owner/device were separately verified through isolated device delegation.
