CREATE TABLE quota_policy (
 tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL, scope_type VARCHAR(8) NOT NULL,
 project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL, token_limit BIGINT NOT NULL,
 PRIMARY KEY(tenant_id,scope_type,project_id), CHECK(token_limit>=0 AND token_limit<=1000000000000)
);
CREATE TABLE quota_bucket (
 tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL, scope_type VARCHAR(8) NOT NULL,
 project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL, quota_day DATE NOT NULL, used_tokens BIGINT NOT NULL DEFAULT 0,
 PRIMARY KEY(tenant_id,scope_type,project_id,quota_day), CHECK(used_tokens>=0)
);
CREATE TABLE quota_reservation (
 call_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
 tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 execution_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,generation BIGINT NOT NULL,lease_epoch BIGINT NOT NULL,
 worker_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,request_hash CHAR(64) NOT NULL,
 quota_day DATE NOT NULL,reserved_tokens BIGINT NOT NULL,state VARCHAR(16) NOT NULL DEFAULT 'RESERVED',
 actual_tokens BIGINT NULL,settlement_hash CHAR(64) NULL,
 created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 updated_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
 INDEX quota_scope(tenant_id,project_id,state),FOREIGN KEY(execution_id) REFERENCES task_attempt(execution_id),
 CHECK(state IN ('RESERVED','UNKNOWN','SETTLED'))
);
CREATE TABLE github_webhook_binding (
 installation_id BIGINT NOT NULL,repository_id BIGINT NOT NULL,
 repository_full_name VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 user_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,credential_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 enabled BOOLEAN NOT NULL DEFAULT true,
 PRIMARY KEY(installation_id,repository_id),FOREIGN KEY(tenant_id,project_id) REFERENCES project(tenant_id,project_id),
 FOREIGN KEY(credential_id) REFERENCES access_credential(credential_id)
);
CREATE TABLE github_webhook_delivery (
 delivery_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,request_hash CHAR(64) NOT NULL,
 event_name VARCHAR(64) NOT NULL,action_name VARCHAR(64) NOT NULL,
 status VARCHAR(16) NOT NULL DEFAULT 'RECEIVING',reason_code VARCHAR(64) NULL,
 tenant_id VARCHAR(128) COLLATE utf8mb4_bin NULL,project_id VARCHAR(128) COLLATE utf8mb4_bin NULL,
 task_id VARCHAR(128) COLLATE utf8mb4_bin NULL,
 created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 INDEX webhook_scope(tenant_id,project_id,created_at)
);
