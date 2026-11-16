CREATE TABLE governed_action (
 action_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
 tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 requester_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 requester_credential_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 requester_auth_version BIGINT NOT NULL, config_version BIGINT NOT NULL,
 source_task_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 source_execution_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 source_report_hash CHAR(64) CHARACTER SET ascii NOT NULL,
 source_artifact_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 request_key VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 payload JSON NOT NULL, content_hash CHAR(64) CHARACTER SET ascii NOT NULL,
 expires_at TIMESTAMP(6) NOT NULL,
 state VARCHAR(32) NOT NULL DEFAULT 'PENDING_APPROVAL',
 reason_code VARCHAR(64) NULL, late_cancel BOOLEAN NOT NULL DEFAULT false,
 created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 updated_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
 UNIQUE(tenant_id,project_id,requester_id,request_key),
 INDEX governed_action_scope(tenant_id,project_id,created_at),
 FOREIGN KEY(tenant_id,project_id) REFERENCES project(tenant_id,project_id),
 FOREIGN KEY(source_execution_id) REFERENCES task_attempt(execution_id),
 CHECK(state IN ('PENDING_APPROVAL','APPROVED','DISPATCHING','UNKNOWN','SUCCEEDED','FAILED','REJECTED','REVOKED','EXPIRED','CANCELLED'))
);
CREATE TABLE approval_record (
 approval_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
 action_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL UNIQUE,
 version BIGINT NOT NULL DEFAULT 1,
 decision VARCHAR(16) NOT NULL DEFAULT 'PENDING',
 approver_id VARCHAR(128) COLLATE utf8mb4_bin NULL,
 approver_credential_id VARCHAR(128) COLLATE utf8mb4_bin NULL,
 approver_auth_version BIGINT NULL,
 decided_at TIMESTAMP(6) NULL,
 FOREIGN KEY(action_id) REFERENCES governed_action(action_id),
 CHECK(decision IN ('PENDING','APPROVED','REJECTED','REVOKED','EXPIRED','CONSUMED'))
);
CREATE TABLE operation_ledger (
 operation_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
 action_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL UNIQUE,
 state VARCHAR(16) NOT NULL DEFAULT 'PREPARED',
 permit_id CHAR(36) CHARACTER SET ascii NULL UNIQUE,
 consumed_at TIMESTAMP(6) NULL,
 dispatch_count INT NOT NULL DEFAULT 0,
 claim_token CHAR(36) NULL, claim_until TIMESTAMP(6) NULL,
 issue_number BIGINT NULL, issue_url VARCHAR(512) NULL,
 error_code VARCHAR(64) NULL,
 created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 updated_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
 FOREIGN KEY(action_id) REFERENCES governed_action(action_id),
 CHECK(state IN ('PREPARED','DISPATCHING','UNKNOWN','SUCCEEDED','FAILED')),
 CHECK(dispatch_count IN (0,1)),
 CHECK((dispatch_count=0 AND consumed_at IS NULL) OR (dispatch_count=1 AND consumed_at IS NOT NULL))
);
CREATE TABLE governance_audit (
 audit_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
 action_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 actor_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 event_type VARCHAR(64) NOT NULL,
 detail JSON NOT NULL,
 created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 FOREIGN KEY(action_id) REFERENCES governed_action(action_id),
 INDEX governance_audit_action(action_id,created_at)
);
