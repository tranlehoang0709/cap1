# LOCAL INTEGRATION STATE (local only: do not commit, push or sync)

## Baseline
- MAIN `C:\cap1\tichhopv9`: branch `local/b580-integration` from `tichhopv9` @ `32e0f084`.
- REFERENCE (read-only) `C:\cap1\ai-ngrok`: `ai-sever---ngrok` @ `7141743d`, has uncommitted user work.
- Common ancestor: `e1c4f711`.

## Decisions
- V9 is the source of truth; Backend V9 unchanged; no new migration needed.
- No Hardware Profile Manager: ENV templates + settings validation. RTX defaults unchanged.
- Internet path: ESP32 -> ngrok -> `app/robot_gateway.py` -> loopback AI_SERVER `/ws/robot`. Do not port the dev-mock gateway.
- Firmware (Phase 7): N16R8 uses Device-Uid/Device-Credential over WSS to `/ws/robot`; keep ngrok domain.
- Listen: MANUAL baseline first; AUTO (server Silero VAD) later, opt-in; benchmark before choosing default.
- Intel STT: faster-whisper CPU int8 (B580 PC CPU). Intel GPU STT only in Phase 8.

## Phase
Phases 1-4, 5A, 5B (items 1-4) DONE, offline. 5B item 5 (outdated tests) and Phase 6 NOT approved.

## Phase 2 files (AI_SERVER/)
- M `app/core/local_stt_config.py` (cpu+int8, device/compute validator, VAD env string fix)
- M `app/clients/local/stt.py` (docstring only)
- new `.env.local.intel_b580.example`, `scripts/start_local_stack.ps1`, `scripts/status_local_stack.ps1`, `tests/test_local_stt_profile.py`
- Fixed pre-existing bug: `LOCAL_STT_VAD_MIN_SILENCE_MS=2000` in ENV failed `Literal[2000]` at HEAD.

## Phase 2 tests
- `test_local_stt_profile.py` + `test_local_stt.py`: 32 PASS.
- Baseline 37 files rerun: 374 PASS, same 5 FAIL. No new regression.
- NOT RUN: real llama-server/Vulkan, real CPU int8 transcription, NVIDIA runtime, real launch path of the start script.

## Test result (Phase 1, mock only, no source changes)
- Python 3.14.7 (required: 3.12 fails to import `planning_engine.py`).
- Reused venv `C:\cap1\ai-ngrok\.tmp\aiserver-venv314` (not modified). 37 files: 374 PASS, 5 FAIL.
- Pre-existing FAIL:
  - test_live_local_identity::test_local_voice_prompt_requests_a_concise_plain_text_answer
  - test_native_memory_arguments_31l10d4::test_memory_target_alias_does_not_invent_an_object
  - test_native_planning_31l10d::test_create_alias_keeps_explicit_goal_distinct_from_a_grounded_plan_name
  - test_native_planning_31l10d::test_required_pending_planning_patch_reuses_native_grounding_and_cannot_patch_other_domains
  - test_native_planning_31l10d2::test_sparse_contract_still_rejects_invented_or_unquoted_facts[args1]
- Run needs `AI_SERVER_BACKEND_MODE=development-mock` in the shell (app is built at import time).
- Tests append to tracked `AI_SERVER/logs/ai_server.log`; run `git restore -- AI_SERVER/logs/ai_server.log` afterwards.

## Phase 3
- M `core/runtime_config.py` (`LOCAL_LLM_REMOTE_HOST_ALLOWLIST`, HTTPS `*.ngrok-free.dev` exact hosts, all DNS answers public)
- M `core/llm_config.py` (Windows GGUF path model ID), `clients/local/llama.py` (`_request` for /models, /tokenize, /chat/completions; no redirects)
- new `tests/test_local_remote_security.py`. Phase 2+3 targeted: 123 PASS. Baseline 37 files: 374 PASS, same 5 FAIL.
- 18 more llama-related files: 408 PASS, 11 FAIL; identical with HEAD modules (pre-existing).
- Alias: start llama with `--alias <Backend local model code>`; code must contain `gemma-4`. No GGUF rename.
- Tests: scratch `sitecustomize.py` redirects `AI_SERVER/logs` handlers; tracked log not modified in Phase 3.

## Phase 4
- M `app/robot_gateway.py`: `AI_SERVER_GATEWAY_PUBLIC_HOST` (default: Tailscale host), upstream loopback only
  (127.0.0.1/[::1], port 8002|48002), no WS redirects, forwarded/Origin headers deny-only, `/gateway/health`.
- Scripts: `-StartGateway`, `-StartNgrok`; status adds gateway/ngrok, `-Deep`, `-CheckPublic` (no /health or /ready by default).
- new `tests/test_internet_gateway.py`. New tests (3 files): 203 PASS.
- Baseline 37 files and 18 llama files: same failures. 19 gateway/auth files: 184 PASS, 25 FAIL (same as HEAD), 1 SKIP.

## Phase 5A result (2026-12-10, mock only, no source/test edit)
Full suite: 2026 PASS, 110 FAIL, 1 SKIP (test_openai_voice: no native libopus). Same 110 IDs with HEAD modules:
none caused by Phases 2-4. Earlier "41" came from running only part of the test files.

Causes of the 110:
- 19 test_websocket: env leak from test_scoped_create_launcher_31l10a31 (AI_RUNTIME etc.). Alone: 21 PASS.
- 6 test_argument_recovery: SOURCE BUG, `normalize_confirmation` not imported (calendar_voice.py:3110).
- Outdated fixtures/contract (most of calendar 23, memory FSM 33, delete_semantics 9, diagnose 4):
  audio_context=None; conflict_version must be sha256 hex (matches BE); pending keyed by device_id;
  statement without create verb no longer creates (since 20ae8af4); new reply wording; understanding fake
  lacks `.adapter` (9 FSM tests: behaviour behind this NOT verified).
- 5 v7 launcher, 2 pa_tools, 1 firmware snapshot, 1 voice prompt, 1 business_trace fixture: outdated.
- 4 native args: pending patch / sessions_per_week invented values are dropped (safe, test expects raise);
  memory delete target narrowed to "sở thích" (risk); plan name replaced by goal (bug).
- 1 shared_semantic: compound read asks clarification. 1 recurring: repeated "Xác nhận xóa" re-enters delete
  analysis (no second delete).

Verified defects:
- H: classify_confirmation('Thôi hủy' / 'Không cần lưu') = OTHER; Memory proposal and voice Calendar draft stay
  pending, a later "Đồng ý" executes.
- H: NameError normalize_confirmation (above).
- M: latent NameError on error paths: HTTPError (live_local.py:719), trace_event (voice_memory.py:624).
- M: native memory-delete target broadening; plan title overwritten.
- L: negated delete gives no explicit reply; foreign-device reply mentions "lịch" for memory;
  dead code in calendar_voice.py near 4482; "Đổi sang 9 giờ" inherits AM without asking.

Phase 5B proposal (order): 1 rejection phrases (confirmation.py) 2 three missing imports 3 memory target + plan title
4 test isolation (scoped launcher) 5 update outdated tests only with user approval. Add regression tests first.

## Phase 5B result (items 1-4; uncommitted)
Source: `personal_assistant/confirmation.py` ("Thôi hủy"=CANCEL, "Không cần lưu"=REJECT);
`services/calendar_voice.py` (import; bare stop phrase is never a delete request);
`services/live_local.py`, `services/voice_memory.py` (imports);
`personal_assistant/tool_registry.py` (mutation targets keep all content words; explicit plan name preserved;
invented weekly frequency / pending-patch values reject; category label cannot broaden a memory delete).
Tests: new `tests/test_phase5b_{rejection,imports,native_args,env_isolation}.py`; fixture
`restore_process_environment` in conftest, applied to 4 launcher test files.
Full suite: 2134 PASS, 82 FAIL, 1 SKIP (was 2026/110/1). 29 baseline IDs fixed, 81 remain, 1 new:
`test_shared_confirmation_classifier[Không cần lưu-OTHER]` contradicts the approved requirement (left unchanged,
needs user decision). No env leak across the full suite. Phase 1-4 files unchanged.
Not verified: real Gemma (stricter grounding may cause more clarifications), Backend, DB, device.
Noted, not fixed: `existing_memory_change` caller near live_local.py:1847 catches BackendError only.
Rollback: `git restore --` the 5 source files and 5 test files above (none had earlier changes); delete the 4 new tests.

## Phase 5B follow-up (approved)
One expectation changed: `test_shared_confirmation_classifier` "Không cần lưu" OTHER -> REJECT. No source change.
Full suite: 2135 PASS, 81 FAIL, 1 SKIP; versus 5A: 29 fixed, 81 remaining, 0 new.
`test_voice_memory_create_uses_existing_consent_fsm` (8 cases) still FAILS as in baseline. In a scratch copy it passes
once the fixture is current: audio_context object, device-keyed pending, session `valid=True`, new reply wording.

## Risk register (open, not fixed)
- `live_local.py` ~1847: `existing_memory_change` caller catches BackendError only; a simulated httpx.ConnectError
  escapes `handle_local_voice_transcript`. Whether the real Backend client can surface it is unverified.
- Gateway: no rate limit on failed auth. ngrok Host/X-Forwarded and firmware Origin unverified.
- `/ws/robot` uses tool_choice=required while AGENTS.md states auto default. `status -Deep` may initialise STT/TTS.
- llama-server/STT not run on B580. Stricter native grounding not measured with real Gemma.

## Blockers / open
- Venv depends on ai-ngrok `.tmp`; if removed, create `AI_SERVER/.venv` with Python 3.14.
- PC B580 not verified (Python 3.14, paths, ports, DB schema, ngrok).
- `-ModelAlias` must match the Backend Local model code (B580 DB); alias should contain `gemma-4`.
- Context 8192 (ai-ngrok value) not verified against V9 native tool schemas (V9 RTX dev used 16384).
- Remote ngrok llama path never run against a real endpoint.

## Next action
Wait for user decision on item 5.
Unverified until Phase 6/7: ngrok Host/X-Forwarded behaviour, firmware Origin header, real tunnel.

## Rollback notes (from repo root)
- `git restore -- AI_SERVER/app/core/local_stt_config.py AI_SERVER/app/clients/local/stt.py`
- Delete the 4 new Phase 2 files listed above. No database or service change to undo.
- No `reset --hard` / `clean`.
- Phase 3: `git restore -- AI_SERVER/app/core/runtime_config.py AI_SERVER/app/core/llm_config.py AI_SERVER/app/clients/local/llama.py`; delete `tests/test_local_remote_security.py`.
- Phase 4: `git restore -- AI_SERVER/app/robot_gateway.py`; delete `tests/test_internet_gateway.py`. Scripts, template and `test_local_stt_profile.py` are uncommitted new files holding Phase 2+4 together: no per-phase git restore for them.

## Appendix: 110 failing test IDs (Phase 5A)
```
tests/test_argument_recovery_31l10a13.py::test_followup_finishes_existing_draft_without_repeating_title_or_date[Bu\u1ed5i s\xe1ng.]
tests/test_argument_recovery_31l10a13.py::test_followup_finishes_existing_draft_without_repeating_title_or_date[T\u1eeb 7 gi\u1edd \u0111\u1ebfn 8 gi\u1edd s\xe1ng]
tests/test_argument_recovery_31l10a13.py::test_followup_finishes_existing_draft_without_repeating_title_or_date[bu\u1ed5i s\xe1ng]
tests/test_argument_recovery_31l10a13.py::test_recovery_does_not_replace_pending_or_cross_session
tests/test_argument_recovery_31l10a13.py::test_unclear_recurrence_preserves_verified_date_and_asks_recurrence
tests/test_argument_recovery_31l10a13.py::test_validation_failure_retains_unconfirmed_user_evidence
tests/test_business_trace_31l9b2d.py::test_provider_instrumentation_preserves_keyword_options_and_closes
tests/test_calendar_entity_boundary.py::test_confirmed_create_sends_title_in_prepare_and_mutation
tests/test_calendar_entity_boundary.py::test_create_five_cases_through_voice_handler[Ng\xe0y mai t\u1eeb 7 gi\u1edd \u0111\u1ebfn 8 gi\u1edd s\xe1ng t\xf4i mu\u1ed1n \u0103n s\xe1ng-\u0103n s\xe1ng-False]
tests/test_calendar_entity_boundary.py::test_create_five_cases_through_voice_handler[T\u1ea1o l\u1ecbch \u0103n s\xe1ng t\u1eeb 7 gi\u1edd \u0111\u1ebfn 8 gi\u1edd s\xe1ng ng\xe0y mai-\u0103n s\xe1ng-False]
tests/test_calendar_entity_boundary.py::test_create_five_cases_through_voice_handler[T\u1ea1o l\u1ecbch \u0103n s\xe1ng v\xe0o 7 gi\u1edd s\xe1ng \u0111\u1ebfn 8 gi\u1edd s\xe1ng ng\xe0y mai-\u0103n s\xe1ng-False]
tests/test_calendar_entity_boundary.py::test_create_five_cases_through_voice_handler[T\u1ea1o l\u1ecbch h\u1ecdc l\u1ecbch s\u1eed t\u1eeb 7 gi\u1edd \u0111\u1ebfn 8 gi\u1edd s\xe1ng ng\xe0y mai-h\u1ecdc l\u1ecbch s\u1eed-False]
tests/test_calendar_entity_boundary.py::test_create_five_cases_through_voice_handler[T\u1ea1o l\u1ecbch v\xe0o 7 gi\u1edd s\xe1ng ng\xe0y mai-\u0103n s\xe1ng-True]
tests/test_calendar_entity_boundary.py::test_create_separates_named_title_from_trailing_schedule[T\u1ea1o l\u1ecbch c\xf3 t\xean H\u1ecdc ti\u1ebfng Anh v\xe0o ng\xe0y mai t\u1eeb 8 gi\u1edd s\xe1ng \u0111\u1ebfn 9 gi\u1edd s\xe1ng-H\u1ecdc ti\u1ebfng Anh]
tests/test_calendar_entity_boundary.py::test_create_separates_named_title_from_trailing_schedule[T\u1ea1o l\u1ecbch c\xf3 t\xean L\u1ecbch c\xf4ng t\xe1c ng\xe0y mai t\u1eeb 8 gi\u1edd s\xe1ng \u0111\u1ebfn 9 gi\u1edd s\xe1ng-L\u1ecbch c\xf4ng t\xe1c]
tests/test_calendar_entity_boundary.py::test_create_separates_named_title_from_trailing_schedule[T\u1ea1o l\u1ecbch c\xf3 t\xean Ng\xe0y Mai t\u1eeb 8 gi\u1edd s\xe1ng \u0111\u1ebfn 9 gi\u1edd s\xe1ng v\xe0o ng\xe0y kia-Ng\xe0y Mai]
tests/test_calendar_entity_boundary.py::test_create_separates_named_title_from_trailing_schedule[T\u1ea1o l\u1ecbch c\xf3 t\xean \u201cH\u1ecdc v\xe0o ng\xe0y mai\u201d v\xe0o ng\xe0y kia t\u1eeb 8 gi\u1edd s\xe1ng \u0111\u1ebfn 9 gi\u1edd s\xe1ng-H\u1ecdc v\xe0o ng\xe0y mai]
tests/test_calendar_entity_boundary.py::test_delete_fuzzy_singleton_requires_choice_then_confirmation
tests/test_calendar_entity_boundary.py::test_delete_scopes_authorized_rows_before_exact_or_fuzzy_matching
tests/test_calendar_entity_boundary.py::test_explicit_name_survives_missing_date_and_both_clock_turns
tests/test_calendar_entity_boundary.py::test_move_keeps_title_from_the_selected_row
tests/test_calendar_entity_boundary.py::test_negated_delete_never_reaches_semantic_inference_or_backend
tests/test_calendar_entity_boundary.py::test_post_stt_explicit_titles_do_not_enter_memory_or_delete[T\xf4i kh\xf4ng mu\u1ed1n x\xf3a l\u1ecbch ng\xe0y mai]
tests/test_calendar_entity_boundary.py::test_post_stt_explicit_titles_do_not_enter_memory_or_delete[T\xf4i y\xeau ti\u1ebfng Anh]
tests/test_calendar_voice.py::test_conflict_and_expired_draft_are_safe
tests/test_calendar_voice.py::test_create_confirm_cancel_and_session_isolation
tests/test_calendar_voice.py::test_create_tomorrow_uses_current_vietnam_date_and_reads_date_back
tests/test_calendar_voice.py::test_invalid_range_and_disconnect_cleanup
tests/test_calendar_voice.py::test_missing_information_and_modify_draft
tests/test_calendar_voice.py::test_robot_read_only_delegation_previews_but_never_sends_write
tests/test_delete_semantics_v2.py::test_v2_valid_workflow_queries_and_prepares_only
tests/test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields0]
tests/test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields1]
tests/test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields2]
tests/test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields3]
tests/test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields4]
tests/test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields5]
tests/test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields6]
tests/test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields7]
tests/test_diagnose_pa01_delete.py::test_clarification_uses_exact_voice_boundary_text
tests/test_diagnose_pa01_delete.py::test_workflow_stops_before_confirmation[multiple-expected_calls2-SELECTING_EVENT]
tests/test_diagnose_pa01_delete.py::test_workflow_stops_before_confirmation[none-expected_calls0-None]
tests/test_diagnose_pa01_delete.py::test_workflow_stops_before_confirmation[single-expected_calls1-WAITING_CONFIRMATION]
tests/test_live_local_identity.py::test_local_voice_prompt_requests_a_concise_plain_text_answer
tests/test_native_memory_arguments_31l10d4.py::test_memory_target_alias_does_not_invent_an_object
tests/test_native_planning_31l10d.py::test_create_alias_keeps_explicit_goal_distinct_from_a_grounded_plan_name
tests/test_native_planning_31l10d.py::test_required_pending_planning_patch_reuses_native_grounding_and_cannot_patch_other_domains
tests/test_native_planning_31l10d2.py::test_sparse_contract_still_rejects_invented_or_unquoted_facts[args1]
tests/test_pa_tools.py::test_registry_all_features_and_schemas_are_explicit_and_unavailable
tests/test_pa_tools.py::test_unimplemented_tools_never_dispatch_or_report_success
tests/test_protocol.py::test_firmware_snapshot_hashes_match_workspace_sources
tests/test_recurring_delete.py::test_direct_delete_moved_occurrence_uses_original_and_does_not_announce_success_before_confirmation
tests/test_shared_semantic_31l8a.py::test_scoped_calendar_read_uses_semantic_temporal_span
tests/test_v7_deployment_launcher.py::test_backend_entrypoint_is_absolute_for_process_provenance
tests/test_v7_deployment_launcher.py::test_development_frontend_targets_only_isolated_backend
tests/test_v7_deployment_launcher.py::test_existing_launcher_only_reads_funnel_configuration
tests/test_v7_deployment_launcher.py::test_next_worker_requires_the_expected_v7_parent_entrypoint
tests/test_v7_deployment_launcher.py::test_run_bat_defaults_to_the_isolated_development_stack
tests/test_voice_memory_create_fsm.py::test_bare_confirmation_is_disambiguated_when_memory_and_calendar_are_pending
tests/test_voice_memory_create_fsm.py::test_calendar_draft_ignores_memory_scoped_confirmation
tests/test_voice_memory_create_fsm.py::test_calendar_questioned_cancel_keeps_pending_and_local_entrypoint_safe
tests/test_voice_memory_create_fsm.py::test_calendar_semantic_confirmation_fallback_dispatches_once_and_verifies
tests/test_voice_memory_create_fsm.py::test_default_voice_memory_create_remains_blocked_without_verified_backend
tests/test_voice_memory_create_fsm.py::test_explicit_calendar_confirmation_never_confirms_pending_memory
tests/test_voice_memory_create_fsm.py::test_memory_scoped_confirmation_without_memory_pending_is_direct_and_safe[False]
tests/test_voice_memory_create_fsm.py::test_memory_scoped_confirmation_without_memory_pending_is_direct_and_safe[True]
tests/test_voice_memory_create_fsm.py::test_memory_semantic_confirmation_fallback_dispatches_once
tests/test_voice_memory_create_fsm.py::test_question_marked_memory_confirmation_false_positive_model_fails_closed
tests/test_voice_memory_create_fsm.py::test_saved_calendar_shared_confirmation_dispatch[delete-CANCEL-False]
tests/test_voice_memory_create_fsm.py::test_saved_calendar_shared_confirmation_dispatch[delete-CONFIRM-False]
tests/test_voice_memory_create_fsm.py::test_saved_calendar_shared_confirmation_dispatch[delete-DETERMINISTIC-False]
tests/test_voice_memory_create_fsm.py::test_saved_calendar_shared_confirmation_dispatch[delete-REJECT-False]
tests/test_voice_memory_create_fsm.py::test_saved_calendar_shared_confirmation_dispatch[update-CANCEL-False]
tests/test_voice_memory_create_fsm.py::test_saved_calendar_shared_confirmation_dispatch[update-CONFIRM-False]
tests/test_voice_memory_create_fsm.py::test_saved_calendar_shared_confirmation_dispatch[update-CONFIRM-True]
tests/test_voice_memory_create_fsm.py::test_saved_calendar_shared_confirmation_dispatch[update-DETERMINISTIC-False]
tests/test_voice_memory_create_fsm.py::test_saved_calendar_shared_confirmation_dispatch[update-REJECT-False]
tests/test_voice_memory_create_fsm.py::test_unrecognized_memory_confirmation_is_consumed_without_fallback_or_mutation
tests/test_voice_memory_create_fsm.py::test_unrelated_calendar_turn_preserves_pending_voice_memory
tests/test_voice_memory_create_fsm.py::test_voice_memory_create_production_adapter_dispatches_once[mismatched_readback]
tests/test_voice_memory_create_fsm.py::test_voice_memory_create_production_adapter_dispatches_once[saved]
tests/test_voice_memory_create_fsm.py::test_voice_memory_create_production_adapter_dispatches_once[timeout]
tests/test_voice_memory_create_fsm.py::test_voice_memory_create_uses_existing_consent_fsm[D\u1ea1, t\xf4i \u0111\u1ed3ng \xfd \u1ea1-True]
tests/test_voice_memory_create_fsm.py::test_voice_memory_create_uses_existing_consent_fsm[H\u1ee7y \u0111i-False]
tests/test_voice_memory_create_fsm.py::test_voice_memory_create_uses_existing_consent_fsm[Kh\xf4ng \u0111\u1ed3ng \xfd-False]
tests/test_voice_memory_create_fsm.py::test_voice_memory_create_uses_existing_consent_fsm[Kh\xf4ng c\u1ea7n l\u01b0u-False]
tests/test_voice_memory_create_fsm.py::test_voice_memory_create_uses_existing_consent_fsm[V\xe2ng, \u0111\u1ed3ng \xfd nh\xe9-True]
tests/test_voice_memory_create_fsm.py::test_voice_memory_create_uses_existing_consent_fsm[\u0110\u1ed3ng \xfd-True]
tests/test_voice_memory_create_fsm.py::test_voice_memory_create_uses_existing_consent_fsm[\u0110\u1ed3ng \xfd.-True]
tests/test_voice_memory_create_fsm.py::test_voice_memory_create_uses_existing_consent_fsm[\u0110\u1eebng l\u01b0u-False]
tests/test_voice_memory_create_fsm.py::test_voice_memory_read_is_direct_and_preserves_pending_proposal
tests/test_websocket.py::test_cli_real_exchange_and_server_rejection
tests/test_websocket.py::test_endpoint_echo_and_client_close
tests/test_websocket.py::test_endpoint_rejects_message[message0-1003]
tests/test_websocket.py::test_endpoint_rejects_message[message1-1008]
tests/test_websocket.py::test_endpoint_rejects_message[message2-1009]
tests/test_websocket.py::test_endpoint_rejects_message[message3-1009]
tests/test_websocket.py::test_failed_send_after_disconnect_does_not_send_again
tests/test_websocket.py::test_internal_error_closed_without_logging_input[receive]
tests/test_websocket.py::test_internal_error_closed_without_logging_input[send]
tests/test_websocket.py::test_nonlocal_peer_denied_before_accept
tests/test_websocket.py::test_real_abrupt_disconnect_and_two_independent_clients
tests/test_websocket.py::test_real_invalid_messages_and_healthy_peer[ascii-4097-bytes]
tests/test_websocket.py::test_real_invalid_messages_and_healthy_peer[binary]
tests/test_websocket.py::test_real_invalid_messages_and_healthy_peer[empty-text]
tests/test_websocket.py::test_real_invalid_messages_and_healthy_peer[fragmented-4097-bytes]
tests/test_websocket.py::test_real_invalid_messages_and_healthy_peer[unicode-4100-bytes]
tests/test_websocket.py::test_real_invalid_utf8_is_1007
tests/test_websocket.py::test_real_transport_handshake_echo_close_and_health
tests/test_websocket.py::test_unexpected_disconnect_does_not_send_again
```

## Phase 5C result

- Consent FSM: 8/8 PASS. FSM file: 34 PASS/33 FAIL -> 53 PASS/14 FAIL. Saved confirmation dispatch: 9/9 PASS.
- New `tests/test_phase5c_semantic_confirmation.py`: 10 PASS.
- Full suite: 2164 PASS, 62 FAIL, 1 SKIP; 0 new failures; 0 env leaks; 122 app source files unchanged.
- ConnectError (live_local ~1847): real BackendClient converts httpx.RequestError to BackendError(NETWORK), which is caught. No source change needed. The earlier risk entry is closed for the real client.

| Category | 81 at start | still FAIL |
|---|---|---|
| Source defect | 3 | 3 |
| Fixture defect | 59 | 40 |
| Outdated test | 8 | 8 |
| Contract change | 10 | 10 |
| Dependency issue | 1 | 1 |
| Environment issue | 0 | 0 |
| Unknown | 0 | 0 |

### Inventory of the 81

