CREATE TABLE IF NOT EXISTS m6_quota_call (
 call_id VARCHAR(128) PRIMARY KEY,execution_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 worker_id VARCHAR(128) NOT NULL,lease_epoch BIGINT NOT NULL,
 request_json JSON NOT NULL,reserve_state VARCHAR(24) NOT NULL DEFAULT 'NEW',
 settlement_json JSON NULL,settlement_state VARCHAR(16) NOT NULL DEFAULT 'PENDING',
 retry_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 INDEX quota_pending(settlement_state,retry_at),FOREIGN KEY(call_id) REFERENCES m3_model_call(call_id)
);
INSERT IGNORE INTO engine_schema_version VALUES (5);
