# AIVA-IoT – Final Test Report (recorded status, draft)

Source: the four Test Case workbooks included in the supplied ZIP; Testing sheets only. No tests were executed in this revision. Build/commit, environment and evidence attachment are not verified.

| Sprint | PASS | FAIL | BLOCKED | PENDING | Total |
|---|---:|---:|---:|---:|---:|
| 1 | 6 | 0 | 6 | 0 | 12 |
| 2 | 6 | 0 | 5 | 0 | 11 |
| 3 | 5 | 0 | 1 | 5 | 11 |
| 4 | 1 | 0 | 9 | 1 | 11 |

## Recorded test cases
| Sprint | Local case ID | Test ref. | Description | Recorded result |
|---|---|---|---|---|
| 1 | S1-TESTING_01 | TC-3.1.4.1 | Test MySQL migrations and data integrity | BLOCKED |
| 1 | S1-TESTING_02 | TC-3.1.4.2 | Test JWT and RBAC for Admin and User roles | PASS |
| 1 | S1-TESTING_03 | TC-3.1.4.3 | Test registration, login and session refresh | PASS |
| 1 | S1-TESTING_04 | TC-3.1.4.4 | Test pairing-code expiration and one-time use | PASS |
| 1 | S1-TESTING_05 | TC-3.1.4.5 | Test that one robot cannot be assigned to two Users | PASS |
| 1 | S1-TESTING_06 | TC-3.1.4.6 | Test approval and rejection of device-link requests | PASS |
| 1 | S1-TESTING_07 | TC-3.1.4.7 | Test authentication for a robot whose access was revoked | PASS |
| 1 | S1-TESTING_08 | TC-3.1.4.8 | Test the WebSocket handshake on a real device | BLOCKED |
| 1 | S1-TESTING_09 | TC-3.1.4.9 | Test microphone Opus upload to the server | BLOCKED |
| 1 | S1-TESTING_10 | TC-3.1.4.10 | Test audio decoding and speaker playback | BLOCKED |
| 1 | S1-TESTING_11 | TC-3.1.4.11 | Test Wi-Fi loss and automatic reconnect | BLOCKED |
| 1 | S1-TESTING_12 | TC-3.1.4.12 | Test the half-duplex listening/playback flow | BLOCKED |
| 2 | S2-TESTING_01 | TC-3.2.4.1 | Test the end-to-end Cloud STT to LLM to TTS conversation | BLOCKED |
| 2 | S2-TESTING_02 | TC-3.2.4.2 | Test that recording does not occur while TTS is playing | BLOCKED |
| 2 | S2-TESTING_03 | TC-3.2.4.3 | Test timeout, disconnect and session recovery | BLOCKED |
| 2 | S2-TESTING_04 | TC-3.2.4.4 | Test Admin Provider switching and configuration effect | PASS |
| 2 | S2-TESTING_05 | TC-3.2.4.5 | Test that the System API Key is not exposed | PASS |
| 2 | S2-TESTING_06 | TC-3.2.4.6 | Test quota below-limit and over-limit behavior | PASS |
| 2 | S2-TESTING_07 | TC-3.2.4.7 | Test ownership revocation and robot reset flow | PASS |
| 2 | S2-TESTING_08 | TC-3.2.4.8 | Test the Admin/User UI against the real Backend | BLOCKED |
| 2 | S2-TESTING_09 | TC-3.2.4.9 | Test AI Profile, language and TTS voice behavior | PASS |
| 2 | S2-TESTING_10 | TC-3.2.4.10 | Test User and robot access to conversation history | PASS |
| 2 | S2-TESTING_11 | TC-3.2.4.11 | Test audio compatibility on two XiaoZhi devices | BLOCKED |
| 3 | S3-TESTING_01 | TC-3.3.4.1 | Test calendar event CRUD with user ownership | PASS |
| 3 | S3-TESTING_02 | TC-3.3.4.2 | Test recurrence and time-zone conversion | PASS |
| 3 | S3-TESTING_03 | TC-3.3.4.3 | Test overlapping events and confirmation override | PASS |
| 3 | S3-TESTING_04 | TC-3.3.4.4 | Test reminder creation, due claiming and acknowledgement | PASS |
| 3 | S3-TESTING_05 | TC-3.3.4.5 | Test offline retry and duplicate-delivery prevention | PENDING |
| 3 | S3-TESTING_06 | TC-3.3.4.6 | Test task CRUD, completion and subtasks | PENDING |
| 3 | S3-TESTING_07 | TC-3.3.4.7 | Test task priority, progress and deadline alerts | PENDING |
| 3 | S3-TESTING_08 | TC-3.3.4.8 | Test incomplete-task follow-up and periodic reports | PENDING |
| 3 | S3-TESTING_09 | TC-3.3.4.9 | Test voice calendar/task intent and confirmation | BLOCKED |
| 3 | S3-TESTING_10 | TC-3.3.4.10 | Test Admin dashboard and User usage statistics | PASS |
| 3 | S3-TESTING_11 | TC-3.3.4.11 | Test Portal access control, privacy and regression | PENDING |
| 4 | S4-TESTING_01 | TC-3.4.4.1 | Test memory consent, owner isolation, update and deletion | BLOCKED |
| 4 | S4-TESTING_02 | TC-3.4.4.2 | Test memory revision conflicts and stale-update rejection | BLOCKED |
| 4 | S4-TESTING_03 | TC-3.4.4.3 | Test personalization settings applied to AI sessions | BLOCKED |
| 4 | S4-TESTING_04 | TC-3.4.4.4 | Test Internet Search results, citations and provider failures | BLOCKED |
| 4 | S4-TESTING_05 | TC-3.4.4.5 | Test Knowledge Base access control and RAG source filtering | BLOCKED |
| 4 | S4-TESTING_06 | TC-3.4.4.6 | Test personal planning proposal and confirmation behavior | BLOCKED |
| 4 | S4-TESTING_07 | TC-3.4.4.7 | Test voice business operations and missing-data prompts | BLOCKED |
| 4 | S4-TESTING_08 | TC-3.4.4.8 | Test multi-step confirmation, retry, idempotency and failure handling | BLOCKED |
| 4 | S4-TESTING_09 | TC-3.4.4.9 | Test task priority, progress, deadlines and periodic reports | PENDING |
| 4 | S4-TESTING_10 | TC-3.4.4.10 | Test OTA eligibility, integrity checks, failure recovery and status | BLOCKED |
| 4 | S4-TESTING_11 | TC-3.4.4.11 | Test privacy, sensitive-data redaction and final regression | PASS |

## Release readiness
Not demonstrated by the supplied documents. PASS entries are retained as recorded, not independently verified. BLOCKED and PENDING need evidence, environment and tester confirmation. Re-test and acceptance checklist results must be completed from actual testing. P2 tests remain conditional on scope approval. Automated code-test totals are not mixed into these counts.