| Test ID | Category | Evidence | Now |
|---|---|---|---|
| `test_business_trace_31l9b2d.py::test_provider_instrumentation_preserves_keyword_options_and_closes` | Fixture defect | tmp_path thiếu active-capture.json | FAIL |
| `test_calendar_entity_boundary.py::test_confirmed_create_sends_title_in_prepare_and_mutation` | Fixture defect | context/conflict_version; một số còn câu cũ 'đúng không?', 'Đã lưu lịch.' | FAIL |
| `test_calendar_entity_boundary.py::test_create_five_cases_through_voice_handler[Ng\xe0y mai t\u1eeb 7 gi\u1edd \u0111\u1ebfn 8 gi\u1edd s\xe1ng t\xf4i mu\u1ed1n \u0103n s\xe1ng-\u0103n s\xe1ng-False]` | Fixture defect | context/conflict_version; một số còn câu cũ 'đúng không?', 'Đã lưu lịch.' | FAIL |
| `test_calendar_entity_boundary.py::test_create_five_cases_through_voice_handler[T\u1ea1o l\u1ecbch \u0103n s\xe1ng t\u1eeb 7 gi\u1edd \u0111\u1ebfn 8 gi\u1edd s\xe1ng ng\xe0y mai-\u0103n s\xe1ng-False]` | Fixture defect | context/conflict_version; một số còn câu cũ 'đúng không?', 'Đã lưu lịch.' | FAIL |
| `test_calendar_entity_boundary.py::test_create_five_cases_through_voice_handler[T\u1ea1o l\u1ecbch \u0103n s\xe1ng v\xe0o 7 gi\u1edd s\xe1ng \u0111\u1ebfn 8 gi\u1edd s\xe1ng ng\xe0y mai-\u0103n s\xe1ng-False]` | Fixture defect | context/conflict_version; một số còn câu cũ 'đúng không?', 'Đã lưu lịch.' | FAIL |
| `test_calendar_entity_boundary.py::test_create_five_cases_through_voice_handler[T\u1ea1o l\u1ecbch h\u1ecdc l\u1ecbch s\u1eed t\u1eeb 7 gi\u1edd \u0111\u1ebfn 8 gi\u1edd s\xe1ng ng\xe0y mai-h\u1ecdc l\u1ecbch s\u1eed-False]` | Fixture defect | context/conflict_version; một số còn câu cũ 'đúng không?', 'Đã lưu lịch.' | FAIL |
| `test_calendar_entity_boundary.py::test_create_five_cases_through_voice_handler[T\u1ea1o l\u1ecbch v\xe0o 7 gi\u1edd s\xe1ng ng\xe0y mai-\u0103n s\xe1ng-True]` | Fixture defect | context/conflict_version; một số còn câu cũ 'đúng không?', 'Đã lưu lịch.' | FAIL |
| `test_calendar_entity_boundary.py::test_create_separates_named_title_from_trailing_schedule[T\u1ea1o l\u1ecbch c\xf3 t\xean H\u1ecdc ti\u1ebfng Anh v\xe0o ng\xe0y mai t\u1eeb 8 gi\u1edd s\xe1ng \u0111\u1ebfn 9 gi\u1edd s\xe1ng-H\u1ecdc ti\u1ebfng Anh]` | Fixture defect | context/conflict_version; một số còn câu cũ 'đúng không?', 'Đã lưu lịch.' | FAIL |
| `test_calendar_entity_boundary.py::test_create_separates_named_title_from_trailing_schedule[T\u1ea1o l\u1ecbch c\xf3 t\xean L\u1ecbch c\xf4ng t\xe1c ng\xe0y mai t\u1eeb 8 gi\u1edd s\xe1ng \u0111\u1ebfn 9 gi\u1edd s\xe1ng-L\u1ecbch c\xf4ng t\xe1c]` | Fixture defect | context/conflict_version; một số còn câu cũ 'đúng không?', 'Đã lưu lịch.' | FAIL |
| `test_calendar_entity_boundary.py::test_create_separates_named_title_from_trailing_schedule[T\u1ea1o l\u1ecbch c\xf3 t\xean Ng\xe0y Mai t\u1eeb 8 gi\u1edd s\xe1ng \u0111\u1ebfn 9 gi\u1edd s\xe1ng v\xe0o ng\xe0y kia-Ng\xe0y Mai]` | Fixture defect | context/conflict_version; một số còn câu cũ 'đúng không?', 'Đã lưu lịch.' | FAIL |
| `test_calendar_entity_boundary.py::test_create_separates_named_title_from_trailing_schedule[T\u1ea1o l\u1ecbch c\xf3 t\xean \u201cH\u1ecdc v\xe0o ng\xe0y mai\u201d v\xe0o ng\xe0y kia t\u1eeb 8 gi\u1edd s\xe1ng \u0111\u1ebfn 9 gi\u1edd s\xe1ng-H\u1ecdc v\xe0o ng\xe0y mai]` | Fixture defect | context/conflict_version; một số còn câu cũ 'đúng không?', 'Đã lưu lịch.' | FAIL |
| `test_calendar_entity_boundary.py::test_delete_fuzzy_singleton_requires_choice_then_confirmation` | Contract change | _rank_saved_candidates yêu cầu chứa cụm tên | FAIL |
| `test_calendar_entity_boundary.py::test_delete_scopes_authorized_rows_before_exact_or_fuzzy_matching` | Contract change | _rank_saved_candidates yêu cầu chứa cụm tên | FAIL |
| `test_calendar_entity_boundary.py::test_explicit_name_survives_missing_date_and_both_clock_turns` | Fixture defect | context/conflict_version; một số còn câu cũ 'đúng không?', 'Đã lưu lịch.' | FAIL |
| `test_calendar_entity_boundary.py::test_move_keeps_title_from_the_selected_row` | Fixture defect | context/conflict_version; một số còn câu cũ 'đúng không?', 'Đã lưu lịch.' | FAIL |
| `test_calendar_entity_boundary.py::test_negated_delete_never_reaches_semantic_inference_or_backend` | Source defect | phủ định xóa trả None, không có câu phản hồi (mức thấp) | FAIL |
| `test_calendar_entity_boundary.py::test_post_stt_explicit_titles_do_not_enter_memory_or_delete[T\xf4i kh\xf4ng mu\u1ed1n x\xf3a l\u1ecbch ng\xe0y mai]` | Fixture defect | context/conflict_version; một số còn câu cũ 'đúng không?', 'Đã lưu lịch.' | FAIL |
| `test_calendar_entity_boundary.py::test_post_stt_explicit_titles_do_not_enter_memory_or_delete[T\xf4i y\xeau ti\u1ebfng Anh]` | Fixture defect | context/conflict_version; một số còn câu cũ 'đúng không?', 'Đã lưu lịch.' | FAIL |
| `test_calendar_voice.py::test_conflict_and_expired_draft_are_safe` | Contract change | câu kể không có động từ tạo (20ae8af4) | FAIL |
| `test_calendar_voice.py::test_create_confirm_cancel_and_session_isolation` | Contract change | câu kể không có động từ tạo (20ae8af4) | FAIL |
| `test_calendar_voice.py::test_create_tomorrow_uses_current_vietnam_date_and_reads_date_back` | Fixture defect | conflict_version không phải hex 64 | FAIL |
| `test_calendar_voice.py::test_invalid_range_and_disconnect_cleanup` | Contract change | câu kể không có động từ tạo (20ae8af4) | FAIL |
| `test_calendar_voice.py::test_missing_information_and_modify_draft` | Contract change | câu kể không có động từ tạo (20ae8af4) | FAIL |
| `test_calendar_voice.py::test_robot_read_only_delegation_previews_but_never_sends_write` | Contract change | câu kể không có động từ tạo (20ae8af4) | FAIL |
| `test_delete_semantics_v2.py::test_v2_valid_workflow_queries_and_prepares_only` | Fixture defect | audio_context=None | FAIL |
| `test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields0]` | Fixture defect | audio_context=None | FAIL |
| `test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields1]` | Fixture defect | audio_context=None | FAIL |
| `test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields2]` | Fixture defect | audio_context=None | FAIL |
| `test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields3]` | Fixture defect | audio_context=None | FAIL |
| `test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields4]` | Fixture defect | audio_context=None | FAIL |
| `test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields5]` | Fixture defect | audio_context=None | FAIL |
| `test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields6]` | Fixture defect | audio_context=None | FAIL |
| `test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields7]` | Fixture defect | audio_context=None | FAIL |
| `test_diagnose_pa01_delete.py::test_clarification_uses_exact_voice_boundary_text` | Fixture defect | audio_context=None | FAIL |
| `test_diagnose_pa01_delete.py::test_workflow_stops_before_confirmation[multiple-expected_calls2-SELECTING_EVENT]` | Fixture defect | audio_context=None | FAIL |
| `test_diagnose_pa01_delete.py::test_workflow_stops_before_confirmation[none-expected_calls0-None]` | Fixture defect | audio_context=None | FAIL |
| `test_diagnose_pa01_delete.py::test_workflow_stops_before_confirmation[single-expected_calls1-WAITING_CONFIRMATION]` | Fixture defect | audio_context=None | FAIL |
| `test_live_local_identity.py::test_local_voice_prompt_requests_a_concise_plain_text_answer` | Outdated test | prompt đã đổi | FAIL |
| `test_pa_tools.py::test_registry_all_features_and_schemas_are_explicit_and_unavailable` | Outdated test | tính năng nay đã AVAILABLE | FAIL |
| `test_pa_tools.py::test_unimplemented_tools_never_dispatch_or_report_success` | Outdated test | tính năng nay đã AVAILABLE | FAIL |
| `test_protocol.py::test_firmware_snapshot_hashes_match_workspace_sources` | Dependency issue | hash firmware lệch; thiếu managed_components/78__esp-ml307 | FAIL |
| `test_recurring_delete.py::test_direct_delete_moved_occurrence_uses_original_and_does_not_announce_success_before_confirmation` | Source defect | lặp 'Xác nhận xóa' vào lại phân tích xóa; không xóa lần hai (mức thấp) | FAIL |
| `test_shared_semantic_31l8a.py::test_scoped_calendar_read_uses_semantic_temporal_span` | Source defect | câu ghép 'lịch và công việc dang dở' bị hỏi lại (mức thấp) | FAIL |
| `test_v7_deployment_launcher.py::test_backend_entrypoint_is_absolute_for_process_provenance` | Outdated test | tính năng nay đã AVAILABLE | FAIL |
| `test_v7_deployment_launcher.py::test_development_frontend_targets_only_isolated_backend` | Outdated test | tính năng nay đã AVAILABLE | FAIL |
| `test_v7_deployment_launcher.py::test_existing_launcher_only_reads_funnel_configuration` | Outdated test | tính năng nay đã AVAILABLE | FAIL |
| `test_v7_deployment_launcher.py::test_next_worker_requires_the_expected_v7_parent_entrypoint` | Outdated test | tính năng nay đã AVAILABLE | FAIL |
| `test_v7_deployment_launcher.py::test_run_bat_defaults_to_the_isolated_development_stack` | Outdated test | tính năng nay đã AVAILABLE | FAIL |
| `test_voice_memory_create_fsm.py::test_bare_confirmation_is_disambiguated_when_memory_and_calendar_are_pending` | Contract change | câu kể không có động từ tạo không còn tạo lịch; kèm fixture cũ | FAIL |
| `test_voice_memory_create_fsm.py::test_calendar_draft_ignores_memory_scoped_confirmation` | Contract change | câu kể không có động từ tạo không còn tạo lịch; kèm fixture cũ | FAIL |
| `test_voice_memory_create_fsm.py::test_calendar_questioned_cancel_keeps_pending_and_local_entrypoint_safe` | Fixture defect | audio_context=None / pending thiếu device_id | FAIL |
| `test_voice_memory_create_fsm.py::test_calendar_semantic_confirmation_fallback_dispatches_once_and_verifies` | Fixture defect | context/conflict_version; câu 'Đã lưu lịch.' (ed3cc6fc) | PASS (5C) |
| `test_voice_memory_create_fsm.py::test_default_voice_memory_create_remains_blocked_without_verified_backend` | Fixture defect | audio_context=None / pending thiếu device_id | FAIL |
| `test_voice_memory_create_fsm.py::test_explicit_calendar_confirmation_never_confirms_pending_memory` | Fixture defect | audio_context=None / pending thiếu device_id | FAIL |
| `test_voice_memory_create_fsm.py::test_memory_scoped_confirmation_without_memory_pending_is_direct_and_safe[False]` | Fixture defect | audio_context=None / pending thiếu device_id | FAIL |
| `test_voice_memory_create_fsm.py::test_memory_scoped_confirmation_without_memory_pending_is_direct_and_safe[True]` | Contract change | câu kể không có động từ tạo không còn tạo lịch; kèm fixture cũ | FAIL |
| `test_voice_memory_create_fsm.py::test_memory_semantic_confirmation_fallback_dispatches_once` | Fixture defect | audio_context=None / pending thiếu device_id | FAIL |
| `test_voice_memory_create_fsm.py::test_question_marked_memory_confirmation_false_positive_model_fails_closed` | Fixture defect | audio_context=None / pending thiếu device_id | FAIL |
| `test_voice_memory_create_fsm.py::test_saved_calendar_shared_confirmation_dispatch[delete-CANCEL-False]` | Fixture defect | manager thiếu .adapter | PASS (5C) |
| `test_voice_memory_create_fsm.py::test_saved_calendar_shared_confirmation_dispatch[delete-CONFIRM-False]` | Fixture defect | manager thiếu .adapter | PASS (5C) |
| `test_voice_memory_create_fsm.py::test_saved_calendar_shared_confirmation_dispatch[delete-DETERMINISTIC-False]` | Fixture defect | manager thiếu .adapter | PASS (5C) |
| `test_voice_memory_create_fsm.py::test_saved_calendar_shared_confirmation_dispatch[delete-REJECT-False]` | Fixture defect | manager thiếu .adapter | PASS (5C) |
| `test_voice_memory_create_fsm.py::test_saved_calendar_shared_confirmation_dispatch[update-CANCEL-False]` | Fixture defect | manager thiếu .adapter | PASS (5C) |
| `test_voice_memory_create_fsm.py::test_saved_calendar_shared_confirmation_dispatch[update-CONFIRM-False]` | Fixture defect | manager thiếu .adapter | PASS (5C) |
| `test_voice_memory_create_fsm.py::test_saved_calendar_shared_confirmation_dispatch[update-CONFIRM-True]` | Fixture defect | manager thiếu .adapter | PASS (5C) |
| `test_voice_memory_create_fsm.py::test_saved_calendar_shared_confirmation_dispatch[update-DETERMINISTIC-False]` | Fixture defect | manager thiếu .adapter | PASS (5C) |
| `test_voice_memory_create_fsm.py::test_saved_calendar_shared_confirmation_dispatch[update-REJECT-False]` | Fixture defect | manager thiếu .adapter | PASS (5C) |
| `test_voice_memory_create_fsm.py::test_unrecognized_memory_confirmation_is_consumed_without_fallback_or_mutation` | Fixture defect | audio_context=None / pending thiếu device_id | FAIL |
| `test_voice_memory_create_fsm.py::test_unrelated_calendar_turn_preserves_pending_voice_memory` | Fixture defect | audio_context=None / pending thiếu device_id | FAIL |
| `test_voice_memory_create_fsm.py::test_voice_memory_create_production_adapter_dispatches_once[mismatched_readback]` | Fixture defect | audio_context=None / pending thiếu device_id | FAIL |
| `test_voice_memory_create_fsm.py::test_voice_memory_create_production_adapter_dispatches_once[saved]` | Fixture defect | audio_context=None / pending thiếu device_id | FAIL |
| `test_voice_memory_create_fsm.py::test_voice_memory_create_production_adapter_dispatches_once[timeout]` | Fixture defect | audio_context=None / pending thiếu device_id | FAIL |
| `test_voice_memory_create_fsm.py::test_voice_memory_create_uses_existing_consent_fsm[D\u1ea1, t\xf4i \u0111\u1ed3ng \xfd \u1ea1-True]` | Fixture defect | audio_context/device_id/session.valid; câu trả lời mới | PASS (5C) |
| `test_voice_memory_create_fsm.py::test_voice_memory_create_uses_existing_consent_fsm[H\u1ee7y \u0111i-False]` | Fixture defect | audio_context/device_id/session.valid; câu trả lời mới | PASS (5C) |
| `test_voice_memory_create_fsm.py::test_voice_memory_create_uses_existing_consent_fsm[Kh\xf4ng \u0111\u1ed3ng \xfd-False]` | Fixture defect | audio_context/device_id/session.valid; câu trả lời mới | PASS (5C) |
| `test_voice_memory_create_fsm.py::test_voice_memory_create_uses_existing_consent_fsm[Kh\xf4ng c\u1ea7n l\u01b0u-False]` | Fixture defect | audio_context/device_id/session.valid; câu trả lời mới | PASS (5C) |
| `test_voice_memory_create_fsm.py::test_voice_memory_create_uses_existing_consent_fsm[V\xe2ng, \u0111\u1ed3ng \xfd nh\xe9-True]` | Fixture defect | audio_context/device_id/session.valid; câu trả lời mới | PASS (5C) |
| `test_voice_memory_create_fsm.py::test_voice_memory_create_uses_existing_consent_fsm[\u0110\u1ed3ng \xfd-True]` | Fixture defect | audio_context/device_id/session.valid; câu trả lời mới | PASS (5C) |
| `test_voice_memory_create_fsm.py::test_voice_memory_create_uses_existing_consent_fsm[\u0110\u1ed3ng \xfd.-True]` | Fixture defect | audio_context/device_id/session.valid; câu trả lời mới | PASS (5C) |
| `test_voice_memory_create_fsm.py::test_voice_memory_create_uses_existing_consent_fsm[\u0110\u1eebng l\u01b0u-False]` | Fixture defect | audio_context/device_id/session.valid; câu trả lời mới | PASS (5C) |
| `test_voice_memory_create_fsm.py::test_voice_memory_read_is_direct_and_preserves_pending_proposal` | Fixture defect | adapter/context thiếu; đáp án đánh số (e1c4f711) | PASS (5C) |

## Phase 5D result

- Full suite: 2193 PASS, 33 FAIL, 1 SKIP (start 2164/62/1). 0 new failures, 0 env leaks, production source SHA unchanged.
- Fixture: 26/40 PASS. Outdated: 3/8 PASS. Dependency test still FAILs (no skip added).
- Corrections to the Phase 5C table: diagnose_pa01_delete (4) is a script defect; v7 launcher (5) is not outdated (test added in 32e0f084, scripts never matched; start-native-dev.ps1 runs `tailscale funnel --bg`); calendar_entity_boundary (10) also needs a wording expectation approval (scratch check: only 3 would then fail).

| Test ID (Phase 5C class) | 5D status | Note |
|---|---|---|
| `test_business_trace_31l9b2d.py::test_provider_instrumentation_preserves_keyword_options_and_closes` (Fixture defect) | PASS | fixed |
| `test_calendar_entity_boundary.py::test_confirmed_create_sends_title_in_prepare_and_mutation` (Fixture defect) | FAIL | fixture repaired; old wording assertion not approved for change |
| `test_calendar_entity_boundary.py::test_create_five_cases_through_voice_handler[Ng\xe0y mai t\u1eeb 7 gi\u1edd \u0111\u1ebfn 8 gi\u1edd s\xe1ng t\xf4i mu\u1ed1n \u0103n s\xe1ng-\u0103n s\xe1ng-False]` (Fixture defect) | FAIL | fixture repaired; old wording assertion not approved for change |
| `test_calendar_entity_boundary.py::test_create_five_cases_through_voice_handler[T\u1ea1o l\u1ecbch \u0103n s\xe1ng t\u1eeb 7 gi\u1edd \u0111\u1ebfn 8 gi\u1edd s\xe1ng ng\xe0y mai-\u0103n s\xe1ng-False]` (Fixture defect) | FAIL | fixture repaired; old wording assertion not approved for change |
| `test_calendar_entity_boundary.py::test_create_five_cases_through_voice_handler[T\u1ea1o l\u1ecbch \u0103n s\xe1ng v\xe0o 7 gi\u1edd s\xe1ng \u0111\u1ebfn 8 gi\u1edd s\xe1ng ng\xe0y mai-\u0103n s\xe1ng-False]` (Fixture defect) | FAIL | fixture repaired; old wording assertion not approved for change |
| `test_calendar_entity_boundary.py::test_create_five_cases_through_voice_handler[T\u1ea1o l\u1ecbch h\u1ecdc l\u1ecbch s\u1eed t\u1eeb 7 gi\u1edd \u0111\u1ebfn 8 gi\u1edd s\xe1ng ng\xe0y mai-h\u1ecdc l\u1ecbch s\u1eed-False]` (Fixture defect) | FAIL | fixture repaired; old wording assertion not approved for change |
| `test_calendar_entity_boundary.py::test_create_five_cases_through_voice_handler[T\u1ea1o l\u1ecbch v\xe0o 7 gi\u1edd s\xe1ng ng\xe0y mai-\u0103n s\xe1ng-True]` (Fixture defect) | PASS | fixed |
| `test_calendar_entity_boundary.py::test_create_separates_named_title_from_trailing_schedule[T\u1ea1o l\u1ecbch c\xf3 t\xean H\u1ecdc ti\u1ebfng Anh v\xe0o ng\xe0y mai t\u1eeb 8 gi\u1edd s\xe1ng \u0111\u1ebfn 9 gi\u1edd s\xe1ng-H\u1ecdc ti\u1ebfng Anh]` (Fixture defect) | FAIL | fixture repaired; old wording assertion not approved for change |
| `test_calendar_entity_boundary.py::test_create_separates_named_title_from_trailing_schedule[T\u1ea1o l\u1ecbch c\xf3 t\xean L\u1ecbch c\xf4ng t\xe1c ng\xe0y mai t\u1eeb 8 gi\u1edd s\xe1ng \u0111\u1ebfn 9 gi\u1edd s\xe1ng-L\u1ecbch c\xf4ng t\xe1c]` (Fixture defect) | FAIL | fixture repaired; old wording assertion not approved for change |
| `test_calendar_entity_boundary.py::test_create_separates_named_title_from_trailing_schedule[T\u1ea1o l\u1ecbch c\xf3 t\xean Ng\xe0y Mai t\u1eeb 8 gi\u1edd s\xe1ng \u0111\u1ebfn 9 gi\u1edd s\xe1ng v\xe0o ng\xe0y kia-Ng\xe0y Mai]` (Fixture defect) | FAIL | fixture repaired; old wording assertion not approved for change |
| `test_calendar_entity_boundary.py::test_create_separates_named_title_from_trailing_schedule[T\u1ea1o l\u1ecbch c\xf3 t\xean \u201cH\u1ecdc v\xe0o ng\xe0y mai\u201d v\xe0o ng\xe0y kia t\u1eeb 8 gi\u1edd s\xe1ng \u0111\u1ebfn 9 gi\u1edd s\xe1ng-H\u1ecdc v\xe0o ng\xe0y mai]` (Fixture defect) | FAIL | fixture repaired; old wording assertion not approved for change |
| `test_calendar_entity_boundary.py::test_explicit_name_survives_missing_date_and_both_clock_turns` (Fixture defect) | FAIL | fixture repaired; old wording assertion not approved for change |
| `test_calendar_entity_boundary.py::test_move_keeps_title_from_the_selected_row` (Fixture defect) | PASS | fixed |
| `test_calendar_entity_boundary.py::test_post_stt_explicit_titles_do_not_enter_memory_or_delete[T\xf4i kh\xf4ng mu\u1ed1n x\xf3a l\u1ecbch ng\xe0y mai]` (Fixture defect) | PASS | fixed |
| `test_calendar_entity_boundary.py::test_post_stt_explicit_titles_do_not_enter_memory_or_delete[T\xf4i y\xeau ti\u1ebfng Anh]` (Fixture defect) | PASS | fixed |
| `test_calendar_voice.py::test_create_tomorrow_uses_current_vietnam_date_and_reads_date_back` (Fixture defect) | PASS | fixed |
| `test_delete_semantics_v2.py::test_v2_valid_workflow_queries_and_prepares_only` (Fixture defect) | PASS | fixed |
| `test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields0]` (Fixture defect) | PASS | fixed |
| `test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields1]` (Fixture defect) | PASS | fixed |
| `test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields2]` (Fixture defect) | PASS | fixed |
| `test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields3]` (Fixture defect) | PASS | fixed |
| `test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields4]` (Fixture defect) | PASS | fixed |
| `test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields5]` (Fixture defect) | PASS | fixed |
| `test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields6]` (Fixture defect) | PASS | fixed |
| `test_delete_semantics_v2.py::test_v2_workflow_blocks_unsafe_proposals_before_candidate_query[fields7]` (Fixture defect) | PASS | fixed |
| `test_diagnose_pa01_delete.py::test_clarification_uses_exact_voice_boundary_text` (Fixture defect) | FAIL | scripts/diagnose_pa01_delete.py passes audio_context=None (script defect, not fixture) |
| `test_diagnose_pa01_delete.py::test_workflow_stops_before_confirmation[multiple-expected_calls2-SELECTING_EVENT]` (Fixture defect) | FAIL | scripts/diagnose_pa01_delete.py passes audio_context=None (script defect, not fixture) |
| `test_diagnose_pa01_delete.py::test_workflow_stops_before_confirmation[none-expected_calls0-None]` (Fixture defect) | FAIL | scripts/diagnose_pa01_delete.py passes audio_context=None (script defect, not fixture) |
| `test_diagnose_pa01_delete.py::test_workflow_stops_before_confirmation[single-expected_calls1-WAITING_CONFIRMATION]` (Fixture defect) | FAIL | scripts/diagnose_pa01_delete.py passes audio_context=None (script defect, not fixture) |
| `test_live_local_identity.py::test_local_voice_prompt_requests_a_concise_plain_text_answer` (Outdated test) | PASS | fixed |
| `test_pa_tools.py::test_registry_all_features_and_schemas_are_explicit_and_unavailable` (Outdated test) | PASS | fixed |
| `test_pa_tools.py::test_unimplemented_tools_never_dispatch_or_report_success` (Outdated test) | PASS | fixed |
| `test_v7_deployment_launcher.py::test_backend_entrypoint_is_absolute_for_process_provenance` (Outdated test) | FAIL | NOT outdated: expected behaviour absent from the scripts; not updated |
| `test_v7_deployment_launcher.py::test_development_frontend_targets_only_isolated_backend` (Outdated test) | FAIL | NOT outdated: expected behaviour absent from the scripts; not updated |
| `test_v7_deployment_launcher.py::test_existing_launcher_only_reads_funnel_configuration` (Outdated test) | FAIL | NOT outdated: expected behaviour absent from the scripts; not updated |
| `test_v7_deployment_launcher.py::test_next_worker_requires_the_expected_v7_parent_entrypoint` (Outdated test) | FAIL | NOT outdated: expected behaviour absent from the scripts; not updated |
| `test_v7_deployment_launcher.py::test_run_bat_defaults_to_the_isolated_development_stack` (Outdated test) | FAIL | NOT outdated: expected behaviour absent from the scripts; not updated |
| `test_voice_memory_create_fsm.py::test_calendar_questioned_cancel_keeps_pending_and_local_entrypoint_safe` (Fixture defect) | PASS | fixed |
| `test_voice_memory_create_fsm.py::test_default_voice_memory_create_remains_blocked_without_verified_backend` (Fixture defect) | PASS | fixed |
| `test_voice_memory_create_fsm.py::test_explicit_calendar_confirmation_never_confirms_pending_memory` (Fixture defect) | PASS | fixed |
| `test_voice_memory_create_fsm.py::test_memory_scoped_confirmation_without_memory_pending_is_direct_and_safe[False]` (Fixture defect) | PASS | fixed |
| `test_voice_memory_create_fsm.py::test_memory_semantic_confirmation_fallback_dispatches_once` (Fixture defect) | PASS | fixed |
| `test_voice_memory_create_fsm.py::test_question_marked_memory_confirmation_false_positive_model_fails_closed` (Fixture defect) | PASS | fixed |
| `test_voice_memory_create_fsm.py::test_unrecognized_memory_confirmation_is_consumed_without_fallback_or_mutation` (Fixture defect) | PASS | fixed |
| `test_voice_memory_create_fsm.py::test_unrelated_calendar_turn_preserves_pending_voice_memory` (Fixture defect) | PASS | fixed |
| `test_voice_memory_create_fsm.py::test_voice_memory_create_production_adapter_dispatches_once[mismatched_readback]` (Fixture defect) | PASS | fixed |
| `test_voice_memory_create_fsm.py::test_voice_memory_create_production_adapter_dispatches_once[saved]` (Fixture defect) | PASS | fixed |
| `test_voice_memory_create_fsm.py::test_voice_memory_create_production_adapter_dispatches_once[timeout]` (Fixture defect) | PASS | fixed |

