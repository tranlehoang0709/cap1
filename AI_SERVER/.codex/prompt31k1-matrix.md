| Scenario | Status | Evidence |
| --- | --- | --- |
| COMPLETE, REOPEN, CANCEL | PASS_TEST | Dispatcher, real isolated Backend and MySQL 37-table fixture |
| Priority LOW, MEDIUM, HIGH and filtering | PASS_TEST | Dispatcher writes with readback and subsequent filtered queries |
| URGENT | BLOCKED | Backend supports three priority values |
| Progress with five active children | PASS_TEST | 0%, 20%, 40%, 100%, 80%; after cancelling reopened child, 4/4 = 100% |
| Context after replay, rejection, owner isolation | PASS_TEST | Final runtime evidence; repeated confirmation did not execute a second mutation |
| Duplicate title selection | PASS_TEST | Selection log, two candidates with dates and rejection |
| Deadline WEB / VOICE | PASS_TEST | Same warning IDs on reopen, cancelled on complete and cancel, unchanged on rejection |
| Planning rollback | PASS_TEST | Isolated MySQL forced second insert failure, zero surviving plan or first task |
| Xiaozhi physical, deployment readiness, handshake, VOICE admission | NOT TESTED | Existing services were not restarted |
