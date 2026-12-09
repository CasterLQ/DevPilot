CREATE TABLE tenant (
  tenant_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
  enabled BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE app_user (
  tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  user_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  enabled BOOLEAN NOT NULL DEFAULT TRUE,
  PRIMARY KEY (tenant_id,user_id),
  FOREIGN KEY (tenant_id) REFERENCES tenant(tenant_id)
);
CREATE TABLE access_credential (
  credential_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
  tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  user_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  token_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL UNIQUE,
  enabled BOOLEAN NOT NULL DEFAULT TRUE,
  expires_at TIMESTAMP(6) NULL,
  FOREIGN KEY (tenant_id,user_id) REFERENCES app_user(tenant_id,user_id)
);
CREATE TABLE project (
  tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  enabled BOOLEAN NOT NULL DEFAULT TRUE,
  config_version BIGINT NOT NULL DEFAULT 1,
  repository_ref VARCHAR(128) COLLATE utf8mb4_bin NULL,
  knowledge_version VARCHAR(128) COLLATE utf8mb4_bin NULL,
  context_budget INT NOT NULL DEFAULT 12000,
  output_budget INT NOT NULL DEFAULT 2048,
  PRIMARY KEY (tenant_id,project_id),
  FOREIGN KEY (tenant_id) REFERENCES tenant(tenant_id),
  CHECK (config_version > 0 AND context_budget > 0 AND output_budget > 0)
);
CREATE TABLE project_membership (
  tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  user_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  role VARCHAR(16) NOT NULL,
  enabled BOOLEAN NOT NULL DEFAULT TRUE,
  auth_version BIGINT NOT NULL DEFAULT 1,
  PRIMARY KEY (tenant_id,project_id,user_id),
  FOREIGN KEY (tenant_id,project_id) REFERENCES project(tenant_id,project_id),
  FOREIGN KEY (tenant_id,user_id) REFERENCES app_user(tenant_id,user_id),
  CHECK (role IN ('READER','ANALYST','ADMIN'))
);
CREATE TABLE analysis_session (
  tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  session_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  user_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (tenant_id,session_id),
  UNIQUE (tenant_id,session_id,project_id,user_id),
  FOREIGN KEY (tenant_id,project_id) REFERENCES project(tenant_id,project_id),
  FOREIGN KEY (tenant_id,user_id) REFERENCES app_user(tenant_id,user_id)
);
CREATE TABLE analysis_task (
  task_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
  tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  requester_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  session_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  idempotency_key VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  payload_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  goal TEXT NOT NULL,
  lifecycle VARCHAR(32) NOT NULL DEFAULT 'QUEUED',
  outcome VARCHAR(32) NULL,
  task_completed BOOLEAN NOT NULL DEFAULT FALSE,
  execution_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  attempt_no BIGINT NOT NULL DEFAULT 1,
  generation BIGINT NOT NULL DEFAULT 1,
  receipt_json JSON NOT NULL,
  created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  UNIQUE (tenant_id,requester_id,project_id,idempotency_key),
  UNIQUE (tenant_id,project_id,task_id),
  INDEX task_listing (tenant_id,requester_id,created_at),
  FOREIGN KEY (tenant_id,session_id,project_id,requester_id)
    REFERENCES analysis_session(tenant_id,session_id,project_id,user_id),
  CHECK (attempt_no > 0 AND generation > 0),
  CHECK (lifecycle IN ('QUEUED','DISPATCHED','RUNNING','CANCEL_REQUESTED','SUCCEEDED','FAILED','CANCELLED')),
  CHECK (outcome IS NULL OR outcome IN ('completed','insufficient_evidence','needs_clarification','execution_error')),
  CHECK (task_completed = FALSE OR (lifecycle='SUCCEEDED' AND outcome='completed'))
);
CREATE TABLE task_attempt (
  execution_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
  tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  task_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  attempt_no BIGINT NOT NULL,
  generation BIGINT NOT NULL,
  state VARCHAR(16) NOT NULL DEFAULT 'CREATED',
  created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  UNIQUE (task_id,attempt_no),
  UNIQUE (tenant_id,project_id,task_id,execution_id),
  FOREIGN KEY (tenant_id,project_id,task_id) REFERENCES analysis_task(tenant_id,project_id,task_id)
);
CREATE TABLE execution_grant (
  grant_ref VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
  tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  task_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  execution_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  user_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
  generation BIGINT NOT NULL,
  auth_version BIGINT NOT NULL,
  expires_at TIMESTAMP(6) NOT NULL,
  revoked BOOLEAN NOT NULL DEFAULT FALSE,
  FOREIGN KEY (tenant_id,project_id,task_id,execution_id) REFERENCES task_attempt(tenant_id,project_id,task_id,execution_id),
  FOREIGN KEY (tenant_id,project_id,user_id) REFERENCES project_membership(tenant_id,project_id,user_id)
);
