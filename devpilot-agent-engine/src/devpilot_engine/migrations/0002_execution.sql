CREATE TABLE IF NOT EXISTS execution_job (
 execution_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
 tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 task_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 generation BIGINT NOT NULL,
 command_hash CHAR(64) NOT NULL,
 command_json JSON NOT NULL,
 state VARCHAR(16) NOT NULL DEFAULT 'ACCEPTED',
 worker_id VARCHAR(128) NULL,
 lease_epoch BIGINT NOT NULL DEFAULT 0,
 lease_until TIMESTAMP(6) NULL,
 sequence BIGINT NOT NULL DEFAULT 0,
 created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 INDEX job_ready(state,lease_until,created_at)
);
CREATE TABLE IF NOT EXISTS engine_inbox (message_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,payload_hash CHAR(64) NOT NULL);
CREATE TABLE IF NOT EXISTS engine_event (
 message_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
 execution_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 sequence BIGINT NOT NULL,
 wire MEDIUMBLOB NOT NULL,
 status VARCHAR(16) NOT NULL DEFAULT 'PENDING',
 claim_token CHAR(36) NULL,
 claim_until TIMESTAMP(6) NULL,
 available_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 attempts INT NOT NULL DEFAULT 0,
 UNIQUE(execution_id,sequence),
 INDEX event_pending(status,available_at,claim_until),
 FOREIGN KEY(execution_id) REFERENCES execution_job(execution_id)
);
CREATE TABLE IF NOT EXISTS engine_artifact (
 artifact_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
 execution_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 sha256 CHAR(64) NOT NULL,
 body MEDIUMBLOB NOT NULL,
 FOREIGN KEY(execution_id) REFERENCES execution_job(execution_id)
);
INSERT IGNORE INTO engine_schema_version VALUES (2);