## Phase 5E result

- Task A: NOT APPLIED. The 10 failing assertions check the assistant reply. Create confirmation is the fixed template `_create_confirmation` (calendar_voice.py:164) and create success is fixed (`Đã lưu lịch.`), so no user utterance can satisfy the old expectations. Needs approval to change expected assertions; a scratch copy doing only that passes all 10 (44 PASS / 3 FAIL).
- Task B: `scripts/diagnose_pa01_delete.py` now passes a real AudioContext (2 lines). File tests 8/8 PASS (4 previously failing).
- Full suite: 2197 PASS, 29 FAIL, 1 SKIP. 0 new failures. 122 app source files unchanged. Tailscale/Funnel not run.

## Phase 5E follow-up (approved expected assertions)

- 10 create-flow tests in test_calendar_entity_boundary.py now expect `Bạn xác nhận lưu chứ?` / `Đã lưu lịch.`; utterances unchanged.
- Title stays checked independently (prepare payload, mutation arguments). These tests have no read-back assertion.
- 10/10 PASS. File 44 PASS / 3 FAIL. Full suite 2207 PASS, 19 FAIL, 1 SKIP; 0 new failures.
- Remaining 19: 10 contract change, 5 launcher, 3 source defect, 1 firmware dependency.

## Phase 5F findings (read-only analysis)

- P0 (pre-existing at HEAD): "đừng"/"dừng" folded to "đúng" and executed delete/create/memory writes. Fixed in 5G.1 (voice classifier path).
- Medium: "Đừng xóa nữa" / "Không xóa nữa" kept the pending delete. Fixed in 5G.1.
- Low (open): repeated "Xác nhận xóa" on a recurring event goes to Gemma analysis (no second delete). "lịch ngày mai và công việc dang dở" asks for clarification.
- Contract change (open): 8 tests state an event without a create verb (recommended: keep behaviour, update tests; one also expects asking "buổi"); 2 fuzzy-delete tests (recommended: keep strict matching).
- Launcher (open): start-native-dev.ps1 runs `tailscale funnel --bg --https=8443` automatically; run.bat default uses the real DB aiva_iot. Recommended: make Funnel opt-in.
- Firmware snapshot (open): of 25 files 9 match, 13 changed, 3 missing; the first failing assert is only CRLF.
- B580 risks (open): .env.local.intel_b580.example sets CALENDAR_VOICE_WRITES_ENABLED=false; start_local_stack.ps1 context default 8192 vs verified 16384 and no `-np 1 -fa auto`; lan_robot default tool_choice `required` vs AGENTS `auto`; native tests are offline only; nothing run on Vulkan. Gateway has no rate limit; ngrok Host/X-Forwarded and firmware Origin unverified.

## Phase 5G.1 result (P0 confirmation safety)

- Source: app/personal_assistant/confirmation.py and app/services/calendar_voice.py only. Tests: tests/test_phase5g_confirmation_safety.py (455).
- Before fix: 299 FAIL / 156 PASS. After: 455 PASS. Full suite 2663 PASS, 18 FAIL, 1 SKIP; 0 new failures, 1 old failure fixed, 0 env leaks.
- Behaviour: "Không xóa/sửa/cập nhật" is REJECT; unaccented "dung" never confirms; "Đông y"/"Dược" do not confirm; a negated delete naming any target invalidates the pending delete.
- Limitation (fail-closed): "Đúng, lưu" asks again (before: cancelled the draft). Cause: stop_signal regex in live_local.py, not changed.
- NOT APPLICABLE: task delete and task progress (NOT_IMPLEMENTED).
- OPEN, blocks GO: native_pending_turn (tool_registry.py ~428) still lets a model `confirm` through for "Đừng làm vậy", "dung", "Không phải", "Đừng hủy". Needs approval.
- Nothing committed.

## Phase 5G.1B result (native pending confirmation guard)

- Source: tool_registry.py (native_pending_turn) and confirmation.py (user_supports_native_decision). Test: tests/test_phase5g_native_guard.py (730).
- Before fix 298 FAIL / 432 PASS. After 730 PASS. Full suite 3393 PASS, 18 FAIL, 1 SKIP; same 18 IDs as 5G.1; 0 env leaks.
- Native confirm needs a CONFIRM from the shared classifier. Native reject/cancel needs the user's own refusal words, else clarify and keep pending.
- Behaviour: free-form consent such as "Xác nhận yêu cầu" now asks again.
- OPEN P0, blocks GO (pre-existing at HEAD, not fixed): non-native structured fallback (dialogue.py, `turn.kind == 'confirm'`) lets the model confirm memory update/delete on "Hừm", "dung", "Không phải", "Đừng hủy". Reproduced when LOCAL_NATIVE_TOOL_CHOICE is not `required` (or native off) with a mock model. Default `required` is not affected for these cases.
- Also unverified: similar model-driven recovery in reminder_voice.py and live_local.py (conflict recovery).
- Nothing committed.

## Phase 5G.1C result (unified confirmation safety)

- Closes the 5G.1B open P0. Source: confirmation.py, dialogue.py, reminder_voice.py, live_local.py. Test: tests/test_phase5g_model_authority.py (513).
- One rule for every model label: user_supports_native_decision (confirm = shared classifier CONFIRM or explicit "cứ làm như vậy/thế"; reject/cancel = user's own refusal words). Gated: dialogue.py (model turn and semantic result, incl. /local/chat producer), live_local.py (stop recovery, conflict recovery, semantic fallback), reminder_voice.py.
- "Bố"/"Bộ" no longer count as "bỏ".
- Full suite 3906 PASS, 18 FAIL, 1 SKIP; same 18 IDs; 0 env leaks.
- Known, not fixed (no write): memory update/delete in native off/auto raises to the caller on model error, invalid output or empty text. "thời" still folds to "thôi". A model `new`/`query` label can retire a pending proposal (not verified).
- Not verified: real Gemma, real MySQL, /local/chat route end to end, expiry for memory/planning pending.
- Rollback patches (local only): .git/aiva-local-patches/ — apply 5g1c, then 5g1b, then 5g1.
- Nothing committed.

## Phase 5G.1D result (confirmation final closure)

- Source: confirmation.py, dialogue.py, live_local.py (1 argument), personalization.py (1 argument). Test: tests/test_phase5g_confirmation_closure.py (95).
- Model failure during a pending memory change (voice and /local/chat, flag keep_on_model_failure): pending kept, short reply, session recovers. Other errors (bug, cancel, auth) still raise. The internal analyze API still returns 502.
- Model `new` needs the user's own request words (user_states_new_request); a read-only or unsupported analysis never replaces a pending proposal.
- "thời" no longer folds to "thôi".
- Expiry verified: memory, saved-plan changes, ended planning session. OPEN: unsaved planning drafts have no time limit (they live with the session).
- /local/chat verified end to end with mock model/Backend; that path never executes memory writes.
- Full suite 4001 PASS, 18 FAIL, 1 SKIP; same 18 IDs; 0 env leaks.
- Not verified: real Gemma, real MySQL, B580, device.
- Rollback: .git/aiva-local-patches/ — apply 5g1d, 5g1c, 5g1b, 5g1 in that order.
- Nothing committed.

## Phase 5G.2 result (B580 configuration validation, analysis + DryRun only)

- No source/launcher/template change. Nothing started. DryRun of start_local_stack.ps1 with dummy files: profile A/B arguments correct.
- ENV order: session env > AI_SERVER/.env.local > AI_SERVER/.env (only classes with env_file, e.g. BackendSettings, Gateway) > code default.
- Gaps: launcher has no -fa; -np is unset unless -Parallel 1; DryRun reports VALID without LOCAL_LLM_CHAT_TOKEN although /ready needs it; template lacks LOCAL_NATIVE_TOOL_CHOICE (code default `required`, AGENTS says `auto`) and LOCAL_LLM_MAX_CONTEXT_TOKENS (default 8192, estimate is chars/4).
- Model alias used by verified baselines: ggml-org/gemma-4-e4b-it-GGUF:Q4_0; must equal Backend modelCode (not verified against the B580 DB).
- Calendar writes need AI_SERVER CALENDAR_VOICE_WRITES_ENABLED=true and Backend gate; isolated path: NODE_ENV=test, 127.0.0.1:43316, aiva_iot_test_31i2, expiring ISOLATED_CALENDAR_CREATE_GRANTS. That flag does not gate Memory writes.
- Do not use run.bat on B580 (CUDA discovery, -ngl 99, kills processes, official DB aiva_iot).
- Proposed, awaiting approval: add -FlashAttention to launcher, require chat token in ConfigOnly check, add the two variables to the B580 template.

## Phase 5G.2B result (approved B580 configuration patch)

- start_local_stack.ps1: -FlashAttention ('', auto, on, off); `-fa` only when set. status_local_stack.ps1: LOCAL_LLM_CHAT_TOKEN required (CONFIG_INVALID before anything starts); "VALID" labelled as settings only. B580 template: LOCAL_LLM_MAX_CONTEXT_TOKENS=8192, LOCAL_NATIVE_TOOL_CHOICE=required.
- tests/test_local_stt_profile.py updated (39 PASS). Full suite 4012 PASS / 19 FAIL / 1 SKIP; the extra FAIL was the template test's own secret filter, fixed and rerun (39 PASS). Same 18 baseline IDs otherwise.
- Not covered by preflight: STT cache and Piper files (a missing one still shows only after the /ready wait).
- OPEN for Phase 6A: the B580 PC previously used F:\ai-models\gemma4-12b-q4_k_m.gguf. It is NOT assumed to be ggml-org/gemma-4-e4b-it-GGUF:Q4_0. Verify GGUF metadata, path, alias, Backend modelCode and Gemma-specific behaviour (alias must contain "gemma-4" for reasoning suppression). No model downloaded, renamed or deleted.
- Rollback: .git/aiva-local-patches/5g2b/rollback_5g2b.patch. Nothing committed.

## Phase 5G.3 - Contract resolution & launcher security (PASS_TEST)

- 10 contract tests updated to the approved contracts; no production source change was needed.
  Narrative sentences stay as a no-proposal/no-write test; similar-name delete deletes nothing.
- start-native-dev.ps1 no longer enables Tailscale Funnel; it only reads `funnel status --json`.
  A Funnel configured by an earlier run persists (--bg): check manually on machines that ran it.
- New tests: test_phase5g_launcher_funnel.py, test_phase5g_secret_output.py (value canaries).
- Full suite: 4042 PASS / 7 FAIL / 1 SKIP; no new failing test ID vs 5g1d and 5g2b baselines.
  Remaining: 4 launcher tests (pending decision), 2 source defects, 1 firmware dependency.
- Proposed, not applied: .git/aiva-local-patches/5g3/proposed_launcher_changes.txt
- Rollback: .git/aiva-local-patches/5g3/rollback_5g3.patch
- Test-stack DB isolation checked by reading source only (aiva_iot_test_31i2 on 43316).
- Phase 6A: llama-server -ContextSize must match LOCAL_LLM_MAX_CONTEXT_TOKENS;
  check STT model cache and Piper files before starting the runtime.

## Phase 5G.3B - Launcher safety patch + backward compatibility (PASS_TEST, mocks only)

- start-backend.cjs: Backend entrypoint is absolute (path.join(be,'src/main.ts')). Dev stack only.
- run.bat: identical to V9 HEAD. Removing its kills would break V9 re-run (skip busy ports),
  so the safe start is a separate wrapper, run_safe.bat (refuses to start, never kills).
  run.bat itself still kills; optional patch: .git/aiva-local-patches/5g3b/optional_run_bat_no_kill.patch
- Full suite: 4058 PASS / 6 FAIL / 1 SKIP. Open: 3 launcher tests (frontend isolation and
  run.bat native default not implemented), 2 source defects (5G.4), 1 firmware dependency.
- Rollback: .git/aiva-local-patches/5g3b/rollback_5g3b.patch

### Compatibility (source diff + existing tests; no runtime on any GPU)
- RTX + LAN: LAN/auth/protocol entry files unchanged vs V9; CUDA float16 defaults unchanged;
  ngrok not required. Shared business-logic changes apply to RTX too. Which LAN command the
  RTX member used is unconfirmed.
- Gateway (behind a tunnel) is stricter than V9: AI_SERVER_LOCAL_URL must be loopback
  port 8002/48002; inconsistent X-Forwarded-*/Origin rejected. Check RTX env before reuse.
- B580 + LAN: not provided by start_local_stack.ps1 (loopback only); no B580 LAN profile.
- B580 + ngrok: source/DryRun only; tunnel headers and firmware Origin unverified.

## FINAL PHASE 5 — CLOSURE (PASS_TEST only; no real service, GPU, DB or SSH)

Standing rules: user's "MASTER INSTRUCTION — AIVA-IOT B580 INTEGRATION" applies to later phases.
Each phase ends with report + STOP, waits for direct approval.

- 5G.4 fixed (calendar_voice.py): repeated delete consent with nothing pending no longer enters
  delete analysis; trailing "unfinished tasks" clause no longer forces a clarification on a
  calendar read; "biet lich" is not a title filter. Limit: only the calendar part is answered.
  "chua hoan thanh" wording is handled earlier by the existing V9 task-read branch (unchanged).
- AI_SERVER/AGENTS.md: RTX/B580 compatibility section. run_safe.bat: comment only (real DB,
  not a test launcher). start-backend.cjs approved. run.bat = V9.
- Full suite: 4071 PASS / 4 FAIL / 1 SKIP (libopus DLL missing), no env leaks.
  FAIL: test_firmware_snapshot_hashes_match_workspace_sources (blocks firmware phase, not 6A);
  test_development_frontend_targets_only_isolated_backend,
  test_next_worker_requires_the_expected_v7_parent_entrypoint,
  test_run_bat_defaults_to_the_isolated_development_stack (RTX/dev launchers; not on the
  B580 start path). All four also fail on V9.
- Rollback: .git/aiva-local-patches/5g4/rollback_5g4.patch (verified on scratch copy).
- Awaiting user decision: 8 business files; natural consent/refusal list; gateway rate limit.
- 6A gaps: start_local_stack.ps1 starts neither Backend nor MySQL; no isolated test DB on
  B580 verified; GGUF identity, context size, STT cache, Piper files unverified.

## PHASE 6A — B580 read-only survey over SSH (user approved observation only)

Access: Windows OpenSSH + agent key; no file written, nothing installed/started/stopped, no DB login,
no .env secrets or key files read. PASS_INTEGRATION / PASS_HARDWARE: NOT RUN.

- Host DESKTOP-RCSLKT8: Win11 Pro 26200, i5-12400F, 32 GB RAM, Arc B580 (driver 32.0.101.8974).
  Free: C 10.4 GB, F 151 GB. Python 3.14.7, Node 24.22.1, ngrok 3.39.13.
- llama-server (Vulkan build 12921) RUNNING 127.0.0.1:8001, -c 8192 -ngl 999, api-key file,
  model F:\ai-models\gemma4-12b-q4_k_m.gguf (7039 MB, sha256 bb722270d543...5391).
  NOT the V9/RTX baseline model (gemma-4-E4B Q4_0, -c 16384): Native Tool Calling must be re-verified.
- RUNNING from F:\codecapstone\tichhopv5 (branch ai-sever---ngrok, 7141743d, 2 changes):
  run_dev.py on 127.0.0.1:8081; ngrok publishes 8081; traffic policy allows only
  GET websocket /ws/dev-robot, else 404. Also F:\AIVA-Control-Center\app\control.py.
- No Backend listening. MySQL 8.0.46 service AIVA_MySQL on 127.0.0.1:3306; database folders
  aiva_iot and aiva_iot_test_personal_1795934068314 (schema/grants NOT verified).
- STT cache faster-whisper-small complete (model.bin 483,546,902 bytes) but its symlinks cannot be
  opened from an SSH session ("untrusted mount point"). Piper model+json and piper_tts 1.8.0 present.
- No V9 source on the B580 (F:\cap1 is an older tree 4909682 without .env/node_modules/venv).
- Tailscale: no serve/funnel config.

## PHASE 6B — point V9 (laptop) at the B580 model server (user: edit V9 only, do not touch V5)

- Added AI_SERVER/scripts/connect_b580.ps1 (SSH local forward 127.0.0.1:8001 -> B580 8001).
  No V9 business/config code change: LOCAL_LLM_BASE_URL default is already that address.
- Tunnel test: FAIL. B580 sshd_config has "AllowTcpForwarding local" + "PermitOpen 127.0.0.1:8090"
  ("administratively prohibited"). Not changed; needs approval. Tunnel process closed after test.
- Still needed: B580 llama API key in AI_SERVER/.env.local (not read or copied).
- Rollback: delete AI_SERVER/scripts/connect_b580.ps1.

### 6B result after user approval (B580 sshd change)
- B580 C:\ProgramData\ssh\sshd_config: one line, PermitOpen 127.0.0.1:8090 -> 127.0.0.1:8090 127.0.0.1:8001.
  Backup sshd_config.bak-aiva; sshd -t exit 0; sshd restarted (new service process verified).
- Tunnel: PASS_INTEGRATION (connectivity only): /health 200, /v1/models without key 401, tunnel closed.
  Inference with the API key, Backend model mapping and tool calling: NOT RUN.
- Rollback on B580 (admin): copy sshd_config.bak-aiva over sshd_config; Restart-Service sshd.

### 6B model inference through V9 (user approved)
- AI_SERVER/.env.local created from .env.local.intel_b580.example with the B580 key (git-ignored, never printed).
- V9 LlamaServerAdapter via tunnel: PASS_INTEGRATION. Model F:\ai-models\gemma4-12b-q4_k_m.gguf,
  2 short no-tool turns, first text 0.4-0.5 s, total 1.1 s (175 in / ~30 out tokens). Tunnel closed after.
- NOT RUN: native tool calling on this 12B model, long/tool prompts, STT/TTS, Backend, DB, ESP32.
- Rollback: delete AI_SERVER/.env.local (and connect_b580.ps1).

### 6B native tool selection on gemma4-12b (user approved; no execution, no Backend, no DB)
- V9 prompt/tools/validator, tool_choice=required, 23 tools, 17 utterances x2. Input ~4875 of 8192 ctx.
- Selection 29/34; selection + validation 22/34; typical 1.4-3 s.
  Wrong: plan delete -> planning_query 2/2; memory delete -> memory_query 2/2; "Đừng xóa..." -> event delete 1/2.
  Rejected (fail closed): date quoted with appended "(2026-12-12)" 5; computed session_count 6 in plan create 2/2.
- SAFETY (also on V9 baseline source, fake adapter): native event_delete_proposal for "Đừng xóa lịch
  họp nhóm ngày mai" reaches prepare:delete and asks to confirm deletion. Nothing executes without
  confirmation. NOT FIXED, awaiting approval.
- Evidence: .git/aiva-local-patches/6b/native_probe_12b.json, negated_delete_replay.py.txt.

### V9 AI_SERVER running against B580 (user: no business changes, only make it run)
- Laptop run_local.py (development-mock, 127.0.0.1:8002) + connect_b580.ps1, temporary and stopped after:
  /health llama_server READY; /local/chat 2 turns HTTP 200 (1.67 s, 1.0 s), session history kept;
  no token -> 401. PASS_INTEGRATION (text chat only). STT/TTS NOT_READY on laptop (not installed).
- Used the ai-ngrok venv read-only (-B). Laptop lacks AI_SERVER venv, BE deps/.env, STT model, Piper.
- Tracked AI_SERVER/logs/ai_server.log was appended by local runs; leave it out of any commit.
- Negated-delete safety defect stays open (user declined business changes).

### Voice with ESP32-S3 N16R8 — analysis only (no change)
- Board config: ai-ngrok/xiaozhi-esp32/main/boards/custom/esp32-s3-n16r8 (read-only). V9 firmware has no N16R8 board.
- Board connects to wss://<ngrok>/ws/dev-robot with a dev token = V5 now running on B580
  (F:\AIVA-Control-Center\app\control.py: AI_RUNTIME=cloud, development-mock, ROBOT_AI_MODE=local, port 8081).
- V9 /ws/dev-robot has no ai_mode "local" and no auto-listen VAD (V5 adds both). V9 /ws/robot needs
  integrated Backend + aiva_lan_v1; firmware AIVA_LAN_BOOTSTRAP is limited to the ST7789 board.
- Options: A) add the dev voice path to V9 (no reflash, voice chat only);
  B) full Backend path (Backend+test DB, device registration, N16R8 board in V9 firmware, reflash).

### User decision: keep all V9 business functions -> path B (plan only, nothing changed yet)
1. Laptop: N16R8 board into V9 firmware, enable AIVA_LAN_BOOTSTRAP for it, USB command to set ota_url
   (board has none), build with ESP-IDF 6.0.2 (C:\esp\v6.0.2). No flash.
2. B580 F:\aiva-v9: copy AI_SERVER+BE, install deps, isolated test DB from database_schema.sql
   (never aiva_iot). V5 keeps running.
3. Start V9 Backend/AI_SERVER on the test DB, register user/device, Local provider; test without ESP.
4. Gateway on 8081 + ngrok policy for /ws/robot and /xiaozhi/ota/ (stops V5; ask first).
5. Back up current ESP32 flash, flash, hardware acceptance (ask first).

## PHASE 7 step 1 — N16R8 board in V9 firmware (user approved; no business change, no flash, no B580)
- New main/boards/custom/esp32-s3-n16r8/ (from ai-ngrok, read-only); CMakeLists +5; Kconfig: board
  entry, AIVA_LAN_BOOTSTRAP also allowed for N16R8. USB "ws wss://host/ws/robot" sets ota_url in
  authenticated mode (same rule as ST7789 console). New build entry ...-v9. No shared C++ changed.
- Firmware static tests: 89 PASS / 2 FAIL (no C++ compiler; also fail on V9 baseline).
- BUILD: NOT RUN. Laptop ESP-IDF is broken/empty (eim status "broken"); earlier "installed" note wrong.
- Open hardware risk: ai-ngrok has an esp-ml307 TLS patch (patches/esp-ml307-tls-diag, "fast
  handshake") not ported; TLS to ngrok must be verified on device.
- Rollback: .git/aiva-local-patches/7a/rollback_7a.patch (verified on scratch copy).

### Firmware build (user installed-approval; no flash)
- ESP-IDF 6.0.2 installed on the laptop: C:\esp\v6.0.2\esp-idf, tools C:\Espressif (17 symlinks in
  examples/RIOT port not created; unused).
- ...-v9 build PASS_TEST (compile/link only) in C:\cap1\n16r8-build\fw (copy of V9 firmware source):
  fw\build\xiaozhi.bin and merged-binary.bin. NOT flashed; device behaviour NOT RUN.
- Earlier failure "command line too long" was caused by the long ESP-IDF path in ai-ngrok\.tmp.
- Next (awaiting approval): overwrite 167 / add 572 files in existing B580 F:\cap1 (no new folder).

### 7B. Local voice mode on /ws/dev-robot (laptop only; B580 untouched)
- AI_SERVER_ROBOT_AI_MODE=local + auto-listen (Silero, from ai-ngrok). Voice turns use V9's own
  transcript handler (extracted to make_local_transcript_handler; same behaviour).
- No Backend on this path: nothing is saved or read; calendar writes disabled; native tools off.
- PASS_TEST (fake STT/LLM/TTS): full suite 4078 PASS / 4 FAIL (same 4 as before) / 1 SKIP.
  Real model, B580 and ESP32: NOT RUN.
- Rollback: .git/aiva-local-patches/7b/rollback_7b.patch (git apply --check OK).
- F:\cap1 overwrite proposal above was withdrawn by the user (not done).
- Next (awaiting approval): stop V5 on B580, write this AI_SERVER into the V5 folder, verify ESP32.

### 7C. V9 AI_SERVER deployed into B580 V5 folder (user approved; over SSH)
- Written: 414 files into F:\codecapstone\tichhopv5\AI_SERVER (321 overwritten tracked, 93 new);
  .env.local, venv, logs untouched. Gateway restarted in desktop session via a temporary scheduled
  task (removed). llama-server, ngrok, MySQL not touched.
- Fix found live: dev path now uses the robot route's native tool defaults (shared
  local_native_tooling); dev-only prompt note that nothing can be saved (model had claimed
  "da ghi nho").
- Evidence (PASS_INTEGRATION, simulated board over public ngrok): hello, auto-listen, STT, reply,
  playback ACK for 2 turns. 12 typed requests with real Gemma: none claimed a save (prompt-based,
  not guaranteed). Physical ESP32: NOT RUN.
