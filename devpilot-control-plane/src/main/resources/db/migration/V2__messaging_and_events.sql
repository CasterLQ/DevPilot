CREATE TABLE outbox_event (
  message_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
  tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  task_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  exchange_name VARCHAR(96) CHARACTER SET ascii NOT NULL,
  routing_key VARCHAR(96) CHARACTER SET ascii NOT NULL,
  payload LONGBLOB NOT NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'PENDING',
  claim_token CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NULL,
  claim_until TIMESTAMP(6) NULL,
  attempts INT NOT NULL DEFAULT 0,
  available_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  sent_at TIMESTAMP(6) NULL,
  INDEX outbox_ready (status,available_at,claim_until),
  FOREIGN KEY (task_id) REFERENCES analysis_task(task_id),
  CHECK (status IN ('PENDING','CLAIMED','SENT'))
);
CREATE TABLE inbox_message (
  consumer_name VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  message_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  payload_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  received_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (consumer_name,message_id)
);
CREATE TABLE task_event (
  event_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
  tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  task_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  task_sequence BIGINT NOT NULL,
  event_type VARCHAR(96) CHARACTER SET ascii NOT NULL,
  payload JSON NOT NULL,
  created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  UNIQUE (task_id,task_sequence),
  FOREIGN KEY (tenant_id,project_id,task_id) REFERENCES analysis_task(tenant_id,project_id,task_id)
);
CREATE TABLE audit_event (
  audit_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
  tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  actor_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  action VARCHAR(64) CHARACTER SET ascii NOT NULL,
  task_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  INDEX audit_scope (tenant_id,task_id,created_at)
);
