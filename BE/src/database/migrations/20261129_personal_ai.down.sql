-- OPERATOR ONLY, TEST DATABASE ONLY until separately approved.
-- Disable Personal AI first: rollback destroys consent/idempotency evidence.
-- Does not delete messages, conversations or personal_memories.
DROP TABLE personal_ai_message_receipts;
DROP TABLE personal_ai_memory_consent;
DROP TABLE personal_ai_receipts;
