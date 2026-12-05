# Prompt 31K — Task acceptance

Test resources: dispatcher text, Backend HTTP port 43000, isolated MySQL port 43316 with the 37 runtime tables. No direct INSERT to seed tasks.

| Acceptance | Status | Evidence |
| --- | --- | --- |
| Create parent and collect missing due date | PASS_TEST | Owner 10 task 22, HIGH, due 20 Dec 18:00 local |
| Create five subtasks | PASS_TEST | IDs 23–27 all have parent_task_id 22 and due dates 10/12/14/17/19 Dec |
| Rename and edit deadline | PASS_TEST | Child 23 renamed, due shifted to 11 Dec; parent due shifted to 21 Dec, priority HIGH retained |
| Reject and repeat confirmation | PASS_TEST | Rejected title absent; repeated LOW/MEDIUM creates did not duplicate tasks |
| Priority at creation/filter/order | PASS_TEST | LOW/MEDIUM/HIGH persistence and dispatcher filtering. Website Backend ordering returned HIGH then MEDIUM then LOW. URGENT refused because Backend enum contract has no such level. |
| Edit priority via voice | BLOCKED | Voice task update contract scope currently title/content/deadline. |
| Today, incomplete, upcoming | PASS_TEST | Today empty, incomplete list returned all matching rows, upcoming empty for fixture due dates outside scope. |
| Task progress and contextual reads | PASS_TEST at 0% | Named progress, then remaining children and deadline resolved via authenticated task ID. |
| Complete, reopen, cancel saved tasks | FAIL/BLOCKED | Dispatcher returned fallback/non-mutation, no supported confirmation-bound voice path verified. Web has separate endpoints. |
| 20%, 40%, 100%, 80%; cancellation denominator | NOT TESTED | Required dispatcher state transitions above unavailable. |
| Duplicate-title selection | NOT TESTED | No end-to-end case run. |
| Owner isolation | PASS_TEST | Other owner could not resolve renamed child. |
| Deadline warning sync upon due-date change | PASS_TEST | Parent old 17/19 Dec cancelled, new 18/20 Dec scheduled. Child old 7/9 cancelled, new 8/10 scheduled. Cancellation effects NOT TESTED. |
| Xiaozhi | NOT TESTED | No runtime mutation performed. |

Root cause: Task title lookup/list/subtask SQL referenced personal_tasks.event_id and personal_plans.deleted_at absent in the 37-table fixture. Reused taskPlanSchema optional-column detection. Dispatcher now uses the specific Task parser for explicit single commands and Task reads despite unrelated advisory feature hints.
