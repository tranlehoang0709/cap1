# 31L.39

- Official cap1/tichhopv9. No business, schema, audio/model edits; no commit/push.
- Chat readiness now obtains authenticated BE /ai/chat-capability; LOCAL uses NONE, cloud SYSTEM requires existing policy and credential checks. Default web selection prefers the available LOCAL runtime; explicit provider override still validated. No USER credential promoted.
- Robot QuotaLLMAdapter carries conversationId on authenticated session. Final runner/workflow response is recorded by orchestrator, not raw native arguments. Storage limit 16000 chars aligns with existing message TEXT, no model/token changes.
- Backend message dedup is transactional per ai_session+role using existing audit_logs mapping. Conflicting replay rejected. Completed replay verifies that session's records. No historical rows migrated.
- Web allocates its conversation before first inference, so first and later turns use web_conv_ID consistently. Existing owner/device/channel validation retained.
- Fixture runner marks new conversations as fixture; old data left unchanged.
- SQL API fixture: conversation477, ai_sessions477/478, messages675–678: user/assistant/user/assistant. Duplicate assistant POST did not add messages. Altered replay409, wrong owner403. API+MySQL integration only, not real Gemma/Website/device E2E.
- Tests: AI existing48 PASS, new/affected Gemini group12 PASS; BE existing61 PASS plus SYSTEM capability1 PASS; final persistence7 PASS. FE policy10 PASS and typecheck PASS. BE build PASS. Counts overlap; do not sum as distinct cases.
- BE3000, FE3100, AI8002 reloaded. Gemma8001 and Gateway8081 were stopped and started through unchanged run.bat. AI ready/auth/voice READY. Fresh physical handshake pending user confirmation.
- Next: physical Xiaozhi and authenticated Website acceptance; inspect capture and SQL without synthetic business mutations.