- B580 rollback: in F:\codecapstone\tichhopv5: git restore -- AI_SERVER ":!AI_SERVER/logs"; delete
  files listed in C:\Users\thmze\aiva-v9-new-files.txt; restart gateway.
- Laptop rollback: .git/aiva-local-patches/7c then 7b.

### 7D. V9 Backend on B580 (user approved; laptop source unchanged)
- Copied 30 V9 BE files into F:\codecapstone\tichhopv5\BE and built. New-file list:
  C:\Users\thmze\aiva-v9be-new-files.txt (restore: git restore -- BE, delete listed, rebuild).
- Rows added to aiva_iot_test_personal_1795934068314 only (synthetic user 2, device 2, LOCAL
  provider/model, quota; ids in %LOCALAPPDATA%\aiva\v9-sim-device.json). Backend startup also
  bootstrapped an admin user (id 3) from V5 .env; seeding now disabled in launcher.
- Launcher C:\Users\thmze\aiva-v9-stack.py (NODE_ENV=test; V5 .env files unchanged).
- FAIL: integrated turns needing quota admission get 409; usage_records lacks the 7 columns of
  BE/src/database/migrations/20261030_quota_admission.sql (both DBs). Nothing persisted.
  Device auth, config resolve and one schedule.query worked. Test services stopped.
- Awaiting user decision on adding those 7 columns to the test DB (no new table).

### 7E. V9 business functions persisting on B580 (user: "if V9 has it, apply it to B580")
Test database aiva_iot_test_personal_1795934068314 ONLY; aiva_iot not altered; no new tables
(40 -> 40). Additive columns applied:
- usage_records: 20261030_quota_admission.sql (7 columns + unique key + FK).
- docs/voice-group-i-ii-schema-proposal.sql (labelled REVIEW ONLY, not an official migration):
  personal_tasks deleted_at, session_number, event_id(+index, FK), cancelled_at, cancel_reason;
  personal_plans deleted_at, total_sessions; personal_reminders message;
  personal_events voice_create_key(+unique), voice_mutation_receipts.
- 20261115_group_i.cjs: personal_events series_id, recurrence_index, recurrence_exception;
  reminder_deliveries display_token, display_client_id, display_lease_until.
- 20261105_robot_handover.cjs: conversations assignment_history_id(+FK).
- AI_SERVER/docs/pa06-e2e-acceptance.md (team's deployed schema): personal_memories habit_time,
  habit_period, habit_frequency, habit_recurrence. No DDL for these exists in the repository.
- aiva_iot lacks all of the above, so these V9 writes cannot work against it as it is.

Evidence (PASS_INTEGRATION; simulated board, real Gemma + Backend + MySQL, DB readback):
- Spoken synthetic audio through real STT: calendar create, memory save.
- Typed transcript in place of STT (rig removed afterwards): calendar-linked reminder, calendar
  update (reminder moved) and delete (reminder cancelled), task create (+2 deadline reminders),
  memory recall.
- FAIL: planning create. The model's tool call is rejected (validation_error, live_local.py
  native handler) and the robot asks again; one run in four reached the wake/sleep question.
- "nhắc tôi ... lúc ..." without a calendar event: replied no matching reminder; nothing saved.
- Synthetic Piper "nhắc nhở cho ..." is mis-heard by STT; real voice NOT RUN.
- NOT RUN: physical ESP32, planning update, reminder delivery (scheduler off in test mode).

State left: test Backend/AI stopped; llama 8001 and dev voice gateway 8081 running. Temporary
files removed. Launcher C:\Users\thmze\aiva-v9-stack.py kept (diagnostics removed; not rerun
since that edit). B580 RAM: about 1.7 GB commit free with the full stack running.

### 7F. Public path for the full system, before connecting the board (user approved: open /ws/robot)
- B580 launcher C:\Users\thmze\aiva-v9-stack.py now starts BE 3000, AI 8002 and the V9 robot
  gateway (scripts/run_robot_gateway.py) on 8081. The dev chat gateway (run_dev.py) is stopped;
  do not use Control Center gateway start/stop while this is in place.
- ngrok restarted (same domain, same policy path) allowing only GET websocket /ws/robot.
  Previous policy: C:\Users\thmze\aiva-ngrok-policy-before.yml.
- PASS_INTEGRATION over the public URL (simulated board, real STT): memory saved with DB
  readback; wrong device credential refused (HTTP 403); other paths 404.
- Local only: POST /xiaozhi/ota/ through the gateway returns 200 (valid) / 403 (invalid). NOT yet
  open at ngrok; the firmware (CONFIG_AIVA_LAN_BOOTSTRAP=y) needs it before /ws/robot.
- Board registered in the TEST database: uid aiva-n16r8-test, device id 3, user 2; credential in
  %LOCALAPPDATA%\aiva\v9-board-device.json on B580 (not printed).
- Firmware review (read only): USB console takes "ws wss://<host>/ws/robot" (also stores the OTA
  URL) and "proof <uid> <credential>"; Wi-Fi via the board portal. NOT RUN on hardware.
- Proactive reminder speech is not available (AIVA_NOTIFY_AUDIO_ORIGIN unset; test mode).

### 7G. N16R8 firmware aligned with the working ai-ngrok image (user request; build copy only)
- The board (MAC 68:ee:8f:4c:b5:7c) was last shown running the ai-ngrok image built from
  ai-ngrok\.tmp\audio-firmware-source (2026-12-09, TLS to ngrok HTTP 101). ai-ngrok read only.
- Board folder and PCM16 speaker fix were already identical. Added to C:\cap1\n16r8-build\fw only:
  esp-ml307 TLS patch (esp_ssl.cc, esp_ssl_diag.h), Kconfig TLS_DIAGNOSTIC and FAST_HANDSHAKE,
  both flags in the -v9 build entry. NOT ported to V9 source (xiaozhi-esp32).
- PASS_TEST (build only): xiaozhi.bin 2826640 bytes, sha256 953a337f7d312ab2...; flags and strings
  present. NOT flashed. Planned: back up ota_0, write app only at 0x20000 (keeps NVS/Wi-Fi).

### 7H. /xiaozhi/ota/ opened on ngrok (user approved 2026-12-11)
- Policy now allows only GET websocket /ws/robot and POST /xiaozhi/ota/ (ngrok restarted).
- PASS_INTEGRATION over the public URL: board credential 200 with the /ws/robot address; wrong
  credential 403; none 401; GET ota, /health, /ready, /ws/dev-robot 404.
- Remaining before voice on hardware: flash, "ws" and "proof" over USB (board on the laptop).
- The old ai-ngrok board firmware (/ws/dev-robot) cannot connect while this policy is in place.

### 7I. Flash on COM3 (user approved)
- Backup first: C:\cap1\n16r8-build\backup-20261211\ (ota0.bin verified against flash, sha256
  6ec09fc62f7acfc0..., plus nvs/otadata/pt). Running image was ai-ngrok 12-09 (elf f1e9cf3f).
- Wrote xiaozhi.bin app-only at 0x20000 with esptool --no-stub; flash verify PASS.
- FAIL (hardware boot): continuous BROWNOUT_RST at about 97 ms (cpu_start). The esptool stub had
  already failed before the write, while the old image was on the board, which points to board
  power rather than the new image (not yet proven). Log: scratchpad boot-v9.log.

### 7J. First boot on hardware (after the user re-plugged: no brownout)
- PASS_HARDWARE: boot, PSRAM, Wi-Fi, USB "proof" and "ws" saved, one OTA bootstrap 200.
- FAIL: later TLS handshakes closed by the ngrok edge (about 1.15-1.25 s; ai-ngrok measured a
  limit of about 1 s). Activation runs with Wi-Fi modem sleep (ps=1; good 12-09 run was ps=0).
- Fix in build copy only: ActivationTask sets PERFORMANCE (N16R8 flag). Built, sha256
  b2c010ec280b1182..., NOT flashed.
- Flashed the fix (user approved). PASS_HARDWARE: no brownout, OTA bootstrap and /ws/robot
  connected (session established, idle). Handshake 1.07-1.15 s: still close to the edge limit.
  Voice turn, microphone and speaker: not yet verified.

### 7K. First voice turn on hardware (PASS_HARDWARE partial)
- Board heard the user (65 Opus packets), STT ok, server began the reply; then the board reported
  a playback failure and the server closed the socket (robot_transport.acknowledge, 1008).
  Likely cause: Wi-Fi left in MAX_MODEM after activation (log shows no PERFORMANCE during the
  turn). Not yet proven; two PLAYBACK_FAIL logs added to tell queue overflow from speaker write.
- Reconnect after the close failed TLS again even at ps=0 (handshake about 1.1 s vs edge limit
  about 1 s).
- Build copy only: N16R8 board always PERFORMANCE (replaces the ActivationTask edit), mbedtls PERF
  and ECP_FIXED_POINT. xiaozhi.bin 2873744 bytes sha256 fdc98e3a4f94e4bb..., NOT flashed.
- Flashed fdc98e3a (user approved). PASS_HARDWARE: no brownout, OTA bootstrap and /ws/robot session
  established, TLS handshake 0.84 s (was 1.07-1.15 s; ai-ngrok good run 0.84 s). Voice turn retest
  pending.

### 7L. Voice turn on real board and speaker diagnostic (2026-12-12)
- PASS_HARDWARE (software path): mic -> Opus -> STT -> server reply -> board playback ACK complete, no PLAYBACK_FAIL, over ngrok with the fast-handshake firmware.
- FAIL (audible output): the user hears nothing from the speaker. A diagnostic firmware (USB `tone`, built in the copy C:\cap1\n16r8-build\fw only, V9 source untouched) wrote 3 x 1 kHz beeps at volume 100 straight to the codec; the I2S write returned ok=1 for all three, yet nothing was audible. The user also reports never having heard sound from this board.
- Conclusion: the fault is in the MAX98357A / speaker / wiring / power (not V9 logic, not the audio path). Business tests by real voice are blocked until the speaker works; server-side events and DB readback remain the evidence.
- Board currently runs the diagnostic image (app partition 0x20000 only; NVS/Wi-Fi/credential untouched).

### 7M. Simulated-robot business tests on B580 (2026-12-12)
Rig: typed text replaces STT, simulated robot on /ws/robot (loopback), real Gemma/Backend/test DB. Level: PASS_INTEGRATION, not device E2E. Full stack (real STT + gateway) restored afterwards.
- PASS: calendar create (asks end time, then confirm), calendar query, reminder for an event (row 08:30 local), calendar delete (event + reminder cancelled), memory recall, task create with date and time in one sentence (task + two deadline reminders), task query.
- NOT PROVEN: memory write (the "ăn phở" item already existed; row count unchanged).
- FAIL: task create when the time is given as a follow-up answer to "Công việc này đến hạn ngày nào, lúc mấy giờ?" -> reply "Bản nháp vẫn được giữ..." and confirm says the draft is incomplete; nothing is written. Root cause not yet traced (reply text matches the recovery branch in app/services/live_local.py). Source not changed.
- SSH note: Git Bash ssh cannot use the Windows SSH agent; use Windows OpenSSH from PowerShell. B580 authorized_keys was fine.

### 7N. Task follow-up deadline fix applied to B580 only (2026-12-12)
- Cause (present in the V9 commit): with native_required and a pending draft, live_local.py sends the answer to the model; calendar drafts that are collecting info have a direct path, task drafts did not, so the answer was never written into the task draft.
- Change: 5 lines in app/services/live_local.py on B580 calling the existing continue_task_creation for a task draft in COLLECTING_INFO. Laptop V9 source NOT changed. Backup: C:\Users\thmze\aiva-live_local.before.py (sha256 7AD19CFE177D... before, 26AA1B0BC7D2... after).
- Local copy test: 204 pass / 3 pre-existing failures, same before and after.
- B580 PASS_INTEGRATION (typed STT): follow-up "date + time" answer -> proposal -> confirm -> row in test DB (two cases).
- Still open: (a) a date given in the first sentence without a time is discarded, so answering only the time still stalls (from code reading); (b) with "... hạn ngày 31/12/2026" in the first sentence the saved title kept that text ("mua vé hạn ngày 31/12/2026"). That junk-titled row is in the test DB.

### 7O. Keep the day given without a time; clean task title (2026-12-12, B580 only)
- Change in app/services/calendar_voice.py on B580 (start_task_creation / continue_task_creation): a first-sentence day without a time is kept and combined with a later time-only answer (reuses _task_deadline); a trailing "hạn <day>" is removed from the model-supplied title, only when it names a day. Laptop V9 source NOT changed. Backup: C:\Users\thmze\aiva-calendar_voice.before.py (sha256 AE39429E4B56... before, 660D074EE34C... after).
- Local copy: 490 task-related tests pass before and after; native/calendar set 204 pass + the same 3 pre-existing failures.
- B580 PASS_INTEGRATION (typed STT): "mua quà hạn ngày 31/12/2026" + "5 giờ chiều" -> title "mua quà", due 17:00 31/12; "gia hạn hợp đồng" title not truncated. Closes 7N items (a) and (b). The old junk-titled test row remains.

## UPSTREAM MERGE 32e0f084..dc31289d (378b6bea, 319d72a7, dc31289d) - 2026-12-12, user approved
- Laptop working tree only: 85 files (AI_SERVER, BE, frontend). HEAD stays 32e0f084; nothing staged or committed.
  Excluded: xiaozhi-esp32, .codex evidence, logs, root note file. B580 not touched.
- 77 files identical to dc31289d; 8 merged with the uncommitted safety work (4 had conflicts).
- Merge rules: consent keeps the stricter local gate; reject/cancel also accept upstream grounded_pending_control;
  plan naming follows upstream, but an unrelated invented name is still rejected.
- AI_SERVER PASS_TEST run: before 4079 PASS / 4 FAIL / 1 SKIP; after 4286 PASS / 19 FAIL / 1 SKIP.
  New 15 (open, user decision): 8 clause-style consent + 1 English "Cancel" (local stricter than upstream);
  6 upstream behaviour changes vs older tests (search window 30->365 days, conflict details read,
  multi-intent refusal stops the chain, task progress no longer rejects a missing target,
  wrong playback ACK count cancels turn instead of closing socket, first Opus frames unpaced).
- BE and frontend tests/build: NOT RUN (no node_modules on the laptop). Real model, B580, device: NOT RUN.
- Before any B580 deploy: B580 holds fixes 7N/7O not in laptop source; do not overwrite them unchecked.
- Rollback: .git/aiva-local-patches/merge-dc31289d/ - extract before.tar at repo root, delete paths in newfiles.txt.

### Follow-up (same day, user: keep strict consent; BE/FE/xiaozhi on laptop, AI_SERVER on B580)
- xiaozhi-esp32: 21 upstream files applied (identical to dc31289d). Not built or flashed; C:\cap1\n16r8-build\fw not resynced.
- npm ci in BE and frontend/next-app (lockfiles unchanged). Frontend: 69/69, typecheck, build PASS; 1 lint warning.
  Backend: build PASS; jest 20 FAIL / 16 SKIP / 839 PASS, the same 20 as at 32e0f084 (and the same 9 spec type errors).
- B580 NOT written. Package: .git/aiva-local-patches/b580-dc31289d/ (b580-original + b580-merged for the two
  hotfix files; the other AI_SERVER files are the laptop merged ones). 7N hotfix kept; 1 conflict resolved.
- BLOCKER for B580: new AI_SERVER sends `source` to /internal/ai/turns/start; the old BE on B580 rejects unknown
  fields, so every voice turn would fail. AI_SERVER and BE must be switched together.
- B580 stack is running (llama, MySQL, BE, AI_SERVER, gateway, ngrok); untouched.

### One-command start (user 2026-12-12: run.bat on laptop, AI on PC, database aiva_iot on PC)
- Added run_b580.ps1, AI_SERVER/scripts/b580_stack.py; run.bat delegates only when local marker .run-b580 exists.
  Checked: PowerShell/Python parse, dry-run, launcher tests (same 3 pre-existing fails). NEVER RUN for real.
- Still needed (awaiting approval): PC sshd (PermitOpen +3306 +8002, remote forward 127.0.0.1:3000); new AI_SERVER
  + b580_stack.py on PC; stop PC BE/AI/gateway; backup aiva_iot and add missing V9 columns; run.bat setup-env.
- Open: DB user rights on aiva_iot, APP_ENCRYPTION_KEY match, board/user registration exists only in the test DB.

### First real run (2026-12-12, user approved: run it, answer y, no backup)
- PC: sshd_config changed and sshd restarted (AllowTcpForwarding yes; PermitOpen +3306 +8002; PermitListen
  127.0.0.1:3000); old BE/AI/gateway stopped; AI_SERVER/app diff files copied; 36 additive columns/keys/constraints
  applied to aiva_iot (0 failed). Laptop: BE/.env, frontend/next-app/.env.local created.
- First BE boot failed (AI_USAGE_REPORT_TIMEOUT_SECONDS missing); fixed with =300 in BE/.env and run_b580.ps1.
- Third run PASS_INTEGRATION (health only): laptop BE 3000 /health and FE 3100 /login 200; PC 8002 /ready READY;
  PC -> laptop BE reverse tunnel OK. Web login, voice turn, robot: NOT RUN.
- OPEN: PC 8081 is held by scripts/run_dev.py (PID 9476, not started by the launcher), so b580_stack skipped the
  V9 robot gateway (run_robot_gateway.py). ngrok -> 8081, so the robot does not reach AI_SERVER 8002.
  The launcher still shows the gateway as RUNNING because it only checks the port.

## Simulated robot against the laptop database (2026-12-12, user approved)
Target: aiva_iot on the laptop 127.0.0.1:3306. Real board and Gmail account not touched.
- Earlier in the session: admin@example.test password hash reset (old hash in .git/aiva-local-patches/);
  ST7789 firmware aiva-iot-s3-st7789-lan flashed (app only), boots, TLS OK, OTA 403 until registered;
  PC dev chat gateway replaced by scripts/run_robot_gateway.py.
- Applied 20261030_quota_admission.sql (7 columns + unique key + FK) to laptop aiva_iot.
- Added: LOCAL model (direct INSERT: the API regex rejects backslashes, llama reports a Windows path),
  UNLIMITED quota, device sim-robot-pa-test-1 (id 1) paired to user 2 through the BE APIs. pa-test-1
  password was temporary during pairing and its original hash restored.
- Rig: PC C:\Users\thmze\aiva-sim\aiva_sim_robot.py (Piper -> Opus -> public /ws/robot -> real STT).
  Credential copy in the same folder and in %LOCALAPPDATA%\aiva on the laptop (not printed).
- PASS_INTEGRATION: greeting/time question, full chain with stored reply.
- FAIL: calendar query, memory recall. Task create with date and time in one sentence asked for them
  again (cause not traced). No business row was written.
- NOT PROVEN: calendar create, reminder, confirmations (STT mis-hears the Piper voice). NOT RUN: planning.
- BLOCKER: laptop aiva_iot lacks many columns in personal_events/memories/plans/reminders/tasks,
  reminder_deliveries, and tables personal_ai_receipts, personal_ai_message_receipts, compared with the
  PC databases. PC aiva_iot has them. Awaiting the user's decision.

## Laptop schema aligned to the PC (2026-12-12, user: PC database is the standard)
- Backup: C:\cap1\db-backup-20261212\aiva_iot-laptop-before.sql (contains user data and hashes).
  Previous tables also kept in database aiva_iot_old. Nothing dropped from either.
- aiva_iot now: the 39 PC tables with identical definitions, plus auth_email_otps (40). Row counts match,
  71 foreign keys, 0 orphans, BE health and admin login 200.
- Backfilled for 20 test reminders: title=message, timezone Asia/Ho_Chi_Minh, delivery_channel=old
  channel, idempotency_key migrated-<id>. Dropped-from-active columns that held no data otherwise.
- Known: BE modules/ai/ai.repository.ts:159 reads memory_key/memory_value (old schema), inside
  try/catch, so web chat gets no memories.
- Retest (simulated robot, Piper voice, real STT):
  PASS_INTEGRATION calendar create + confirm (personal_events id 1, 21/12 09:00-10:00, title "học nhóm"
  from STT). FAIL task create with date and time in one sentence (asks again; STT text was correct).
  FAIL earlier run: calendar query answered with an unsaved draft as if it existed.
  NOT PROVEN reminder, memory save/recall, task and calendar query (STT mis-hearing). NOT RUN planning.
- Confirmation must be a single keyword phrase; "Đúng rồi, đồng ý" is rejected.

## PC account and N16R8 merged into the laptop (2026-12-12, user approved "cách 1")
- Backup first: C:\cap1\db-backup-20261212\aiva_iot-laptop-before-merge.sql.
- Added: the PC's th*** account as laptop user 5 (still unverified email), and N16R8 68:ee:8f:4c:b5:7c as
  device 2 with its credential hash, lifecycle 'available' (NOT assigned).
- Not copied: admin@aiva.local, which owns the robot on the PC, with its conversation (6 messages). The
  BE requires the owner to be active, verified, with only role USER, which that account does not meet.
- Pending: choose the owner; pairing on the web, then AI profile and quota for that account.

