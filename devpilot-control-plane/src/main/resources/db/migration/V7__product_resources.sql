ALTER TABLE project ADD resources_initialized BOOLEAN NOT NULL DEFAULT false,
                    ADD knowledge_blocked BOOLEAN NOT NULL DEFAULT false;
CREATE TABLE knowledge_document (
 tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 filename VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 content_hash CHAR(64) CHARACTER SET ascii NOT NULL,
 size_bytes INT NOT NULL, enabled BOOLEAN NOT NULL DEFAULT true,
 PRIMARY KEY(tenant_id,project_id,filename),
 FOREIGN KEY(tenant_id,project_id) REFERENCES project(tenant_id,project_id)
);
CREATE TABLE resource_job (
 job_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
 tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 user_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 idempotency_key VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 request_hash CHAR(64) CHARACTER SET ascii NOT NULL,
 action VARCHAR(16) NOT NULL,
 status VARCHAR(16) NOT NULL DEFAULT 'PENDING',
 base_version BIGINT NOT NULL, target_version BIGINT NOT NULL,
 error_code VARCHAR(64) NULL, result_json JSON NULL,
 created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 updated_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
 UNIQUE(tenant_id,project_id,user_id,idempotency_key),
 INDEX resource_job_scope(tenant_id,project_id,status),
 FOREIGN KEY(tenant_id,project_id) REFERENCES project(tenant_id,project_id)
);
CREATE TABLE resource_outbox (
 job_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
 payload JSON NOT NULL, status VARCHAR(16) NOT NULL DEFAULT 'PENDING',
 claim_token CHAR(36) NULL, claim_until TIMESTAMP(6) NULL,
 available_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 attempts INT NOT NULL DEFAULT 0,
 INDEX resource_outbox_ready(status,available_at,claim_until),
 FOREIGN KEY(job_id) REFERENCES resource_job(job_id)
);
CREATE TABLE resource_check (
 check_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
 tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 user_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 result_json JSON NOT NULL,
 created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 INDEX resource_check_scope(tenant_id,project_id,user_id,created_at)
);
