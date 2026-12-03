-- LOCAL TEST DATABASE ONLY. Operator approval required before aiva_iot.
-- Non-destructive sidecars; no existing message or memory is rewritten.
CREATE TABLE personal_ai_message_receipts (
  session_id BIGINT NOT NULL,
  role VARCHAR(16) NOT NULL,
  message_id BIGINT NULL,
  fingerprint CHAR(64) NULL,
  PRIMARY KEY(session_id, role)
);
CREATE TABLE personal_ai_receipts (
  device_id BIGINT NOT NULL,
  request_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  operation VARCHAR(20) NOT NULL,
  fingerprint CHAR(64) NOT NULL,
  result_json JSON NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY(device_id, request_id, operation)
);
CREATE TABLE personal_ai_memory_consent (
  memory_id BIGINT NOT NULL PRIMARY KEY,
  user_id BIGINT NOT NULL,
  consented_at DATETIME NOT NULL,
  expires_at DATETIME NULL,
  consent_revoked_at DATETIME NULL,
  deleted_at DATETIME NULL,
  INDEX personal_ai_memory_owner(user_id)
);
-- Rollback (operator only): DROP TABLE personal_ai_memory_consent;
-- DROP TABLE personal_ai_receipts;
-- Rollback removes consent/idempotency evidence: disable personal runtime first.