## ST7789 registered and connected (2026-12-12, user approved)
- UID sd2-chIbX1ynCZf_yV1Y = device 3, owner user 4 (the user's own account). Pairing code entered for
  them through the BE's PairingService (their password untouched), approved as admin 1.
- user 4: UNLIMITED quota for LOCAL, ai_profiles row (LOCAL, model 1). Credential issued, written over
  USB (copy in %LOCALAPPDATA%\aiva\st7789-device.json, not in Git). No reflash.
- PASS_HARDWARE: boot, Wi-Fi, OTA bootstrap, /ws/robot session, idle, wake word "Hello AIVA" loaded.
  NOT RUN: voice turn, speaker output, business cases on the board.
- Board self-test (laptop speaker plays Piper speech, USB record/stop): PASS_HARDWARE for the software
  path mic -> STT -> Gemma -> reply -> playback ACK (3 of 5 turns completed). FAIL recognition: one turn
  near-correct ("Bây giờ là bây giờ rồi"), two empty_transcript, two Whisper hallucinations ("Hãy
  subscribe cho kênh ..."). No business row written. Speaker audibility NOT CONFIRMED.

## Cause of "task create asks for the date again" (2026-12-12, investigation only, no code change)
- app/services/calendar_voice.py _task_deadline (laptop and PC; present in baseline 32e0f084): a day/month
  date without a year returns None, so the reply is "Công việc này đến hạn ngày nào, lúc mấy giờ?" and
  repeating the date loops. With a year, or "ngày mai", it parses. Calendar create assumes this year.
- Evidence: parser and start_task_creation run on the PC with stored transcripts (fake Backend), and two
  simulated-robot turns with correct STT. Workaround: say the year.
- FIXED (user approved, "dựa vào bản v9 mà sửa lại"): a year-less task deadline now means this year, as
  calendar does; a passed one answers "... nói lại ngày giờ kèm năm". app/services/calendar_voice.py on
  laptop and PC (PC backup C:\Users\thmze\aiva-calendar_voice.before-year.py); new
  tests/test_task_deadline_year.py. PC tests 1375 pass, 1 failure that also fails without the change.
  PC AI_SERVER and gateway restarted. PASS_INTEGRATION (simulated robot): sentence without a year ->
  confirm -> personal_tasks 36 due 22/12 17:00 +07 with two deadline reminders. Not committed.
- Laptop brought in line with the PC (user asked): calendar_voice.py and live_local.py now contain the two
  task follow-up fixes (7N/7O); content equals the PC files that passed 1375 tests. Previous laptop files
  in .git/aiva-local-patches/before-pc-fixes/. Not committed.

## Remaining business cases, simulated robot, user pa-test-1 (2026-12-12, report only, no code change)
- PASS_INTEGRATION: memory save (personal_memories 1) and recall "Tôi thích uống gì?"; task query by
  name (due 22/12/2026 17:00).
- FAIL (speech heard correctly): (1) an unsaved calendar draft is reported as an existing schedule, seen
  twice; (2) planning create -> "Tên hoặc thông tin kế hoạch chưa khớp", twice; (3) "Tôi có những công
  việc nào ngày 22 tháng 12" -> asks list or by name.
- NOT PROVEN (STT mis-hears the Piper voice): query of a saved calendar event, calendar update and
  delete, event reminder. Calendar create passed earlier.

## 2026-12-12 - Fix: unsaved draft reported as existing data

- Change: `guard_unsaved_draft_claim` in `AI_SERVER/app/personal_assistant/tool_registry.py` (called from `native_conversation_result`), `live_local.py` passes the pending snapshot. Business workflows unchanged. New `AI_SERVER/tests/test_unsaved_draft_claim.py`. Applied on laptop and PC; PC AI_SERVER and gateway restarted.
- PASS_TEST: related test subset on PC 1000 passed; 4 failed + 7 errors are the same list as the baseline before the change.
- PASS_INTEGRATION (simulated robot, user 2): with a calendar draft pending, "Lịch đi khám của tôi đã có chưa vậy?" and "...ngày 20 tháng 12 tôi có lịch gì không?" answered that it is not saved and awaits confirmation; "Tôi đồng ý" then saved personal_events id 2 (2026-12-20 08:00 local, test data).
- Limit: while a draft is pending, a question about saved items still gets the pending-draft reply, not a list of saved items.
- Not tested on the ST7789 board with a real voice. Nothing committed.

## 2026-12-12 - Read checks against laptop database rows (simulated robot, user 2)

Rows before and after: events 2, tasks 29, reminders 22, plans 3 (no writes).
- Match DB: next week's events, tomorrow (none), task "nộp báo cáo" due 22/12 17:00, list of 3 plans, saved drink preference, overlap warning against event "học nhóm".
- FAIL: "...năm nay" is not accepted as a year, the robot asks "Ngày bạn hỏi là năm nào?".
- FAIL: "lời nhắc nào sắp tới" reads 5 old overdue reminders with internal [PA-22:...] tags and omits the two upcoming ones (19/12, 21/12).
- NOT PROVEN: queries for one named date (year digits are mis-heard from the Piper voice; `listen detect` text is ignored by the gateway).

## 2026-12-12 - Fix: upcoming reminders and "năm nay"

- Change: `reminder_voice.py` `_query` lists upcoming reminders first, only counts overdue ones (event-specific listing unchanged), no longer reads [PA-...] markers; `calendar_voice.py` `_pa08_window` accepts "<day> năm nay". New `tests/test_reminder_upcoming_and_this_year.py`. Copied to PC (PC backups C:\Users\thmze\aiva-*.before-reminder-year.py; laptop .git/aiva-local-patches/before-reminder-year/); PC AI_SERVER and gateway restarted. Nothing committed.
- PASS_TEST (PC, related subset): 1147 passed; 5 failed + 7 errors identical to the run before the change.
- PASS_INTEGRATION (simulated robot, user 2, no rows written): upcoming reminders 19/12 and 21/12 plus "19 overdue"; "Tôi có lịch gì ngày 20 tháng 12 năm nay?" returned "đi khám" 8-9.
- Note: when STT writes "Này" for "Ngày" at the start, the word is parsed as "this ..." and the robot asks which schedule. Not changed.
- Limit: BE returns at most 50 reminders, oldest first; accounts with more can still miss new ones.

## 2026-12-13 - Full business run (simulated robot, user 2)

Method: speech runs (Piper voice, often mis-heard) and typed-text runs through the real /ws/robot pipeline in-process (STT replaced; harness in session scratchpad, no port opened). Replies checked against laptop DB rows. No code changed. Rows of other users unchanged.
- PASS_INTEGRATION: calendar create / query by date / delete naming the date / overlap warning / reject; task create (+2 reminders) / query by name / complete; upcoming reminders; memory save / recall; list plans; time.
- FAIL with exact text: calendar update (2 phrasings); calendar delete without a date; task deadline change; task delete ("Chưa xác minh được kết quả"); tasks by date (asks list-or-name); standalone reminder create "Nhắc tôi uống thuốc lúc 8 giờ sáng ngày mai" ("Không tìm thấy nhắc nhở phù hợp"); memory delete ("Chưa xác minh được thay đổi"); plan create; free-time check; declining the pre-reminder with "Không cần nhắc trước đâu" ("Không" works).
- NOT PROVEN: weekly report said 0 tasks (not checked against the week's rows); reminder change/cancel (no reminder could be created).
- NOT RUN: real voice, reminder delivery to the device.
- Test rows left: event "đi chơi" 24/12, completed task "mua quà", memory "uống trà đào", event "đi khám" 20/12; events "đã bóng" and "đi bơi" cancelled.

## 2026-12-13 - Fixes for the failures of the full run

Changed (AI_SERVER only; laptop + PC; no BE/FE/DB schema change; nothing committed):
- reminder_voice.py: "nhắc tôi ... lúc <giờ> <ngày>" creates a standalone reminder; sends offset_minutes/immediate required by the BE DTO.
- local_runtime.py: memory workflow adapter gets the device token (update/delete never reached BE).
- tool_registry.py: a model-invented date is dropped from an update/delete selector that has a title and whose sentence names no date.
- planning_semantic.py: model-computed session total and wake/sleep times not said in this turn are dropped.
- live_local.py: a plan refused for a missing year says so. calendar_voice.py: completed task cancel says why; task_update takes entities.start as the new deadline.
- New tests/test_business_fixes_20261213.py. Backups: .git/aiva-local-patches/before-business-fixes/, PC C:\Users\thmze\aiva-*.before-business-fixes.py.

PASS_TEST: 1161 passed; 5 failed + 7 errors identical to before.
PASS_INTEGRATION (typed text, real pipeline): reminder create/query/cancel; memory delete; calendar update and delete without a date; plan create and save (plan 5: 9 sessions).
NOT EXERCISED: task deadline change, completed-task cancel message, plan-without-year message.
Still failing: deadline change (Gemma often picks task_query); tasks by date; free-time check; "Không cần nhắc trước đâu".
Running PC server NOT restarted yet: the fixes are not live for the board.

## 2026-12-13 - Plan creation check (no code change)

Typed text, real pipeline, pa-test-1.
PASS_INTEGRATION: full range with year + count -> answer wake/sleep -> proposal (6/6, 60 min) -> cancel; 3-session proposal and cancel; missing year refused with a clear message. Save was verified earlier (plan 5).
FAIL: same request with "hoc buoi toi" -> follow-up rejected ungrounded_required_period (planning_semantic.py:393), nothing saved.
FAIL: step-by-step over several turns loses the date range and asks for it again.
Also seen on plan 5: default 30 min without asking; sessions placed at wake time (06:00).

## 2026-12-13 - PC restart and reminder audio address (approved)

- Restarted PC ai + gateway twice; new code is live, board ST7789 reconnected.
- Added AIVA_NOTIFY_AUDIO_ORIGIN to PC AI_SERVER\.env.local (the file b580_stack.py loads). Backup PC C:\Users\thmze\aiva-env.local.before-notify.
- PASS_INTEGRATION: board session logs reminder admission enabled / ready.
- FAIL: audio download is still blocked by ngrok policy reports\ngrok\dev-robot-policy.yml (allows only /ws/robot and /xiaozhi/ota/). Gateway answers the route when called directly on the PC. Spoken reminders NOT verified; policy change awaits approval.

Then (approved): PC reports\ngrok\dev-robot-policy.yml also allows GET /internal/robot/reminder-audio; only ngrok restarted. Backup C:\Users\thmze\aiva-ngrok-policy.before-notify.yml.
PASS_INTEGRATION: the route now reaches the gateway from the public URL; other internal paths still 404; board reconnected with reminders enabled. NOT RUN: a real due reminder played on the board.

## 2026-12-13 - Audio test from the laptop speaker (no code change)

FAIL: played "Hello AIVA" (3 variants, Windows en-US voice) plus a Vietnamese question; server logged no turn; board serial (COM4) shows wake word "hello aiva" detected=0.
Board mic rms (pcm16_before_afe) 3170-3500 in silence and 2700-3530 while the laptop speaker (71%, not muted) played continuously for 30 s: the playback is not visible at the mic. Cause not determined (distance, mic, or wiring). NOT RUN: server-side speech reception.

## 2026-12-13 13:46 - Board reset and PC state (no code change)

- BOOT button: 4 presses went idle->listening; all turns cancelled backend_network_error (laptop->PC tunnel not running).
- Board rebooted with esptool (hard reset only, nothing written): joins Wi-Fi, not in config mode. OTA returns 426.
- Cause of 426: PC 8081 is held by AI_SERVER\scripts\run_dev.py, started 13:39 by F:\AIVA-Control-Center\app\control.py (not by us). PC 8002 and the V9 gateway are not running. Not stopped; awaiting approval.

## 2026-12-13 13:49 - V9 services restored (approved)

- Laptop tunnel started hidden: ssh pid 23468 (-L 8002, -R 3000). It does not survive a laptop restart.
- PC: stopped run_dev.py (pids 2000, 18580); b580_stack.py start brought up AI_SERVER 8002 and the V9 gateway 8081. AIVA Control Center left open; llama 8001 is its child process.
- PASS_INTEGRATION: gateway authorization_ready, AI /ready READY, board OTA ok, websocket session accepted, reminders enabled, heartbeat accepted. NOT RUN: a spoken turn.

## 2026-12-13 13:52 - First real-voice turn on ST7789 (no code change)

- BOOT press: listening, turn admitted, then stuck: firmware LAN_VAD saw "speech" once and never "silence" (mic noise rms ~3000-3400), so no listen.stop. A second BOOT press is ignored in half-duplex.
- Sent USB command "stop" (board console): 1488 Opus packets processed. PASS_INTEGRATION: STT 2.7 s, reply, TTS 51 frames, board playback complete.
- STT text "Hom nay toi co nut gi? Nut gi?" for "Hom nay toi co lich gi", so the reply asked about tasks. Audible output not yet confirmed by the user.
- Proposed (awaiting approval): firmware ends the turn on a second BOOT press and after a 10 s limit; build and flash ST7789.

## 2026-12-13 - End of speech after 3 s, no short turn limit (user request)

Changed (not committed): xiaozhi-esp32 main/application.cc (stop mic on server "processing"; second BOOT press sends the turn; device silence 2 s -> 3 s); AI_SERVER app/api/lan_robot.py (reuses LocalAutoSileroBoundary, 3 s, local runtime only); tests/test_lan_end_of_speech.py. Backups .git/aiva-local-patches/before-listen-stop/ (incl. previous xiaozhi.bin), PC C:\Users\thmze\aiva-lan_robot.before-end-of-speech.py.
- Firmware: build ok, app-only flash at 0x20000 verified, board boots. Host tests 94: 2 failures + 2 errors (no host compiler; other boards' configs). Behaviour with the new firmware NOT RUN by voice.
- PASS_TEST (PC): new test 3, laptop copy of test_lan_bootstrap 25, live_robot_pipeline 2, local_routing_guard 5. The older PC copy of test_lan_bootstrap hangs on test_silent_peer_times_out.
- PASS_INTEGRATION (real /ws/robot in process, Piper speech + white noise rms 100/1000/3300, fake STT, turn limit 120000): auto stop 3.2-3.7 s after speech; 2 s pause not cut; noise only never stops.
- PENDING approval: add AI_SERVER_ROBOT_MAX_TURN_DURATION_MS=120000 to PC .env.local (now 15000 default) and restart PC AI service.
- 14:13 (approved): PC .env.local AI_SERVER_ROBOT_MAX_TURN_DURATION_MS=120000 (backup PC C:\Users\thmze\aiva-env.local.before-turn-limit); AI service + gateway restarted. Gateway authorization_ready, /ready 200, board reconnected, heartbeats accepted (one transient backend_network_error at 14:13:38). NOT RUN: real-voice turn with auto stop.

## 2026-12-13 14:17 - Real-voice turns on ST7789 (no code change)

PASS_HARDWARE: 5 turns, all ended by the 3 s auto stop, replies played to completion. First audio 3.0-5.5 s after the stop (STT about 2.2 s).
STT misheard words: "gi"->"day", "dat lich"->"dac luc", "tao lich nhac hen"->"tao luc nhac hen". "Hom nay la thu may" and "bat dau luc 10 gio sang ngay mai" correct.
FAIL (reproduced with typed text on pa-test-1): event draft without a time, then "bat dau luc 10 gio sang ngay mai" -> model sends pending_response supplement without the time; server keeps the draft unchanged and replies "Ban nhap van duoc giu..."; the time is lost. Not fixed, awaiting approval.
The replay also logged one tts.pipeline_error on its third sentence; not seen on the board.

## 2026-12-13 14:24 - Fix: spoken time lost in two-step calendar creation (approved)

Changed (AI_SERVER only; laptop + PC; no tool schema, BE or DB change; nothing committed):
- calendar_voice.py: a title that is only "bat dau"/"ket thuc" (with or without "lich") next to a clock is the field name, not an event title; a time-only answer in the collecting path takes the draft's day, not today.
- live_local.py: the existing temporal supplement path also accepts an end-time answer and a bare "10 gio sang" (same prefix rule as the collecting workflow).
- New tests/test_calendar_supplement_time.py. Backups .git/aiva-local-patches/before-calendar-supplement/.
- PASS_TEST (PC): new test 10 (5 of them failed before the fix); broad run 1161 passed, 5 failed + 7 errors identical by name. test_calendar_voice::test_conflict_and_expired_draft_are_safe also fails without this fix.
- AI service + gateway restarted 14:24; /ready 200; board reconnected 14:24:20.
- PASS_INTEGRATION (real Gemma + BE + DB, typed text, pa-test-1): both forms reach "Ban xac nhan luu chu?" with 10:00-11:00 tomorrow, then cancelled; no DB change.
- NOT RUN: real voice on the board after this fix.

## 2026-12-13 14:28 - Real voice after the two-step time fix (log only)

PASS_HARDWARE: "Tao lich di kham ngay mai" -> asks start time.
FAIL: the answer "10 gio sang" was transcribed as "muoi gio sang" (number as a word, misheard); _CLOCK reads digits only, so the draft stays without a time. One earlier turn gave empty_transcript. The typed replay used digits and did not cover this. Not fixed, awaiting approval (code + AI restart).

## 2026-12-13 14:33 - Fix: hours transcribed as words (approved)

Changed (AI_SERVER only; laptop + PC; no schema change; nothing committed): calendar_voice.py _spoken_clock writes "muoi/muoi mot ... hai muoi ba gio" as digits only where the words around mark a clock; used by _parse, has_collection_recovery_evidence, the time answer in handle(), and the live_local supplement gate. Backups .git/aiva-local-patches/before-calendar-supplement/*.before-spoken-hours.py.
- PASS_TEST (PC): test_calendar_supplement_time 24; broad run 1161 passed, 5 failed + 7 errors same names as before.
- AI service + gateway restarted 14:32; /ready 200; board reconnected 14:32:40.
- PASS_INTEGRATION (typed text equal to the STT output, pa-test-1): "muoi gio sang" then "muoi mot gio sang" -> confirmation 10:00-11:00 tomorrow, cancelled, no DB change.
- NOT RUN: real voice after this fix.
- Open, not changed: hours 1-12 without morning/evening are refused and the end question does not ask for it; "gio ruoi" is not understood; reminders still read digit hours only.

## 2026-12-13 14:47 - PLN-01 check (no code change)

Typed text, real pipeline, pa-test-1. PLN-01: FAIL.
- With "uu tien buoi toi": model adds planning.required_period=EVENING without evidence next to preferred_period; rejected ungrounded_required_period (planning_semantic.py:393). Next turn became a memory proposal; "Dong y luu" saved habit memory id 4 (test user), no plan.
- Without that clause: asks wake time; the sample's sleep-time answer went to memory_query, not the plan. Cause in code NOT investigated.
- 14:46:06 llama-server on PC crashed (bad allocation, then GGML_ASSERT server-context.cpp:3609) during a replay; PC has no page file (possible cause, not confirmed). llama STOPPED, board voice unusable until restarted. Restart awaiting approval.

## 2026-12-13 14:50 - llama crash analysis (no change)

User restarted llama 14:48 (PID 13360); /ready READY. Crashed run: llama-vulkan, -c 8192, -ngl 999, 4 slots sharing one KV cache; prompts up to 5776 tokens; 96 "failed to find free space in the KV cache" warnings; task 1711 -> "bad allocation" -> GGML_ASSERT abort, while serving a replay request. Which allocation failed is unknown. PC has no page file.
Planning follow-up: wake/sleep times come from habit memory (planning_context.py) else asked; PLN-01 sample gives no wake time.

## 2026-12-13 15:00 - Fix: planning preference and wake/sleep answers (approved)

Changed (AI_SERVER only; laptop + PC; no schema/BE/DB change; nothing committed):
- planning_semantic.py: a period stated without chi/bat buoc/phai in its clause stays preferred_period, not required_period.
- live_local.py: planning_routine_evidence reads a wake/sleep answer to the plan's question and merges it through the existing supplement path instead of the model choosing a memory tool.
- New tests/test_planning_reply_fixes.py. Backups .git/aiva-local-patches/before-planning-reply/.
- PASS_TEST (PC, mock model): new test 16 + the full three-turn case; planning_engine 45; l24c6 29; broad run 1161 passed, 5 failed + 7 errors same names.
- AI service + gateway restarted; llama untouched, alive after all runs.
- Testing now goes to the RUNNING server only (user request): C:\Users\thmze\aiva-sim\live_client.py (Piper voice -> gateway 8081, device json of pa-test-1).
- PASS_INTEGRATION (one run): PLN-01 turn 1 accepted, sleep and wake answers merged, proposal 4/4 sessions of 60 min, asks to save.
- NOT RUN: save step via voice (machine voice misheard in later runs). One run gave a proposal with default title/count (1/20, 30 min): cause unknown, not reproduced.
- PLN-01 as written has no wake time, so it cannot finish without that answer or a saved habit.

## 2026-12-13 15:36 - Chuẩn bị thử giọng thật
- Dừng bài giọng máy ở 31/50 ca (NOT RUN: 19 ca; chưa đánh giá hết). Đã tắt 2 client thử của chính phiên này.
- Tải về F:\ai-models\stt-compare (PC B580) PhoWhisper-small và faster-whisper-medium; chưa chuyển đổi, chưa so sánh, server không đổi.
- llama /health 200, AI_SERVER /ready 200. Mốc dữ liệu tài khoản board (user 4): message 744, event 16, reminder 54.
- Phiếu thử: MAU_THU_GIONG_THAT_2026-12-13.md. Giọng thật: NOT RUN.

## 2026-12-13 16:30 - Fix: ghi nhớ nói lại bị kẹt bản nháp (đã duyệt phương án 1+2)
- Nguyên nhân: nháp ghi nhớ "chưa chắc" (chỉ giữ loại thông tin) nuốt câu nói lại, trả "Bản nháp vẫn được giữ".
- Sửa live_local.py: câu yêu cầu ghi nhớ mới thay nháp chưa chắc (dùng stop_pending sẵn có); câu báo đọc lại điều máy nghe (không đọc lại bí mật) và nêu "Hủy đi". Nháp đã xác minh giữ nguyên.
- Test mới tests/test_memory_restatement.py (trước sửa 5 lỗi / 5 đạt, sau sửa 10/10). Cập nhật 1 assertion 31l35; sửa kỳ vọng chữ hoa trong test_planning_reply_fixes (17/17).
- PASS_TEST (PC, mock model): broad 1212 passed, 13 failed + 7 errors = 12 tên cũ + 8 của 31l35 (lỗi y hệt trước khi sửa). AI + gateway đã khởi động lại.
- Giọng thật sau sửa: NOT RUN. Bản sao: .git/aiva-local-patches/before-memory-restatement/.

## 2026-12-13 16:45 - Ghi nhớ: đưa thẳng tới bước xác nhận; nháp chưa chắc không khóa người dùng
- Phiên 16:27-16:29 (giọng thật): "Hãy nhớ, tên của tôi là Hoàng" máy nghe đúng nhưng vẫn "chưa chắc", không có lời hỏi xác nhận. Tái hiện được khi Gemma gắn loại "addressing"; lệnh Gemma thật không được log.
- Sửa live_local.py: câu yêu cầu nhớ đọc được trực tiếp (voice_memory_create sẵn có) đi thẳng đường xác nhận, không qua Gemma; nháp chưa chắc bị bất kỳ câu mới nào (không phải xác nhận/hủy) thay thế; nháp đã xác minh chỉ bị câu nhớ mới thay.
- PASS_TEST (PC): test_memory_restatement 12/12 (trước sửa 9 lỗi / 3 đạt); broad 1212 passed, 13 failed + 7 errors, tên không đổi so với trước.
- Đã chép sang PC; CHƯA khởi động lại AI_SERVER (chờ duyệt). Bản sao: .git/aiva-local-patches/before-memory-consent/. Giọng thật: NOT RUN.
- 16:36 đã khởi động lại AI_SERVER + gateway theo duyệt; bản sửa ghi nhớ đã nạp. llama 200, /ready 200.

## 2026-12-13 - Ghi nhớ: Gemma quyết định câu nói về ai (theo yêu cầu "giao cho gemma thử")
- Kiểm tra: tool_choice đang là required (mặc định LOCAL_NATIVE_TOOL_CHOICE; không đặt trong env). Gemma chọn đúng memory_create_proposal cả ở required lẫn auto; lỗi ở bước server lọc theo từ "tôi/mình".
- Sửa: tool_registry thêm about/fact/value cho memory_create_proposal; voice_memory.spoken_value_proposal nhận giá trị chỉ khi đúng là lời người dùng; about=other thì không lưu; vẫn hỏi đồng ý.
- PASS_TEST 24/24, broad 1212 passed, 13 failed + 7 errors tên không đổi. PASS_GEMMA_RUNTIME (Gemma thật + thiết bị giả, không ghi DB) 8/8. Đã khởi động lại AI_SERVER + gateway. Giọng thật: NOT RUN.
- tool_choice không đổi. Bản sao: .git/aiva-local-patches/before-gemma-memory/.

## 2026-12-13 - Lập kế hoạch bằng giọng nói: hết kẹt (ngày đã qua, câu trả lời giờ dậy)
- Phiên giọng thật (board): máy nghe 2027 thành 2017 -> "gồm 0/6 buổi ... mở rộng khung giờ", không nói ngày đã qua. Trước đó "Hãy nhớ, tôi thường ngủ dậy lúc 6h sáng" khi đang hỏi giờ dậy bị "Bản nháp vẫn được giữ" 4 lần.
- Sửa: planning_engine.allocate trả future_dates khi khoảng ngày đã kết thúc; planning.format_draft hỏi lại ngày; live_local nhận câu chỉ chứa ngày/năm để sửa bản nháp, và câu "Hãy nhớ ... dậy lúc ..." dùng cho kế hoạch (nói rõ chưa lưu thói quen); thêm "tao/tui", "thức dạy".
- PASS_TEST (PC): test_planning_blockers 17/17 (trước sửa 11 lỗi / 6 đạt); broad 1229 passed, 13 failed + 7 errors, tên không đổi.
- PASS_INTEGRATION (server đang chạy, code CŨ, tài khoản test user 2, giọng máy): kế hoạch -> giờ dậy -> "Đồng ý" -> đã lưu plan #6 (dữ liệu test còn trong aiva_iot).
- Đã chép sang PC (3 file khớp bản laptop). Bản sao: .git/aiva-local-patches/before-planning-blockers/. Giọng thật: NOT RUN.
- Người dùng duyệt khởi động lại: ai + gateway chạy lại lúc 19:50 (+07), llama /health ok, AI_SERVER /ready READY, board đã mở phiên lại. Bản sửa đã nạp.

## 2026-12-14 - Kế hoạch mất tên mục tiêu bị thay bằng việc đang chờ
- Phiên giọng thật (user 4, tin 1095-1110, sau lần nạp bản sửa): STT "ổng thi trứng chỉ Google Colour ... tổng còn 6 buổi" -> "Kế hoạch cá nhân ... 0/1 buổi"; các câu xác nhận sau đó chỉ nhận "Bản nháp vẫn được giữ". Suy ra (log không ghi tham số Gemma): tên bị loại vì không khớp lời nói, planner lấy việc đang chờ (#48) thay vào.
- Sửa: planning_engine.allocate hỏi mục tiêu khi đã nêu số buổi mà không có tên (không nêu số buổi thì vẫn xếp việc đang chờ như cũ); live_local nhắc lại thông tin còn thiếu thay cho "Bản nháp vẫn được giữ" khi bản nháp còn thiếu.
- PASS_TEST (PC): test_planning_blockers 20/20 (2 ca mới lỗi trước khi sửa); broad 1232 passed, 13 failed + 7 errors, tên không đổi.
- Đã chép sang PC; CHƯA khởi động lại (chờ duyệt). Bản sao: .git/aiva-local-patches/before-missing-goal/. Trả lời câu hỏi mục tiêu trên server thật và giọng thật: NOT RUN.
- Ghi nhận chưa sửa: lượt 00:40 (+07) "Pipeline failed/pipeline_error" sau khi phát xong câu trả lời.
- Người dùng duyệt: đã khởi động lại (llama ok, /ready READY) và chạy thử giọng máy trên tài khoản test (tin 1111-1118). PASS_INTEGRATION: câu không có tên được hỏi lại mục tiêu dù còn nhiều việc đang chờ; "Hủy đi" dừng được, không lưu plan. FAIL: khi STT nghe sai câu trả lời ("Bục tiêu là tập tràn tiên o"), nhánh lỗi kiểm tra tham số trả "Bản nháp vẫn được giữ".
- Sửa tiếp nhánh đó (planning_missing_reply dùng chung). PASS_TEST (PC): 21/21; broad 1233 passed, 13 failed + 7 errors, tên không đổi. Đã chép sang PC; CHƯA nạp (cần duyệt khởi động lại lần nữa). Trả lời tên mục tiêu nghe đúng trên server thật: CHƯA chứng minh.
- Người dùng duyệt lần 2: đã khởi động lại, bản sửa đã nạp (llama ok, /ready READY). Hai lượt giọng máy (tin 1119-1138, không lưu plan): câu lập kế hoạch bị STT nghe sai số buổi ("6 bồi", "xáu buổi") nên không tạo được bản nháp -> bước trả lời tên trên server thật: CHƯA chứng minh. PASS_TEST: test_planning_blockers 22/22, gồm ca trả lời tên -> đủ 6 buổi, chưa lưu.
- Lỗi ghi nhận chưa sửa: khi số buổi bị nghe sai, câu trả lời nói ngày/thời lượng "vẫn có thể dùng" nhưng không có bản nháp nào được giữ (suy ra từ các lượt sau phải hỏi lại ngày).

## 2026-12-14 - "6 buổi" bị nghe thành "6 bụi"
- Giọng thật (user 4, tin 1139-1140): câu đủ thông tin nhưng STT ghi "6 bụi, mỗi bụi 60 phút" -> số buổi không khớp, board nói tên chưa khớp và không giữ bản nháp.
- Sửa: stt.restore_session_word đổi bụi/bồi/buội... về "buổi" chỉ trong câu kế hoạch đếm buổi; live_local khi số buổi không nghe được vẫn giữ tên/ngày/thời lượng và hỏi số buổi, câu báo lỗi không còn hứa giữ thông tin; planning_engine coi thời lượng đã nêu cũng là mô tả một hoạt động (thiếu tên thì hỏi, không xếp việc đang chờ).
- PASS_TEST (PC): test_planning_blockers 28/28 (trước sửa 4 lỗi); broad 1240 passed, 13 failed + 7 errors, tên không đổi.
- Đã chép sang PC; CHƯA khởi động lại (chờ duyệt). Bản sao: .git/aiva-local-patches/before-buoi/. Giọng thật: NOT RUN.
- Người dùng duyệt: ai + gateway đã khởi động lại, llama ok, /ready READY. Bản sửa đã nạp. Chờ người dùng thử giọng thật.

## 2026-12-14 - Lập kế hoạch bằng giọng thật trên board: ĐẠT
- PASS_HARDWARE (user 4, tin 1141-1146): một câu đủ tên/ngày/6 buổi/60 phút -> đề xuất 6/6 -> "Đồng ý lưu" -> plan #7 (ôn thi), events 23-28 và tasks 53-58, các buổi 06:00-07:00 (+07) ngày 10, 11, 12, 18, 19, 25/01/2027. Log không có WARNING/ERROR.
- Ghi nhận chưa sửa: "Có" sau câu hỏi "Bạn có muốn lưu kế hoạch này không?" chỉ nhận "Bản nháp vẫn được giữ".

## 2026-12-14 - "Có" là đồng ý khi board vừa hỏi lưu (người dùng duyệt)
- live_local.answers_save_question: chỉ khi câu trả lời ngay trước của board là "muốn lưu kế hoạch này không?" hoặc "đồng ý lưu không?" và người dùng chỉ nói "Có" (có dấu, không phải câu hỏi) thì xử lý như "Đồng ý lưu". Câu hỏi lưu dù trùng lịch KHÔNG đổi.
- PASS_TEST (PC): test_planning_blockers 52/52 (trước sửa 13 lỗi); broad 1264 passed, 13 failed + 7 errors, tên không đổi.
- Đã chép sang PC; CHƯA khởi động lại (chờ duyệt). Bản sao: .git/aiva-local-patches/before-co/. Giọng thật: NOT RUN.
- Người dùng duyệt và yêu cầu thêm cách nói đồng ý: ừ, vâng, được, ok, chốt, chuẩn, nhất trí, "lưu đi", "sát nhận lưu"... (chỉ sau câu hỏi lưu; "dạ"/"ừm" đứng một mình, câu từ chối, câu hỏi, câu có điều kiện không tính). PASS_TEST (PC): 91/91 (trước sửa 25 lỗi); broad 1303 passed, 13 failed + 7 errors, tên không đổi. ai + gateway đã khởi động lại, llama ok, /ready READY. Giọng thật: NOT RUN.

## 2026-12-14 - "Tôi chưa nghe rõ" khi lập kế hoạch bằng giọng thật
- Giọng thật (user 4, tin 1147-1150): "4 búi", "tháng 1, 2027", "vào bụi tối", "Đập kế hoạch ... Để ngày 25" -> không tạo được bản nháp.
- Sửa: stt.restore_session_word bổ sung các kiểu nghe nhầm đó, chỉ trong câu lập kế hoạch.
- PASS_TEST (PC): 95/95 (trước sửa 3 lỗi); broad 1307 passed, 13 failed + 7 errors, tên không đổi. Gemma thật (llama đang chạy, không ghi dữ liệu): câu lượt 2 sau khi sửa chữ -> phân tích hợp lệ; câu lượt 1 Gemma đổi "tập đoàn" thành "tập guitar" nên bị loại tên đúng quy tắc (luồng sẽ hỏi lại mục tiêu).
- Đã chép sang PC; CHƯA khởi động lại (chờ duyệt). Bản sao: .git/aiva-local-patches/before-heard/. Giọng thật: NOT RUN.

## 2026-12-14 - Đổi model nghe sang PhoWhisper-small
- Yêu cầu người dùng: so sánh model đã tải về PC, hơn thì áp dụng.
- So sánh (giọng máy Piper, 26 đoạn, CPU int8): small đang dùng 13,9% lỗi từ; PhoWhisper-small 5,7%; cùng khoảng 1,8 s/câu; medium không nạp được (hết bộ nhớ). Im lặng/nhiễu: PhoWhisper trả rỗng. Giọng thật: NOT RUN.
- Sửa: cho phép thư mục PhoWhisper-small-ct2 (ngoài repo, có model.bin); giải mã without_timestamps; đổi số viết bằng chữ thành chữ số; viết hoa đầu câu; "Co" sau câu hỏi lưu tính là "Có" (model mới viết như vậy). Model small giữ nguyên hành vi, vẫn là mặc định.
- PASS_TEST (PC): test_stt_vietnamese_model (trước sửa 17 lỗi); broad 1309 passed, 13 failed + 7 errors, tên không đổi. Đường STT của app trên 26 đoạn: 5,7% lỗi, số đúng 25/26.
- PC: model ở F:/ai-models/voice/PhoWhisper-small-ct2; .env.local đổi 1 dòng LOCAL_STT_MODEL. Hoàn tác: đặt lại Systran/faster-whisper-small rồi khởi động lại AI_SERVER.
- Bản sao mã: .git/aiva-local-patches/before-phowhisper/.
- Đã khởi động lại (người dùng cho phép), nạp cả bản sửa "búi/Đập kế hoạch" ở trên. PASS_INTEGRATION: /ready báo model PhoWhisper, llama OK. Thử trên server đang chạy (tài khoản test, giọng máy, tin 1151-1154): câu lập kế hoạch đủ ngày, 4 buổi, 60 phút, chỉ hỏi giờ thức dậy (tài khoản test vốn thiếu); "Hủy đi" bị nghe thành "Thuê đi" nên không hủy. Không lưu kế hoạch nào. Lần nối đầu 16 s sau khởi động bị 403 (ROUTE_UNAVAILABLE), thử lại thì được. Giọng thật: NOT RUN.

## 2026-12-14 - Phiên board đầu tiên với PhoWhisper (tin 1155-1156)
- Giọng thật, user 4: nghe đúng cả câu trừ "tập đàn" -> "tập đà"; STT 3,7 s. Board hỏi lại mục tiêu; chưa có bản đề xuất, không lưu gì mới.
- Thử riêng câu đó với llama đang chạy (không ghi dữ liệu): Gemma giữ nguyên "tập đà", được chấp nhận. Lượt thật log không ghi lời gọi công cụ, nên lý do mất tên (nhiều khả năng Gemma tự sửa thành "tập đàn" và bị loại) CHƯA chứng minh.
- Trả lời mục tiêu rồi lưu bằng giọng thật: NOT RUN. Không đổi mã.

## 2026-12-14 - Trả lời mục tiêu vẫn bị hỏi lại (tin 1157-1166)
- Giọng thật: nghe đúng 5/5 câu "Mục tiêu ..." nhưng lần nào cũng hỏi lại mục tiêu.
- Nguyên nhân (tái hiện bằng Gemma thật, Backend giả): Gemma trả planning_arguments.goal đúng, kèm title tự đặt ("Kế hoạch tập đàn") không có trong lời nói -> native_pending_turn loại cả lượt, dù luồng kế hoạch không dùng title đó.
- Sửa: tool_registry.native_pending_turn bỏ title thừa khi chính lượt đó đã có mục tiêu hợp lệ; lượt chỉ bổ sung số phút/ngày mà bịa tên vẫn bị từ chối như cũ.
- PASS_TEST (PC): 3 test mới lỗi trước sửa; broad 1312 passed, 13 failed + 7 errors tên không đổi. PASS_GEMMA_RUNTIME (không ghi dữ liệu): 6/6 câu ra đề xuất. Giọng thật: NOT RUN.
- SỰ CỐ: chép nhầm tool_registry.py bản laptop đè lên PC (bản laptop cần CalendarQueryOutput mà PC chưa có). Đã khôi phục bản PC ngày 13/12 16:46 + đúng phần sửa; server đang chạy không bị ảnh hưởng.
- LƯU Ý: laptop và PC lệch ở 8 file (local_chat, llama, runtime_config, backend_schedule, schema, tool_contracts, understanding, calendar_voice). Không chép cả file mà chưa đối chiếu với PC.
- CHƯA khởi động lại (chờ duyệt). Bản sao: .git/aiva-local-patches/before-goal-title/.

### Khởi động lại nạp bản sửa câu trả lời mục tiêu (14/12, người dùng cho phép)
- Restart AI_SERVER + gateway trên PC, llama giữ nguyên. /ready: llama READY, STT PhoWhisper-small-ct2; llama health ok sau lượt thử.
- Kiểm tra qua server đang chạy, tài khoản test (user 2), giọng máy, msg 1167-1172:
  PASS_INTEGRATION — "Mục tiêu là tập đàn." được nhận, server chỉ còn hỏi giờ thức dậy (không hỏi lại mục tiêu).
  FAIL — "Không lưu." STT nghe thành "Công lưu.", không hủy. Không kế hoạch nào được lưu (plans của user 2 và số bản ghi user khác không đổi).
- Giọng thật trên board: NOT RUN. Bản nháp đang chờ trên board đã mất do khởi động lại.

### Sửa/xóa lịch và kế hoạch bằng giọng nói (14/12, tài khoản test user 2, giọng máy)
Trên server đang chạy (chưa có 3 bản sửa bên dưới):
- PASS_INTEGRATION: tạo lịch, đổi giờ, dời ngày, xóa lịch "gặp giảng viên" (events #29, msg 1197-1224).
- FAIL: STT nghe sai tên lịch -> câu trả lời tên lịch không tới được bản nháp.
- FAIL: tạo kế hoạch "học vẽ" sau hội thoại lịch: Gemma gửi "sessions_per_week": null, server coi là bịa số.
- FAIL: mọi câu sửa/xóa kế hoạch: Gemma chọn planning_query nên chỉ đọc tiến độ. Đổi mô tả công cụ không đủ (tối đa 1/6).
Đã sửa, đã chép sang PC, CHƯA khởi động lại:
- live_local: trả lời "lịch nào" đi vào bản nháp; nói lại cả câu thì thay bản nháp chưa chuẩn bị.
- live_local: hidden_plan_tools ẩn planning_query cho lệnh sửa/xóa kế hoạch (Gemma thật: 6/6 chọn đúng công cụ).
- tool_registry: tham số null = không nêu (PC vá riêng 2 dòng, vì file PC khác laptop).
- PASS_TEST trên PC: 18 + 9 + 101 test liên quan; toàn bộ 13 fail + 7 error cũ, không thêm.

### Kết quả sau khi nạp bản sửa (14/12, người dùng cho phép khởi động lại nhiều lần trong đợt này)
Sửa thêm (mỗi lỗi tìm ra khi thử thật):
- tool_registry: phạm vi "toàn bộ kế hoạch" Gemma tự thêm (sửa: thay bằng lời người dùng; xóa: bỏ, để hỏi lại); "kế hoạch X" = "X".
- calendar_voice: câu hủy nhận thêm "xóa" và "buổi số N"; live_local: native đưa câu này vào đúng workflow trước Gemma.
- planning_voice: câu hỏi phạm vi hủy kèm ví dụ cả câu.
PASS_INTEGRATION (giọng máy, tài khoản test user 2, có đọc lại database):
- Lịch: tạo, đổi giờ, dời ngày, xóa (events #29); trả lời lại tên lịch rồi từ chối (msg 1291-1296).
- Kế hoạch #8: tạo, đổi tên, dời hạn, hủy một buổi, hủy phần còn lại (cancelled cả 4 lịch, 4 việc).
- Hỏi tiến độ vẫn đúng; "xóa kế hoạch X" hỏi lại phạm vi, không đổi dữ liệu.
Chưa hỗ trợ (sẵn có từ trước, không sửa): đổi thời lượng mỗi buổi của kế hoạch đã lưu (server chỉ hỏi lại).
Ghi nhận: đổi tên kế hoạch không đổi tên các lịch/việc đã sinh; STT giọng máy hay nghe "Hủy" thành "Quy/Thuê".
Test trên PC (đính chính con số "1333 passed" ghi trước đó: chỉ là 43/164 file):
- Cả thư mục, chạy từng file (159 file): 4199 passed, 46 fail, 7 error, 9 skip; test_lan_bootstrap.py treo (>60s).
- SKIP 5 file vì tự khởi động server/launcher: robot_gateway, websocket, launcher_safety, internet_gateway, phase5g_launcher_funnel.
- Chạy lại 18 file lỗi/treo bằng code trước khi sửa hôm nay (6 module, chỉ nạp trong bộ nhớ): trùng tên và thông báo lỗi; 0 lỗi mới.
- Kết luận: các bản sửa hôm nay không gây lỗi trong phần đã chạy. Toàn bộ suite: FAIL do lỗi có sẵn, chưa điều tra nguyên nhân.
Giọng thật trên board: NOT RUN.
PC khác laptop: tool_registry 2 dòng, calendar_voice 4 dòng (lệch có từ trước). Chưa commit.

### Giọng thật trên board (14/12, tài khoản board user 4, msg 1299-1312)
- PASS_HARDWARE: lập kế hoạch #9 "học vẽ" và lưu; đổi tên thành "học tranh màu" (đọc lại database).
- FAIL: dời hạn (2 lần), hủy buổi 4. STT nghe tên thành "hộp tranh màu"/"trăn màu"; backend chỉ tìm đúng nguyên tên. Dữ liệu không đổi.
- FAIL: "hai tám" bị đổi thành "2 8" (lỗi `spoken_numbers_to_digits`). Đã sửa, PASS_TEST trên PC (129), CHƯA khởi động lại.
- Chưa thử: lịch. Chờ duyệt: khi nghe sai tên thì đọc danh sách kế hoạch cho người dùng chọn số (đổi hành vi).

### Chọn kế hoạch khi nghe sai tên + câu mẫu khi sửa (14/12, người dùng duyệt, đã khởi động lại)
- Không trùng tên: đọc danh sách kế hoạch đang hoạt động (tối đa 10), chọn "số N", vẫn hỏi đồng ý. Nói lại cả câu thì thay danh sách.
- Sửa/xóa không thành: câu trả lời kèm câu mẫu (kế hoạch, lịch).
- "Giới hạn kế hoạch ... ngày ..." viết lại thành "Dời hạn" (nghe nhầm cả trên board).
- PASS_TEST trên PC: 665 test liên quan; cả thư mục 4206 passed, 46 fail + 7 error trùng tên với trước khi sửa. Sau đó sửa stt.py, chạy lại 137 test liên quan: passed.
- PASS_INTEGRATION (giọng máy, tài khoản test, msg 1323-1336): hủy buổi và dời hạn với tên sai → danh sách → số 1 → bản xem trước → từ chối, kế hoạch #6 không đổi; câu mẫu lịch đọc ra.
- Giọng thật trên board cho phần này: NOT RUN. Bản PC trước khi sửa: C:\Users\thmze\aiva-sim\before-plan-pick. Chưa commit.

### Board, giọng thật (14/12 13:37-13:38, msg 1337-1342)
- PASS_HARDWARE: hủy buổi 4 với tên nghe sai ("học anh mầu") -> danh sách -> "Số 1" -> xem trước -> "Đồng ý".
- Đọc lại database: task 66, event 37, reminder 99-100 = cancelled; task 63-65, event 34-36 giữ nguyên; kế hoạch #9 active.
- Chưa thử trên board: dời hạn sau khi sửa, lịch (tạo/đổi/dời/xóa), câu mẫu.

### "Thay đổi hạn" (14/12 13:42, đã khởi động lại)
- Thêm từ sửa: thay đổi, thay tên/hạn, chỉnh, điều chỉnh; câu mẫu đổi thành "Thay đổi hạn kế hoạch ...".
- PASS_TEST trên PC: 645 test liên quan. PASS_INTEGRATION (giọng máy, user test, msg 1343-1356): dời hạn bằng "Thay đổi hạn", kể cả lúc đang chờ chọn số; từ chối, kế hoạch #6 không đổi.

### Đổi hạn bằng giọng thật không được (14/12 13:44) -> đọc câu sửa trước Gemma
- Board nghe "Thay đổi hạt kế hoạch hợp tranh mẫu đến ngày 28 tháng 2 năm 2027" và chỉ được đọc câu mẫu; không có gì chờ đồng ý, "Đồng ý" không tới server, kế hoạch #9 không đổi (hạn 15/02).
- Nguyên nhân của lần từ chối đó: chưa xác định (50 lần gọi model không tái hiện). Phát lại câu khác thấy Gemma dao động: gọi tool đọc bộ nhớ, lấy cả câu làm tên, tự thêm xếp lại lịch.
- Sửa: câu đủ "kế hoạch X thành/đến Y" đi thẳng `start_saved_plan_update` như lệnh xóa; ẩn tool chỉ đọc cho câu sửa; bỏ `reschedule_requested` tự thêm; "hạt" -> "hạn"; câu mẫu rút còn một ví dụ; ghi log `voice.native_rejected`.
- PASS_TEST trên PC: 4227 passed, 46 fail + 7 error trùng tên với trước khi sửa, 9 skip; 5 file server/launcher không chạy.
- PASS_INTEGRATION (giọng máy, user test, msg 1383-1400, đã khởi động lại): 3 lần "Thay đổi hạt ... hợp đàn" -> danh sách; 2 lần chọn "số 1" -> xem trước -> từ chối; lần 3 STT nghe "Số mực" -> hỏi chọn lại. Kế hoạch #6 không đổi.
- Giọng thật trên board cho đổi hạn: NOT RUN. Chưa commit.

### Bộ test board nhóm A và lịch (14/12 14:20-14:32, msg 1401-1452)
- PASS_HARDWARE: hủy buổi 3 kế hoạch #9; tạo kế hoạch #10 "học bơi" (4 buổi); tạo lịch "họp phụ huynh" (event 42) và đổi sang 14-15 giờ; đổi tên #7 thành "ôn thi cuối kỳ" (người dùng nói Đồng ý).
- FAIL: đổi hạn #9 (STT "Số mẫu" không chọn được, hạn vẫn 15/02); "Có" cho lời mời nhắc trước 10 phút bị đưa cho Gemma (ungrounded_semantic_span, không tạo nhắc); xóa lịch (STT "Só/Xó", "chiến tháng", "2002 bảy"; bài dời sang ngày 9 chưa nói nên lịch vẫn ngày 8).
- Sửa: "Có" trả lời được câu hỏi lưu lịch và nhắc trước; khôi phục chữ nghe sai; "năm hai nghìn hai bảy" -> 2027. Bản trước khi sửa: .git/aiva-local-patches/before-yes-and-delete.
- PASS_TEST trên PC: 4240 passed, 46 fail + 7 error trùng tên với trước khi sửa. Đã khởi động lại, READY.
- PASS_INTEGRATION / board cho phần sửa: NOT RUN - MySQL laptop (127.0.0.1:3306) ngừng trong khoảng 14:32-14:40, chưa rõ nguyên nhân.

### Board lỗi năm, "hoặc phụ huynh", trả lời giờ (14/12 14:55-14:59, msg 1497-1514)
- FAIL: "họp" nghe thành "hoặc" (event_delete_proposal:ungrounded_time); "2027" nghe thành "2002 bảy" (3 lần xóa không tìm thấy, tạo lịch ra năm 2002); "7 giờ" không có buổi bị trả lời chung chung, lặp lại. Không có dữ liệu nào thay đổi (event 42 còn nguyên, hạn #9 vẫn 15/02).
- Sửa: khôi phục năm và "lịch họp"; không hiểu giờ thì hỏi lại kèm ví dụ "từ 7 giờ sáng đến 8 giờ sáng". Bản trước: .git/aiva-local-patches/before-year-and-time-question.
- PASS_TEST trên PC: 4252 passed, 46 fail + 7 error trùng tên với trước khi sửa. Đã khởi động lại 15:07, READY. Board: NOT RUN cho phần sửa.

### Nói thẳng nhưng nghe không trọn câu (14/12, xóa/đổi lịch)
- Yêu cầu: trò chuyện tự do, nói thẳng nội dung thì vẫn hiểu dù STT nghe sai một phần. Giữ chế độ `required` (đã có tool trò chuyện), không thêm lời dặn vào system prompt.
- Sửa: tên lịch gần giống (không trùng) được đưa thành danh sách số, chỉ với tên gần như giống hệt, luôn hỏi đồng ý; đề xuất xóa/đổi của Gemma bị từ chối thì đọc lại từ chính câu người dùng, chỉ khi câu đó nói xóa hoặc đổi.
- PASS_TEST trên PC: 4259 passed, 46 fail + 7 error trùng tên với trước khi sửa, 9 skip. File trên PC khớp bản laptop/bản gộp. Đã khởi động lại 16:10, READY.
- Backend laptop và đường ssh (-L 8002, -R 3000) đã tắt; người dùng cho phép bật lại (npm run start; ssh chỉ 127.0.0.1).
- PASS_INTEGRATION (giọng máy, user 2, msg 1538-1543): "Xóa lịch học phụ huynh ..." -> danh sách 1 mục "họp phụ huynh" -> "Số 1" -> "Đồng ý" -> event 46 cancelled. Event 44, 45 (tên đúng, msg 1530-1537) cũng cancelled. Gemma còn sống sau test.
- Lượt đầu tiên ngay sau khi bật backend hỏng vì backend_timeout (msg 1525); chạy lại thì được.
- Board giọng thật cho phần này: NOT RUN.
- Chưa commit.

## ST7789: không lưu được WiFi mới (14/12, người dùng cho phép build + nạp)
- Trang cấu hình báo "chưa bật mã hóa NVS": bản đang chạy (ELF b1e8f5bee) build với SECURE_WIFI_PROVISIONING=y nhưng không có NVS_ENCRYPTION nên AddSsid từ chối mọi mạng.
- Sửa: build thư mục riêng xiaozhi-esp32/build-st7789-wifi-noenc (sdkconfig riêng: AIVA_SECURE_WIFI_PROVISIONING=n, NVS_ENCRYPTION=n), nạp chỉ app 0x20000 (hash verified, ELF 889809b0e). Không đụng NVS, eFuse, sdkconfig chung. Mật khẩu WiFi lưu không mã hóa.
- PASS_HARDWARE: boot, Wi-Fi đã lưu, IP, phiên /ws/robot, idle. Lưu WiFi mới qua trang web: NOT RUN.
- Quay lại: nạp %TEMP%\claude\s\928844518125\scratchpad\rollback-running-app-b1e8.bin (thư mục tạm) hoặc build-st7789-dog-wifi/pre-nvs-app.bin vào 0x20000.
- CẢNH BÁO: build-st7789-dog-wifi/xiaozhi.bin (17:07, phiên khác) bật mã hóa và dừng ở app_main nếu eFuse chưa có khóa HMAC; không nạp khi chưa duyệt đốt khóa. Variant -lan trong config.json vẫn bật NVS_ENCRYPTION.

## Nói chuyện tự do kèm từ nghiệp vụ (14/12, người dùng yêu cầu kiểm thêm rồi sửa một lần)
- Sửa: lọc câu nói chuyện (ẩn tool nghiệp vụ), nhắc nhở nói đủ ý đi thẳng, từ đệm đầu lệnh lịch, câu hỏi xem lịch có đuôi "nhỉ/nữa/đi", "tối nay", "chưa làm" không còn là tên kế hoạch, lệnh mới thay đề xuất ghi nhớ đang chờ, STT "nhắt/nhất mình ... giờ" và "tạo sức mình".
- PASS_TEST: 4311 pass, 46 fail + 7 error trùng tên với mốc cũ, 9 skip (máy PC).
- PASS_INTEGRATION (giọng máy, user 2, msg 1655-1760): câu nói chuyện đúng, các lệnh từng hỏng chạy đúng, DB không đổi (snap.cjs: 0 bảng đổi). Llama còn sống.
- AI_SERVER và gateway đã khởi động lại để nạp code; Llama không đụng.
- Còn lại: STT nghe sai từ ("tưới" -> "tới", "lịch đi bơi" -> "vịt đi bơi", "ôn thi" -> "ôm thi", "Ngày mai" -> "Mè mai"); câu trước lệnh bị nghe sai ("Bà mật tạo giúp mình lịch") vẫn lọt vào tên lịch; người dùng thấy ở câu hỏi xác nhận.
- Bộ lọc dựa trên từ khóa: câu tán gẫu không có từ cảm xúc/ý kiến vẫn do Gemma tự chọn.
- Board giọng thật: NOT RUN. Quay lại: .git/aiva-local-patches/before-small-talk/. Chưa commit.

## Thử mở rộng 2 giờ (14/12 19:53-21:50, người dùng yêu cầu)
- Sửa lỗi tìm được: "tối mai 8 giờ"; thứ trong tuần; hỏi bận/rảnh; "đọc lịch"; đuôi câu "vậy/nhỉ/không"; nhắc theo "N phút nữa"; giờ đứng trước "nhắc mình"; "ngày 20 ... 9 giờ" từng thành 20:00; "đặt báo thức" thành nhắc nhở; nhắc mới thay bản đang chờ; câu từ chối tự nhiên; "đổi tên mình thành X"; kế hoạch nói năm một lần; xóa nhắc nhở khi danh sách dài; ẩn tool theo câu (đổi lịch, hỏi một ngày, còn việc gì); nhiều câu STT nghe sai.
- Hành vi mới (chưa được duyệt riêng): nhắc theo thời gian tương đối, thứ trong tuần, báo thức tạo thành nhắc nhở, đổi tên đã nhớ, câu từ chối tự nhiên, ẩn tool theo câu.
- Quay lại: .git/aiva-local-patches/before-round2/, before-round3/, before-round4/. Chưa commit.
- Máy PC khác laptop ở calendar_voice.py và tool_registry.py: sửa từng đoạn trên bản gộp, không chép đè.
- Đợt 5-7 sửa thêm: tạo lịch với "chủ nhật/thứ X"; "cuối tuần"; hỏi bận theo thứ; nháp lịch/công việc còn thiếu nhường cho lệnh khác và vẫn trả lời câu hỏi lịch; "căng thẳng", "dày thật" là nói chuyện; thêm vài từ STT nghe sai.
- PASS_TEST: 4431 pass, 46 fail + 7 error trùng mốc cũ, 9 skip (PC). PASS_INTEGRATION (giọng máy, user 2): tạo/dời/xóa lịch "chủ nhật" ghi đúng DB (event 50); bản nháp công việc không còn giữ chân (msg 2263-2268).
- FAIL còn lại: "Quên tên mình đi" vẫn trả "Bạn hãy nói rõ đối tượng..." (msg 2271-2272; sửa regex trong voice_memory_change chưa đủ); "Hãy nhớ tên mình là X" khi tên đã là X rồi "Đồng ý" -> "Chưa xác minh được thay đổi" (msg 2267-2270).
- NOT RUN sau lần sửa cuối: nhắc "15 phút nữa" bằng giọng; board giọng thật.
- AI_SERVER và gateway đang chạy bản mới nhất (khởi động lại ~21:57).

## "Quên tên mình đi" (14/12 22:05-22:17, người dùng yêu cầu)
- Nguyên nhân (log): memory_delete_proposal:ungrounded_semantic_span, Gemma tự đặt tên mục. Sửa: khi câu nói là xóa tên thì lấy "tên mình" từ câu (tool_registry, dùng lại voice_memory_change).
- PASS_TEST: 4434 pass, 46 fail + 7 error như mốc cũ. PASS_INTEGRATION (giọng máy, user 2, msg 2277-2286): đổi tên, xóa tên, hỏi lại "Tôi chưa biết tên của bạn".

## Wi-Fi: cấu hình web thành công nhưng màn hình kẹt (14/12, người dùng báo)
- Nguyên nhân: /exit đòi X-Provisioning-Token (lớp bảo mật override) nhưng done.html không gửi -> 403, không bao giờ thoát chế độ cấu hình. Cùng lỗi: /saved/delete, /saved/set_default (còn gọi GET thay vì POST), /advanced/submit.
- Sửa: hai file assets của aiva-components/esp-wifi-connect (protectedFetch lấy /session trước). Bản cũ: .git/aiva-local-patches/before-wifi-exit/.
- PASS_TEST: test_secure_wifi_provisioning 13/13 (chạy JS thật bằng node). Bản firmware trước khi build: build-st7789-wifi-noenc/xiaozhi.before-wifi-exit.bin. Đã nạp app-only vào 0x20000 qua COM4 (người dùng duyệt), Hash verified; trước khi nạp verify-flash bản trên mạch khớp xiaozhi.before-wifi-exit.bin.
- PASS_HARDWARE (log serial): khởi động, nối Wi-Fi đã lưu, nối websocket AI, activating -> idle. NOT RUN: cấu hình lại Wi-Fi bằng trang web trên mạch (cần người dùng làm).

## AI Chat web báo lỗi đỏ (14/12 ~22:46-22:55, người dùng duyệt)
- Nguyên nhân (ai_server.log): local_chat_incomplete reason=token_limit; PC còn chặn chat chữ ở 256 token. Đợt sửa 13/12 chỉ có trên laptop.
- Sửa trên PC: runtime_config.py, local_chat.py, llama.py (text_chat_max_output_tokens=1024). Bản cũ: .git/aiva-local-patches/chat-token-20261214/ trên PC. Khởi động lại riêng AI_SERVER 22:53.
- PASS_INTEGRATION: câu "code cho tao một đoạn ngắn vòng lặp for" gửi /internal/pa08-chat (ID thử) trả HTTP 200, 327 output token, 9s. NOT RUN: bấm gửi trên trình duyệt; unit test.
- Phần còn lại của đợt 13/12 đã đưa sang PC lúc 23:39 (mục dưới).

## Tên Wi-Fi cạnh giờ trên màn hình chính (14/12, người dùng yêu cầu)
- Thanh trên của ST7789 (provisioning_display.h) thêm biểu tượng sóng + tên mạng bên phải giờ, chỉ khi ở màn hình chờ; mất mạng thì hiện "Mất Wi-Fi". Bản cũ: .git/aiva-local-patches/before-wifi-name/.
- PASS_TEST: build firmware exit 0 (xiaozhi.bin 3485936 bytes). Bản đang trên mạch: build-st7789-wifi-noenc/xiaozhi.before-wifi-name.bin. Đã nạp app-only 0x20000 qua COM4 (người dùng duyệt), Hash verified.
- PASS_HARDWARE (log serial): khởi động, activating -> idle, "AivaDisplay: Status bar Wi-Fi: Quangminh", không panic/lỗi trong 40 giây. Hình trên màn hình: chờ người dùng xem.

## Cấu hình Wi-Fi khác xong mạch vẫn vào mạng cũ (14/12, người dùng báo)
- Nguyên nhân (log serial): mạch đã lưu cả "Quangminh" (-49 dBm) và "Wann" (-66 dBm); wifi_station xếp theo sóng mạnh nhất, bỏ qua thứ tự đã lưu. Thêm: nhập lại mạng đã lưu không đưa lên đầu.
- Sửa: mạng lưu sau cùng / đặt mặc định được thử trước (wifi_station.cc), nhập lại thì lên đầu (ssid_manager.cc). Đổi hành vi: sóng chỉ còn phân định giữa các điểm phát cùng tên. Bản cũ: .git/aiva-local-patches/before-wifi-choice/.
- PASS_TEST: test_secure_wifi_provisioning 15/15 (2 test mới chỉ đọc mã nguồn, máy không có trình biên dịch C++ host); build exit 0. Bản đang trên mạch: build-st7789-wifi-noenc/xiaozhi.before-wifi-choice.bin. Đã nạp app-only 0x20000 qua COM4 (người dùng duyệt), Hash verified.
- PASS_HARDWARE (log serial): "Connect order: Wann, Quangminh", nối Wann (172.20.10.2), activating -> idle, thanh trên đặt "Wann". Đổi mạng lần nữa bằng trang web: NOT RUN (chờ người dùng).

## Đưa nốt đợt sửa chat 13/12 sang PC (14/12 ~23:00-23:40, người dùng yêu cầu)
- 7 file AI_SERVER/app (local_chat, schema, understanding, backend_schedule, tool_contracts, tool_registry, calendar_voice). Khác bản PC cũ đúng phần sửa 13/12; BE/frontend đã chạy bản mới từ trước.
- Lưu ý nghiệp vụ: mốc giờ truy vấn lịch đổi từ coi giờ địa phương là UTC sang đổi đúng Asia/Ho_Chi_Minh (dùng chung cho giọng nói).
- PASS_TEST (bản sao tạm trên PC, chạy từng file): trước 4436 pass/50 fail/8 error, sau 4438/48/8, không lỗi mới; 3 file test chat 14/14 pass khi chạy cùng nhau (PYTHONPATH gồm tests). test_lan_bootstrap.py quá 240s cả trước lẫn sau. Ba file test chat chỉ nằm trong bản sao, chưa chép vào tests trên PC.
- PASS_INTEGRATION một phần (delegation giả): 2 câu chat thường trả 200; câu hỏi lịch tới schedule.query và bị Backend từ chối (FORBIDDEN). NOT RUN: đọc lịch thật bằng tài khoản web, lịch bằng giọng sau lần sửa này.
- Bản cũ: .git/aiva-local-patches/webchat-20261214/ trên PC. AI_SERVER khởi động lại 23:39; gateway/llama/ngrok/MySQL giữ nguyên.

## Kiểm tra nhánh GitHub tichhopv9 (15/12, người dùng yêu cầu; chỉ xem, chưa gộp)
- Mới sau dc31289d: 1 commit adc23b47 (14/12 12:49). Đã git fetch (chỉ cập nhật origin/tichhopv9, không đổi file làm việc).
- AI_SERVER/BE/frontend có thay đổi (web chat stream + đọc lịch/kế hoạch/việc, trang Ghi nhớ, tách giờ thói quen); xiaozhi-esp32 không đổi.
- 11 file trùng với phần đang sửa dở. BE mới ghi cột personal_memories.habit_time_is_estimated: không có trong schema repo và không có trong aiva_iot (SHOW COLUMNS) -> phải xử lý trước khi chạy BE mới.

## Gộp adc23b47 (15/12, người dùng yêu cầu: giữ phần đã sửa, không xóa/sửa code đang có)
- Đã gộp BE + AI_SERVER vào thư mục laptop (3 chiều, base dc31289d). HEAD không đổi, không stage/commit. Chưa chép sang PC.
- Giữ bản đang có ở chỗ trùng: cấp quyền đọc lịch cho web chat, tự đính kèm ghi nhớ, mã lỗi web chat, giới hạn 1024 token chat chữ. Tool đọc mới chỉ chạy khi bật WEB_CHAT_AUTO_TOOLS/REQUIRED_TOOLS.
- Bỏ qua phần ghi cột habit_time_is_estimated (không có trong DB). Thêm xử lý khung lỗi giữa stream (ai.service) + 1 test.
- PASS_TEST: BE tsc exit 0; jest trước 847/19 fail -> sau 851/20 fail. AI_SERVER (thư mục tạm trên PC, đã xóa) trước 4606/32 fail/8 error -> sau 4610/34/8.
- 3 test mới của upstream fail do giữ cách cũ: live-chat "streams deltas..." (đòi không cấp delegation), test_web_streams_once_without_tools_even_with_legacy_delegation, test_llama_openai_compatible_sse_contract (đòi local-text 256 token).
- Frontend (15 file): người dùng duyệt, đã npm install (lock giống upstream) và chép. Bỏ import ApiError thừa.
- Frontend PASS_TEST: typecheck 0, build 0, lint 1 cảnh báo cũ; test 70/70 khi giả lập CSS (--require). `npm test` thường lỗi 2 file vì commit thêm CSS module mà tsx không đọc (không sửa cấu hình). e2e: NOT RUN. Trang 3100 trả 200.
- Bản sao: .git/aiva-local-patches/merge-adc23b47/.
- 15/12 01:01: khởi động lại BE (người dùng yêu cầu; tiến trình do phiên này bật). /health 200; truy vấn lịch sử hội thoại mới chạy được trên aiva_iot (chỉ đọc); frontend 200; AI /ready READY. NOT RUN: chat web có đăng nhập với BE mới.

## Chép AI_SERVER mới sang PC (15/12, người dùng yêu cầu)
- 01:08 chép 7 file app/ (hash khớp; bản cũ .git/aiva-local-patches/merge-adc23b47/pc-before.tgz), khởi động lại AI_SERVER.
- Chat web ngay sau đó trả invalid_stream; 01:10:36 PC treo và reboot (Kernel-Power 41, không dump, chưa rõ nguyên nhân; lúc đó có script thử gọi thẳng llama của phiên này).
- Sau reboot: b580_stack.py start (AI_SERVER không tự chạy), mở lại đường hầm SSH laptop->PC. PASS_INTEGRATION: /ready READY, chat web thường + stream 200, PC gọi BE /health 200. NOT RUN: mạch nối lại, giọng nói sau khi gộp.
- 01:26: 8081 đã trống (run_dev.py tự tắt), bật gateway V9 bằng b580_stack.py start. PASS_HARDWARE (log serial): mạch nối websocket, activating -> idle, heartbeat accepted. NOT RUN: lượt nói bằng giọng sau khi gộp. AIVA Control Center trên PC có thể bật lại run_dev.py chiếm 8081.

## Thử giọng sau gộp (15/12 01:56:49-01:57:18): không hợp lệ
- Chạy chồng lên lượt đo của phiên "Lỗi đỏ chat" (measure\robot.py, bắt đầu 01:56:00, cùng thiết bị giả và user 2). Kết quả bỏ, đã báo phiên đó. NOT RUN: chạy lại khi phiên đó đo xong.
- 27 file câu thử đợt 14/12 19:53 đã chép vào .git/aiva-local-patches/voice-cases-20261214/.

## Thử nói chuyện tự do kèm từ nghiệp vụ (15/12 02:42-04:08, người dùng yêu cầu, chỉ thử không sửa code)
- PASS_INTEGRATION một phần (giọng máy Piper, server đang chạy, user 2): 119 phiên, 295 câu, 0 lỗi phiên. Board giọng thật: NOT RUN.
- Tán gẫu + đang chờ xác nhận: 0 dòng DB bị ghi/xóa.
- FAIL tán gẫu: 42/137 lượt trả câu nghiệp vụ. 17 "Tôi nghe là ..." (Gemma gọi memory_create_proposal, validation loại, nhánh live_local.py:~2937 mở nháp; nhánh này không có ở HEAD), 9 "chưa đủ điều kiện ... ghi nhớ", 8 đọc danh sách ghi nhớ/tra cứu, 5 kẹt "Bản nháp vẫn được giữ".
- FAIL lệnh: câu dẫn đứng trước làm hỏng nhắc nhở (_STANDALONE chỉ nhận vài từ đệm; kiểm offline) và hỏi lịch; hạn công việc có "năm nay" -> None (kiểm offline _task_deadline); quên/xóa ghi nhớ chỉ đọc danh sách; "đừng lưu", "đổi ý rồi" không hủy; đuôi câu tán gẫu vào tên nhắc nhở.
- PASS: nhắc nhở nói thẳng hoặc giờ đứng trước; tạo lịch "7 đến 8 giờ tối mai" và có "năm nay"; lưu ghi nhớ; hỏi lịch nói thẳng.
- Hành vi sẵn có, không tính lỗi: ngày không kèm năm thì hỏi năm; lịch cần giờ kết thúc; trùng lịch cần đồng ý rõ.
- Gộp adc23b47: các file lỗi (calendar_voice, reminder_voice, live_local) không nằm trong đợt gộp.
- Dữ liệu thử còn lại của user 2 (chờ duyệt xóa): reminders 151-154, events 63-64, memories 15-16. Memory 13 là của phiên khác.
- Bộ câu và kết quả: .git/aiva-local-patches/voice-cases-20261215/. Script tạm trên PC: aiva-sim\free_busy.ps1, free_probe.py, f_*.txt.

## Sửa 6 lỗi nói chuyện tự do (15/12, người dùng duyệt "ok": sửa, chép sang PC, khởi động lại, xóa 8 dòng thử)
- Sửa: live_local.py, reminder_voice.py, calendar_voice.py, voice_memory.py, confirmation.py, AGENTS.md (bảng luồng), thêm ca vào tests/test_business_fixes_20261213.py. Bản cũ: .git/aiva-local-patches/before-freetalk-fix/.
- Đổi hành vi: (1) chỉ mở nháp ghi nhớ khi câu bảo nhớ/lưu; câu không có gì để nhớ/đổi không được đưa tool ghi nhớ; (2) câu tán gẫu thuần (>=5 từ, không ngày giờ/việc/câu hỏi) không được đưa tool nghiệp vụ; (3) bỏ câu dẫn trước lệnh nhắc đủ ý và trước câu hỏi lịch; đuôi câu không vào tên nhắc; (4) "năm nay" trong hạn công việc; (5) quên/xóa sở thích đi thẳng workflow ghi nhớ; (6) "đừng lưu/đừng tạo/đổi ý" là từ chối/hủy.
- PASS_TEST (bản sao tạm trên PC, đã xóa; bỏ test_lan_bootstrap): trước 63 fail/4573 pass/7 error, sau 63 fail/4621 pass/7 error, không lỗi mới.
- PASS_INTEGRATION một phần (giọng máy, server thật, user 2): nhắc nhở có câu dẫn, hỏi lịch có câu dẫn, hạn "năm nay", xóa ghi nhớ bằng giọng (id 15), "đổi ý rồi", "đừng lưu", tán gẫu thuần được trò chuyện. 0 dòng DB ghi ngoài ý muốn.
- Còn lại: câu tán gẫu có chữ kế hoạch/lịch/nhắc/đổi/thứ... vẫn thường bị đáp "Chưa tìm thấy thông tin đã ghi nhớ" hoặc đọc danh sách ghi nhớ (Gemma gọi memory_query). Máy đọc hay bị nghe sai ("Thôi khỏi" -> "Thuê khỏi", "nhắc" -> "nhắt"). Câu dẫn trước lệnh tạo/xóa lịch và công việc chưa xử lý. Board giọng thật: NOT RUN.
- 8 dòng thử của user 2 đã xóa khỏi aiva_iot (reminders 151-154, events 63-64, memories 15-16; transaction, đúng 8). Memory 13 không đụng.
- PC: file app khớp laptop; AI_SERVER + gateway đã khởi động lại nhiều lần, /ready READY, mạch/thiết bị heartbeat accepted 04:10 UTC.

## Sửa lập kế hoạch học bơi (15/12, người dùng duyệt "ok", theo báo cáo phiên "Lỗi đỏ chat")
- Nguyên nhân (tái hiện offline trên PC): khi Gemma không tự điền ngày bắt đầu/kết thúc, tool_registry.py gọi _pa08_window cho "từ ngày 1 tháng 4 đến ngày 14 tháng 4 năm 2027" và bị lỗi "năm nào" vì năm chỉ nói ở cuối (hở sẵn từ đợt 14/12, chỉ lộ khi Gemma bỏ trống ngày). Giờ thức dậy trong cùng câu ("mình thức dậy lúc 6 giờ sáng") bị đọc thành giờ bắt đầu; hạn chót do Gemma thêm làm khoảng hiển thị mất ngày cuối (đến 13/04); Gemma bịa số buổi/tuần làm bỏ cả kế hoạch; trả lời "Mình thức dậy lúc 6 giờ sáng và học buổi tối" chỉ nhận khi Gemma tự nêu trích dẫn giờ.
- Sửa: tool_registry.py (năm nói một lần, che giờ thức dậy/đi ngủ khi tìm khoảng ngày, giữ giờ đã nói làm trích dẫn thức dậy/đi ngủ, bỏ hạn chót trùng ngày kết thúc), live_local.py (bỏ riêng trường sessions_per_week bịa rồi hỏi tiếp; luật chặn bịa vẫn nguyên), AGENTS.md (bảng luồng), thêm 9 ca vào tests/test_business_fixes_20261213.py.
- PASS_TEST (bản sao tạm trên PC; bỏ test_lan_bootstrap): 63 fail/4630 pass/7 error, danh sách lỗi y hệt mốc trước (không lỗi mới).
- PASS_INTEGRATION một phần (giọng máy, server thật, user 2, 0 dòng DB đổi): tạo kế hoạch học bơi (năm nói một lần) 3/3 lần ra bản nháp "01/04/2027 đến 14/04/2027, 6 buổi, 45 phút", giờ thức dậy được nhận (2/3 lần; lần còn lại STT nghe "thước dậy"); câu không có năm vẫn hỏi lại năm. Board giọng thật: NOT RUN.
- Báo cáo "Đồng ý báo không có gì chờ xác nhận sau khi nghe sai chữ nữa": phiên kia đính chính lần 3 không lặp lại; chưa tái hiện, KHÔNG sửa.
- Dữ liệu thử của phiên kia ở user 2 còn: events 69, reminders 155, 173, 175 (chưa xóa, chờ người dùng duyệt).
- PC: tool_registry.py, live_local.py, tests đã chép; AI_SERVER + gateway khởi động lại, /ready READY. Bản sao tạm aiva-planfull trên PC cần xóa.

## Chạy lại 119 phiên + sửa tiếp (15/12 15:45-17:10, người dùng duyệt "chạy lại 119 phiên rồi sửa tiếp đi", sau đó "tạm dừng việc test")
- Chạy lại cases/cases2/cases3 bằng giọng máy, user 2: dừng theo yêu cầu ở 85/119 (xong 55 file 1, 30 phiên file 2; chưa chạy 34 phiên cuối file 2 và file 3). Kết quả: scratchpad/free/results.jsonl; bản cũ: .git/aiva-local-patches/voice-cases-20261215/results_before_rerun.jsonl.
- File 1 (55): PASS 19/REVIEW 10/FAIL 13/SUSPECT 13 (cũ 22/10/13/10). Đọc lời thoại: lỗi thật còn lại là tán gẫu có chữ nhắc/đổi/báo thức bị gọi memory_query ("Sở thích: …", "Chưa tìm thấy…"), "Được đó" không phải đồng ý, "tối nay" sau khoảng giờ mất ngày, câu dẫn trước lệnh tạo/xóa/đổi lịch; nhiều FAIL còn lại do STT nghe sai chữ hoặc dây chuyền (lệnh xóa khi lịch chưa tạo được).
- Sửa (đã chép sang PC, khởi động lại): live_local.py (ẩn memory_query khi câu không hỏi về ghi nhớ và không có từ đổi/sửa), confirmation.py ("được đó/được thôi/ok đó" = đồng ý; "không được đó", "được đó nhưng…" không), calendar_voice.py (_share_day_part: "7 giờ đến 8 giờ tối nay" = hôm nay), AGENTS.md, 11 ca mới trong tests/test_business_fixes_20261213.py.
- PASS_TEST: 63 fail/4651 pass/7 error, danh sách lỗi y hệt mốc. Chưa đo lại bằng giọng sau các sửa này.
- Chưa sửa: câu dẫn trước lệnh tạo/xóa/đổi lịch-việc; Gemma nói "mình sẽ ghi nhớ" khi không lưu (phiên c_5). Dữ liệu thử còn: phiên a_me1 thêm 1 dòng (chưa xóa), cộng events 69, reminders 155,173,175 của phiên kia.

## Sửa tiếp theo các phiên chiều 15/12 (người dùng: "sửa lại các phiên đã test hồi chiều trước, không cần test thêm")
- Từ 85 phiên đã chạy, sửa thêm (không chạy lại giọng): restore_session_word (stt.py): "30 phút nữa nhấp mình", "9 giờ nhớ nhất mình", "phút nữ nhắc" → nhắc/nữa; live_local.py: "đi ngủ/thức dậy" chỉ là sự thật cần nhớ khi kèm lúc/vào/khoảng (câu "tắt ti vi đi ngủ" không còn bị đáp "Hãy nhớ…"), "kế hoạch đời/cuộc đời" là đùa vui, không mở kế hoạch. Kèm 3 sửa trước (memory_query, "được đó", "tối nay" sau khoảng giờ) đã chép từ lượt trước.
- PASS_TEST: 63 fail/4657 pass/7 error, danh sách lỗi y hệt mốc. Chưa đo lại bằng giọng.
- Không sửa (nêu rõ): "Thêm việc học kiểm thử…" bị hỏi tên lịch (chưa rõ "việc" là công việc hay lịch); "Ngày mai là ngày gì đặc biệt không nhỉ" bị coi là tìm lịch; STT nghe "nhỉ"→"nghỉ"; câu dẫn trước lệnh tạo/xóa/đổi lịch-việc; Gemma nói "mình sẽ ghi nhớ" khi không lưu.
- Đường hầm SSH laptop->PC mở lại (ssh PID 18456, -L 8002, -R 3000) theo duyệt của người dùng. AI_SERVER/gateway trên PC từng tắt không rõ lý do ~17:20 (PC không reboot), đã chạy lại.

## Kiểm tra phiên thật user 4 và sửa (15/12 17:30-18:10, người dùng hỏi "phiên mới chạy đúng nghiệp vụ không, có cách không đọc số thứ tự")
- Phiên thật user 4 (board, source PA-04:robot-voice) 17:28-17:48: chào, gợi ý đi chơi, lưu sở thích "đi cà phê vào buổi sáng" (hỏi đồng ý, "Ok" -> đã lưu, memory 23 có thật), tạo kế hoạch (hỏi ngày/số buổi đúng, chưa lưu), tra thói quen (đúng). LỖI: "Sở thích của tôi là gì." đáp "Chưa tìm thấy..." dù đã lưu (tái hiện với user 2: câu hỏi nhớ chung chung ở chế độ native rơi sang Gemma gọi memory_query với tham số sai; khi đang có nháp thì lại đi đường đọc cố định nên đúng).
- Sửa: voice_memory.py is_broad_category_recall + live_local.py (câu hỏi sở thích/thói quen chung chung đi đường đọc cố định handle_voice_memory trước Gemma); without_list_numbers (bỏ số thứ tự khi đọc danh sách thành tiếng; giữ khi câu bắt người dùng chọn số; hàng đã lưu vẫn đánh số nên "số 2" vẫn dùng được); khôi phục khi Gemma tự thêm ngày kế hoạch không nghe (bỏ ngày bịa, hỏi tiếp; luật chặn bịa nguyên vẹn); tests +13 ca.
- PASS_TEST 63 fail/4670 pass/7 error, danh sách lỗi y mốc. PASS_INTEGRATION một phần (giọng máy user 2, 0 dòng DB đổi): hỏi sở thích câu đầu đọc đúng danh sách không số; tạo kế hoạch cà phê hỏi đúng ngày/số buổi. Danh sách công việc dài (33 mục) vẫn đọc số vì kèm câu chọn mục.
- PC: file khớp laptop, AI_SERVER+gateway khởi động lại, READY. Đường hầm SSH (PID 18456) còn mở. FE (cổng 3100) vẫn chạy bản build cũ từ 12/12, chưa khởi động lại (chờ duyệt).

## Phiên thật user 4 lỗi + câu trả lời nghiệp vụ tự nhiên (15/12 tối, người dùng: "chỉnh phần nghiệp vụ trả lời khéo như gemma")
- Lỗi phiên 11:10-11:25: "Mình hay quay 30 phút nữa nhắc mình uống nước" (lời dẫn không ngắt) bị Gemma đưa vào đổi giờ nhắc; "Nhắc vào lúc 7 giờ tối hôm nay" (trả lời câu hỏi ngày) mất tên việc; "Hê lô hai bà sở thích của tôi là gì" không đọc được. Sửa: reminder_voice.py (quét đuôi, standalone_for_turn), stt.py (lời chào), live_local.py (dùng standalone_for_turn).
- Mới: llm.py reword_verified_reply + reworded_keeps_facts; orchestrator DirectLLM và LLMRunner (terminal tool reply) gọi nó; live_local handled() đặt audio_context.reword_reply. Không đổi nghiệp vụ/xác nhận/thực thi: chỉ lời nói. Mặc định bật, tắt bằng AIVA_NATURAL_BUSINESS_REPLY=false. Thêm 1 lượt Gemma ~1-2 giây mỗi câu trả lời.
- test_orchestrator.py: test chẩn đoán PA01 đặt AIVA_NATURAL_BUSINESS_REPLY=false (vì khẳng định không có request LLM).
- PASS_TEST: bộ đầy đủ 63 fail/4697 pass/7 error, danh sách lỗi y mốc. PASS_INTEGRATION một phần: thử Gemma thật (llama 8001) trên bản copy tạm, 13 câu mẫu, không ghi DB; câu đề nghị sai thì tự giữ câu cũ. PC: 7 file đã chép và khớp, AI_SERVER CHƯA khởi động lại (chờ đồng ý).

## Gemma khéo léo + dùng lịch rồi mới lưu (15/12 tối, "ngày mai tao khá bận nhưng vẫn muốn tập thể dục")
- Luồng mới (live_local.py activity_wish / activity_wish_prompt / activity_wish_followup; calendar_voice.day_schedule_for_talk; orchestrator prompt_addendum): câu muốn làm việc vào một ngày đã gọi tên, chưa có giờ, không phải lệnh -> server đọc lịch ngày đó bằng đường schedule.query sẵn có, Gemma nói chuyện tự do (mọi tool tắt lượt đó) dựa đúng lịch đã xác minh, gợi ý khung giờ trống và hỏi giờ. Lượt sau user nói giờ (<=14 từ, không phủ định) -> ghép lời của chính user thành "Tạo lịch <việc> lúc <giờ> <ngày>" đi qua calendar_workflow.handle: bản nháp, xác nhận thật của user, rồi mới lưu/readback. Chỉ dùng lời user, một lần, 10 phút, đúng phiên.
- PASS_TEST: bộ đầy đủ 63 fail/4708 pass/7 error, danh sách lỗi y mốc. Gemma thật (probe, không DB) gợi ý đúng khung trống. PC: 8 file khớp laptop; AI_SERVER CHƯA khởi động lại (chờ đồng ý). Chưa thử cả luồng bằng giọng.
- Thử 5 câu ý định mơ hồ (giọng máy, user 2, DB aiva_iot thật, 15/12 tối), sửa tới khi đạt: n1 "Ngày kia tôi khá bận nhưng vẫn muốn đi bộ cho khỏe" -> event 76; n2 "Thứ bảy này mình định đi thăm bà ngoại" -> event 77; n3 "Chủ nhật tuần này tao muốn học đàn một chút" -> event 78; n4 "Ngày 22 tháng 12 mình cần đi mua đồ cho mẹ" -> event 79 (lần đầu FAIL vì ngày-tháng không năm bị hỏi năm, đã sửa); n5 "Tối nay tao sợ quên gọi cho mẹ" -> reminder 201. Mỗi ca: Gemma tự nói theo lịch thật, user chọn giờ, bản nháp, "Đồng ý", DB có dòng. Lần chạy đầu w1-w4 (events 72-75) lưu được nhưng lượt gợi ý của Gemma lỗi backend_identity_mismatch (nhét thông tin lịch vào system prompt vi phạm ràng buộc Backend): đã chuyển sang pending_context (VERIFIED_FACTS) và cho câu nói lại đi thẳng provider thô (reword_adapter), không qua BackendExecution. Dòng test còn lại trong DB: events 72-79 (user 2), reminder 201; chưa xóa (chờ đồng ý).
- PC: AI_SERVER + gateway đã khởi động lại 4 lần trong phiên này, bản hiện chạy khớp laptop; full suite 63 fail/4715 pass/7 error y mốc. Chưa thử bằng giọng thật trên board.
- Tham chiếu danh sách (15/12 tối): calendar_voice.list_reference_command + hook trong live_local (trước Gemma): "Xóa/Hủy/Dời/Đổi cái đầu tiên|thứ hai|số N|cuối cùng|đó" sau khi đọc lịch -> lệnh đầy đủ (tên + ngày của dòng đã đọc) đi thẳng calendar_workflow.handle (bản nháp, xác nhận thật, readback). Ca r1 (giọng máy, user 2): "Thứ bảy này mình có lịch gì." -> "Xóa cái đó đi." -> "Đồng ý." PASS, DB đổi 1 dòng (event 77 của tôi). Full suite 63 fail/4720 pass/7 error y mốc. Chưa làm: "kéo dài một tiếng" (vá bản nháp đang chờ).
- Trả lời giờ kết thúc cho bản nháp thiếu giờ kết thúc (15/12 tối): calendar_voice.end_time_answer ("Kéo dài một tiếng", "Trong 2 tiếng", "Tới 4 giờ", "Một tiếng rưỡi") -> "đến H giờ ... <buổi>", chặn trước tầng native trong live_local rồi đi calendar_workflow.handle. Giọng máy user 2: d2 "Tạo lịch đi cắt tóc ngày 29 tháng 12 lúc 3 giờ chiều" -> "Tới 4 giờ." -> "Đồng ý." -> event 80; d3 "Tạo lịch đi khám bệnh ngày 28 tháng 12 lúc 9 giờ sáng" -> "Kéo dài một tiếng." -> "Đồng ý." -> event 81. d1 ("đi nha sĩ") FAIL: server hỏi tên lịch dù đã nói, chưa tìm ra nguyên nhân (parser tách đúng title, lỗi ở đường native). Full suite 63 fail/4733 pass/7 error y mốc. Dòng test còn trong DB user 2: events 72-76,78-81, reminder 201.

## Sửa ca d1 "Tạo lịch đi nha sĩ..." bị hỏi tên + lượt "Kéo dài một tiếng" sập (15/12 khuya, "tiếp tục công việc")
- Tái hiện (giọng máy, server thật, user 2, bỏ lượt "Đồng ý", 0 dòng DB đổi): "Tạo lịch đi nha sĩ ngày 28 tháng 12 lúc 9 giờ sáng." -> "Bạn muốn đặt tên lịch là gì?". Parser tách đúng "đi nha sĩ"; khi Gemma không gửi title (vd chỉ query/period_text), bản nháp đầu trong _apply_calendar_patch chỉ lấy ngày giờ.
- Log PC 12:53:41 UTC: lượt "Kéo dài 1 tiếng" lỗi NameError (robot.transcript_handler_failed). Nguyên nhân: hook end_time_answer/list_reference_command gọi handled() trước khi turn_chain được gán.
- Sửa: calendar_voice.py (bản nháp đầu lấy tên parser từ chính lệnh tạo của user, cùng luật recover_unconfirmed_create; câu không có lệnh tạo vẫn hỏi tên), live_local.py (gán turn_chain/turn_reference trước các hook sớm), AGENTS.md (bảng luồng), test: +3 ca test_business_fixes_20261213.py, +1 ca test_calendar_supplement_time.py. Diff: .git/aiva-local-patches/d1-title-fix/.
- PASS_TEST (bản sao tạm trên PC, đã xóa; AI_SERVER_BACKEND_MODE=development-mock; bỏ test_lan_bootstrap): ca mới fail trước/pass sau; full 63 fail/4752 pass/7 error, không lỗi mới.
- PC lệch laptop: calendar_voice.py, live_local.py, stt.py, local_chat.py (và 3 file test) trên PC cũ hơn laptop (sửa am/pm, giờ kết thúc "23 giờ tối" chưa chép). CHƯA chép sang PC, CHƯA khởi động lại, chưa đo lại bằng giọng (chờ duyệt).
- Triển khai (người dùng duyệt "ok, chép sang PC và chạy lại d1"): chép calendar_voice.py, live_local.py, stt.py, local_chat.py + 3 file test sang PC, hash khớp laptop; bản PC cũ ở .git/aiva-local-patches/d1-title-fix/pc-before/ (test_web_chat_interpretation.py trước đó chưa có trên PC). AI_SERVER + gateway khởi động lại bằng b580_stack.py stop/start, /ready READY.
- PASS_INTEGRATION (giọng máy, server thật, user 2, aiva_iot): d1r: tên giữ đúng, "Kéo dài 1 tiếng" -> 9-10 giờ, không còn NameError; trùng event 81 nên "Đồng ý." trơn bị hỏi lại (luật đồng ý rõ khi trùng, không đổi), 0 dòng đổi. d1s: cùng câu + "Đồng ý lưu dù trùng." -> event 82 "đi nha sĩ" 2026-12-28 02:00-03:00 UTC (9-10 giờ +07), readback DB khớp. Board giọng thật: NOT RUN.
- Dòng test còn trong DB user 2: events 72-76, 78-82, reminder 201 (chưa xóa, chờ duyệt).

## Gemma nói tự nhiên + hiểu câu trả lời lại + nhắc kế hoạch chậm 30% (15/12 khuya, /goal của người dùng)
- Đo trước (Gemma thật trên PC, 109 câu nghiệp vụ thật từ các phiên trước, không ghi DB): 46/109 được nói lại; 33 câu Gemma chép nguyên văn; danh sách bị hiểu thành đề nghị/"đã ghi nhận" và còn "(active)", "trước 1440 phút".
- Sửa llm.py: lời dặn ba trạng thái (_reword_state: hỏi/đề nghị, thông tin tra cứu, đã xong), "không chép nguyên văn", cho phép số người dùng vừa nói, nhiều câu hỏi giữ đúng số câu hỏi, phủ định có "đã" không bị loại oan; vẫn chặn đổi số/bỏ việc/đổi hỏi thành đã làm. planning_voice.py: trạng thái kế hoạch tiếng Việt, "tiến độ N%"; reminder_voice.py: "trước 1 ngày" thay "trước 1440 phút". Đo sau: 67/109 được nói lại, chép nguyên văn còn 7; các câu còn giữ mẫu chủ yếu do Gemma bỏ mục/đổi nghĩa (bị chặn đúng).
- Giọng máy trên server đang chạy (user 2, 0 dòng DB đổi): nr4 sở thích, nr5 lịch ngày mai được nói tự nhiên. Hiểu câu trả lời lại hỏng 4 chỗ, đã sửa: "Chắc tầm một tiếng thôi" (calendar_voice _DURATION_ANSWER), "Thôi để sau đi" với bản nháp đang chờ (live_local, chỉ ở điểm dừng bản nháp), "Ngày mai nha" giữ giờ đã nói (reminder_voice standalone_for_turn; câu hỏi chỉ còn "ngày nào?" khi đã có giờ), "Kế hoạch của mình tiến độ sao rồi" đọc mọi kế hoạch (planning_voice).
- PA-12 nhắc chậm 30% (BE): deadline-warning.ts planBehind/planBehindTag/planBehindMessage, taskReviewNoticeSql + deadlineDeliverySql (chỉ giao khi kế hoạch active), warningDisplayMessage ẩn thẻ; repository getBehindPlans + syncBehindPlanAlerts trong sweepTaskAlerts (chạy không cần TASK_DAILY_COMPLETION_ENABLED, chưa đặt trong BE/.env nên PA-15 hiện không chạy). Quy tắc: (buổi lẽ ra đã xong đến 23:00 ngày buổi − buổi đã xong) ≥ 30% tổng buổi không hủy; một nhắc BOTH mỗi [PA-12:kếhoạch:sốbuổiđãxong]; tự hủy nhắc chưa giao khi bắt kịp hoặc kế hoạch không còn active.
- PASS_TEST: AI_SERVER full 63 fail/4786 pass/7 error (danh sách lỗi y mốc). BE build OK; jest 20 fail trong 11 file, y hệt khi trả 2 file BE về HEAD (lỗi có sẵn); 3 test PA-12 mới đạt. Chạy thử chỉ đọc getBehindPlans trên aiva_iot: user 2 có 3 kế hoạch [TEST PA] chậm (0/3, 0/4, 1/3), user 4 không có.
- CHƯA triển khai: chép AI_SERVER sang PC + khởi động lại bị chặn (cần người dùng cho phép); BE trên laptop cần khởi động lại để chạy PA-12 (tiến trình do người dùng chạy). Sau khi BE mới chạy, lần quét đầu sẽ ghi 3 nhắc PA-12 cho 3 kế hoạch thử của user 2 vào aiva_iot.
- Diff: .git/aiva-local-patches/natural-reply-pa12/. Bản sao tạm F:\codecapstone\aiva-rw và C:\Users\thmze\aiva-sim\probe_nr.py, reword_probe2.py còn trên PC.
- Triển khai (người dùng cho phép lệnh chép + khởi động lại, 15/12 23:57): 5 file app + 3 file test trên PC khớp hash; AI_SERVER và gateway chạy lại 23:57:40, READY. Giọng máy user 2, 0 dòng DB đổi: nv1 PASS (Gemma tự hỏi giờ kết thúc; "Chất tầm 1 tiếng thôi" -> 16-17 giờ; "Thôi để sau đi" -> đã hủy bản nháp); nv3 PASS (đọc tiến độ mọi kế hoạch, tiếng Việt); nv4, nv5 PASS (nói tự nhiên). nv2 FAIL: "nhắc mình gọi cho ba lúc 8 giờ tối" -> câu chung chung vì câu hỏi còn thiếu của standalone không được trả, lượt rơi sang Gemma.
- Sửa thêm (chỉ laptop + bản sao tạm): live_local trả thẳng câu hỏi còn thiếu của standalone_for_turn; reminder_voice nhận đuôi "nhạc" (STT của "nha"). Full suite 63 fail/4787 pass/7 error y mốc. CHƯA chép sang PC. PA-12 vẫn chờ người dùng khởi động lại BE.

### nv2 redeploy (2026-12-16)
- Copied live_local.py, reminder_voice.py, tests/test_business_fixes_20261213.py to PC (backup pc-before-2), hashes OK, AI_SERVER READY.
- Voice nv2b: asks day naturally; "Ngày mai nhạc" (STT) -> proposal 20h tomorrow; "Thôi khỏi nhá" cancels; 0 DB changes. PASS_INTEGRATION (no-write).
- PA-12 live still pending a Backend restart by the user.

### PA-12 live (2026-12-16)
- Backend rebuilt and restarted with user approval (new PID 7596, node dist/main).
- First sweep wrote reminders 202-204 for user 2 (plans 2:0/3, 3:0/4, 4:1/3) with WEB+VOICE deliveries.
- Idle simulated robot (aiva_notify_ack_v1) received 3 notify audios; VOICE deliveries 366/368/370 = delivered; STT of the audio reads the full Vietnamese PA-12 message. PASS_INTEGRATION (simulated device, not board E2E).
- WEB deliveries 365/367/369 still pending (shown on the website).

### Board tests + calendar not-found fix (2026-12-16)
- Board ST7789 (user 4) online; turn 00:40 OK but assistant message not saved (history.final_persist_failed). orchestrator.py now logs error_code/http_status/reason (deployed, backup pc-before-3). Turn 00:54 saved both messages.
- STT "lịch"->"luật" gave a templated not-found. calendar_voice._read_schedule: a name that matches nothing in a window of 7 days or less now answers the whole day ("Ngày mai bạn chưa có lịch nào." / "Mình không thấy lịch nào tên X. ..."); long-window not-found reworded naturally. 3 tests in test_business_fixes_20261213.py. Full suite 63 failed / 4790 passed / 7 errors (baseline). Deployed (backup pc-before-4), READY.

### Board create test (2026-12-16 01:15)
- Board created event 83 "học tiếng anh" 2026-12-17 07:00-08:00 local + reminder 205 (10 min before) after user confirmation; readback from DB. PASS device E2E.
- Second draft "đi ngủ 2:20 sáng": end answer "Vào lúc 3 giờ (sáng)" overwrote the start. Fix: _UNTIL_ANSWER accepts "vào (lúc)". Test in test_calendar_supplement_time.py; full suite 63 failed / 4793 passed / 7 errors. NOT yet deployed.

### Board "đi ngủ" fixes (2026-12-16 01:30)
- Event 84 + reminder 206 created on board (device E2E). Two bugs reproduced offline and fixed in calendar_voice._parse: minute of a clock ("2 giờ 26 phút") was read as a 26-minute duration; STT filler "ở hôm nay" blocked the title. Name answer "Là lịch/Tên là X" accepted when the title is missing. 2 tests in test_calendar_supplement_time.py; full suite 63 failed / 4795 passed / 7 errors (baseline). Deployed (backup pc-before-6), READY.

### Goal 6h run (start 2026-12-16 02:31, stop by 08:31)
- Batch g1 (66 cases, fillers in every case): 24 ran, then PC SSH port 22 timed out (ping OK) after g1c06 hung 600s.
- g1 findings: filler/STT-slip answers to collecting drafts rejected with templates ("Ví dụ nói", "Tên hoặc thông tin bổ sung chưa rõ"); "Tôi/Thơi hủy đi nhà" not cancelling.
- Fix written on laptop (not yet tested/deployed): calendar_voice.collecting_answer + _clean_answer (lead/tail fillers, dưới->rưỡi, sau giờ->sáu giờ), _UNTIL_ANSWER hedges/minutes, live_local hook uses collecting_answer, natural re-ask wording; confirmation CANCEL accepts tôi/mình lead. Tests added to test_calendar_supplement_time.py and test_business_fixes_20261213.py.

### Goal 6h run - end (16/12/2026 08:20)
- PC B580 SSH down from ~03:08 to 08:20 (ping ok, port 22 timeout). Batch g1 stopped at 24/66; no batch reached 90%.
- collecting_answer/_clean_answer, _UNTIL_ANSWER hedges, natural re-ask, toi/minh huy cancel: written on laptop, NOT tested, NOT deployed.
- Next: when PC is back, run new tests + full suite (baseline 63F/7E), deploy with backup pc-before-7, rerun g1.

### PC crash diagnosis + batch g2 (16/12/2026 11:40)
- 03:00 and 11:21 PC reboots (and 15/12 01:10): bugcheck 0x116 VIDEO_TDR_FAILURE; llama log 11:20 "device lost on Vulkan0". No pagefile; low virtual memory logged before the 01:10 and 03:00 crashes. Root cause behind the driver failure not proven.
- 11:02 deployed the g1 fixes (backup pc-before-7). Batch g2: 20/66 ran (17 complete, 3 ERROR), below 90%.
- Laptop only, NOT deployed: stt.py slips, end after midnight, title fillers, bare "toi huy di", clarification_request keeps the draft. PASS_TEST: 63 failed / 4840 passed / 7 errors, no new failures.
- PC stack is down after the reboot (only MySQL up); waiting for the user.

### Deploy after the crash (16/12/2026 11:39)
- User approved: copied stt.py, calendar_voice.py, live_local.py, confirmation.py + 2 test files to the PC (backup pc-before-8, byte-compared), started the stack, reopened the SSH tunnel. /ready READY, Backend reachable from the PC. New fixes are PASS_TEST only; no voice check yet. No batch resumed (GPU crash risk).

### Simulated voice after the crash (16/12/2026 11:41-12:05)
- Paced runner: one case at a time, 30 s rest, stops under 6 GB free commit (scratchpad free/paced.sh). llama-server private memory rose 8.9 -> 13.7 GB in the first case, then stayed flat for 8 cases.
- g3 (8 cases, user 2, 0 DB changes): 5 correct (a02,a03,a04,a07,a08); a01 took the whole command as the title; a05,a06 failed on STT ("giá giờ", "tháng người hai").
- Fixed and deployed ~12:00 (backup pc-before-9): whole-sentence title, hour said before its day (18-20h 26/12 ended on 5/1/2027), times kept while the name is asked, more STT slips, stop with nothing waiting. New tests fail on the old code (14) and pass now. Full suite 63 failed / 4856 passed / 7 errors, no new failures.

### PC connection lost again (16/12/2026 ~12:03)
- Lost during g4a05 although cases were paced (30 s rest) and 9.3 GB commit was free about a minute earlier. PC state not read yet (SSH and ping both fail). Simulation runner stopped; do not resume until the GPU crash is fixed.
- g4 on the new build (user 2, 0 DB changes): a01, a02 correct; a03 ("nhã"), a04 ("Gương tâm 9 giờ", "1 tiếng thời") failed on STT; a05, a06 not completed.
- Cause read at 13:09 (read-only): the PC crashed again with bugcheck 278 (0x116), reboot 12:03:34. llama (started 11:37:32) hung on a request around 12:01:56, logged `device lost on Vulkan0` at 12:02:07, then again on the next two requests; the PC bluescreened about one minute later. The 11:21 crash has the same order (first device lost 11:19:54, crash 11:20:39). No low-memory event this time.
- Driver still 32.0.101.8974, no pagefile, C: 6.2 GB free (a 5.7 GB dump sits in C:\Windows\LiveKernelReports).
- SSH did not return because the sshd service terminated at boot (event 7034) after both reboots. It listens only on 100.88.134.32, so it probably starts before Tailscale has that address (not proven).
- State at 13:09: llama, AI_SERVER, gateway and ngrok are down; MySQL is up. Nothing was started.

### PC crashed again after starting the stack (16/12/2026 13:39)
- The user asked to start AI_SERVER after changing the Arc driver. Before the start Windows still reported driver 32.0.101.8974 (driver package dated 18/08/2026), so no new version was installed. Pagefile is now on F: (32000 MB).
- Stack started 13:35:25 with TEMP/TMP on F:\AIVA-Control-Center\tmp; live code hashes equal the laptop (4 app files). llama failed to load after 51 s: `ErrorOutOfDeviceMemory` for a 128 MB Vulkan buffer, then exited. /ready stayed 503. No simulated case ran.
- The PC bluescreened (0x116) about 3 minutes later, reboot 13:39:09. STT is set to CPU and llama had already exited, so no AIVA process is known to have been using the GPU then.
- New suspect, not proven: `C:\LDPlayer\OSLink\bin\capture.exe` (starts with Windows) uses the GPU all the time. Its dedicated-memory counter grew from 22.9 to 25.6 GB in 6 s although the adapter total was 531 MB.
- The crash wrote C:\Windows\MEMORY.DMP (2.02 GB); C: has 2.4 GB free. User rule: on the PC only write to F:.
- State at 13:43: llama, AI_SERVER, gateway, ngrok and the laptop tunnel are down. Do not start them again until the driver version really changed and LDPlayer remote is closed.

### Stack running again (16/12/2026 13:48)
- The user decided to keep LDPlayer and driver 32.0.101.8974 and rely on the 32 GB pagefile (it was already active at the 13:39 crash). This replaces the "do not start" line above.
- Started 13:47:59: llama loaded in 26 s, /ready = READY, tunnel open, a non-simulated device (device_ref 4e074085...) connected at 13:49 with heartbeats accepted. At 13:51: no `device lost`, no AI error, GPU 9.4 GB used, C: 8.0 GB free.
- No simulated case has been run on this start; stability under voice load is not verified.

### Simulated batch g5 and hearing fixes (16/12/2026 13:54-14:07)
- The simulator now runs from F:\codecapstone\aiva-sim on the PC (nothing is written to C:), with a guard that stops llama on the first `device lost`. No crash and no `device lost` in this run.
- g5 (5 cases, user 2, 0 DB changes): 2/5 correct (a02 "đi ngủ lúc 2 giờ 26 phút sáng", a04). a01, a03, a05 failed on STT. The first a01 attempt got HTTP 403 (gateway ROUTE_UNAVAILABLE: the Backend call failed for a moment); g2a01 and g2a02 failed with the same 403 right after a restart.
- Fixed in `stt.py`: "tháng 10 hài" -> tháng 12, "10 sợ tôi" -> 10 giờ tối, "8 giờ giới tôi" -> 8 giờ rưỡi tối, "Đặc liệt" -> Đặt lịch. In `calendar_voice.py` `_ANSWER_LEAD` also drops "hưng" and "ta".
- PASS_TEST: 8 new tests fail on the old code and pass on the new; full suite 63 failed / 4867 passed / 15 skipped / 7 errors, no new failure. Deployed 14:06, hashes equal, previous files in `pc-before-10`. Not re-checked by voice yet.
- Voice re-check g6 (14:10-14:14, user 2, 0 DB changes, no crash, 26 min after llama started): 1/3 correct. a01 now complete. a05: "Ta lúc 7 giờ tối" now understood, but "8 giờ rưỡi tối" came back as "8 giờ giưỡi tôi". a03: "họp nhóm" heard as "học nhóm" and "hai tiếng" as "hay tiếm". The same sentence is misheard differently each run, so single-word rules do not converge.

## Lịch trình nháp + Nova từ d82cffd2 (16/12, người dùng duyệt gộp, chép sang B580 và bật cờ)
- AI_SERVER: api/local_chat.py, api/lan_robot.py, services/reminder_voice.py (chỉ lớp ReminderNotifyConsumer), tests/test_local_chat.py. Chưa gộp phần giọng nói, kế hoạch và llama.py của d82cffd2. Chưa commit.
- PASS_TEST (laptop, Python 3.14 tạm): file test liên quan trước 1241 pass/10 fail/12 error, sau 1245/10/12, không lỗi mới.
- 14:16 chép 3 file sang PC, chỉ khởi động lại AI_SERVER. Bản cũ: F:\codecapstone\tichhopv5\.git\aiva-local-patches\nova-itinerary-20261216\before.
- BE/.env thêm WEB_CHAT_REQUIRED_TOOLS=true, khởi động lại BE. Quay lại: chép bản before, bỏ dòng này, khởi động lại AI_SERVER và BE.
- PASS_GEMMA_RUNTIME (gọi thẳng AI_SERVER, user giả): chat thường, hỏi lại giờ, tạo nháp, sửa nháp. Thiết bị tự nối lại, reminder notify ready.
- NOT RUN: chat web đã đăng nhập, lưu thẻ nháp vào lịch, Nova trên robot thật, đọc lịch đã lưu qua chế độ required.

## Sửa chat web và deadlock nhắc nhở (16/12, người dùng duyệt)
- BE personal-assistant.repository.ts processDueWebReminders: chọn dòng bằng câu đọc không khóa rồi FOR UPDATE SKIP LOCKED, thay UPDATE quét cả bảng (nguyên nhân deadlock với sweepTaskAlerts, theo SHOW ENGINE INNODB STATUS). Thêm 1 test.
- AI_SERVER api/local_chat.py: hỏi giờ kết thúc khi chưa ai nêu; nhắn "xác nhận lưu" thì đưa lại thẻ nháp; đọc ngày thiếu năm và dùng lại ngày của thẻ. Frontend: chỉ hiện nút lưu khi câu trả lời có lịch trình, thêm chỉ dẫn trên thẻ.
- PASS_TEST: test_local_chat 17 pass, 2 fail cũ; frontend chat-errors + policy 13 pass, typecheck 0. PASS_GEMMA_RUNTIME: 7 câu, user giả. NOT RUN: e2e frontend, bấm trên trình duyệt đã đăng nhập.
- PC: bản cũ ở .git/aiva-local-patches/chat-draft-fixes-20261216/local_chat.before.py; chỉ khởi động lại AI_SERVER.

## N16R8 brought to the ST7789 feature set, flashed and registered (2026-12-16, user approved)
- Source (uncommitted): N16R8 reuses the ST7789 screens (provisioning_display.h), same BOOT behaviour, Wi-Fi PERFORMANCE,
  USB `wifi`/`status`/`tone`; new build entry ...-v9. Pins, ILI9341 setup and PCM16 speaker codec (16 kHz) unchanged.
  The 5 s red test frame was removed. Setup AP password is 12345678 in BOTH board files (they still had `xiaozhis`, which
  took priority over the wifi_manager default); the ST7789 board needs a rebuild and flash to get it.
- Build: xiaozhi-esp32/build-n16r8-wifi-noenc; sdkconfig derived from build-st7789-wifi-noenc (TLS speed comes from
  KEY_EXCHANGE_ECDHE_ECDSA=n, so the old esp-ml307 patch is not needed).
- Backup before flashing: C:\cap1\n16r8-build\backup-n16r8-20261216\flash-full.bin (16 MB). Wrote app 0x20000 and assets
  0x800000 only; flash verify PASS.
- DB: device 2 (uid 68:ee:8f:4c:b5:7c) paired to user 4 through the BE services, credential rotated and written over USB
  (copy in %LOCALAPPDATA%\aiva\n16r8-device.json, not in Git).
- PASS_HARDWARE: boot, Wi-Fi, OTA 200, /ws/robot session, idle, wake phrase registered, no brownout.
  NOT CONFIRMED: picture on the panel, audible speaker, voice turn, setup AP password on the device.
- Follow-up: the ported `tone` command wrote straight to the codec and blocked the speaker mutex once the audio power
  timer had switched TX off (board needed a reset). It now plays OGG_SUCCESS through AudioService; rebuilt and reflashed
  (app only). Retest: 3 sounds queued, board still answers `status`, state idle. The hung run left the board's saved volume at 100 (was 70).
