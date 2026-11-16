CREATE TABLE IF NOT EXISTS m3_memories (
 memory_id VARCHAR(255) PRIMARY KEY,memory JSON NOT NULL,input TEXT NULL,
 agent_id VARCHAR(255) NULL,team_id VARCHAR(255) NULL,user_id VARCHAR(255) NULL,
 topics JSON NULL,feedback TEXT NULL,created_at BIGINT NOT NULL,updated_at BIGINT NULL,
 INDEX memory_owner(user_id),INDEX memory_created(created_at)
);
CREATE TABLE IF NOT EXISTS m3_memory_stage (
 execution_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,memory_id VARCHAR(255) NOT NULL,
 owner_id VARCHAR(255) NOT NULL,base_version BIGINT NOT NULL,record_json JSON NOT NULL,
 deleted BOOLEAN NOT NULL DEFAULT false,PRIMARY KEY(execution_id,memory_id)
);
CREATE TABLE IF NOT EXISTS m3_context_snapshot (
 snapshot_id VARCHAR(128) PRIMARY KEY,execution_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,user_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,fingerprint CHAR(64) NOT NULL,bundle JSON NOT NULL
);
CREATE TABLE IF NOT EXISTS m3_model_call (
 call_id VARCHAR(128) PRIMARY KEY,execution_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 role VARCHAR(64) NOT NULL,provider VARCHAR(32) NOT NULL,status VARCHAR(16) NOT NULL DEFAULT 'ADMITTED',
 usage_json JSON NULL,created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),INDEX call_execution(execution_id)
);
CREATE TABLE IF NOT EXISTS m3_runtime (
 tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 config_version BIGINT NOT NULL,knowledge_version VARCHAR(128) NOT NULL,settings_json JSON NOT NULL,
 enabled BOOLEAN NOT NULL DEFAULT true,PRIMARY KEY(tenant_id,project_id,config_version)
);
CREATE TABLE IF NOT EXISTS m3_document (
 tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 source VARCHAR(255) NOT NULL,content_hash CHAR(64) NOT NULL,enabled BOOLEAN NOT NULL DEFAULT true,
 PRIMARY KEY(tenant_id,project_id,source)
);
CREATE TABLE IF NOT EXISTS m3_native_binding (
 execution_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,native_session_id VARCHAR(128) NOT NULL,
 native_user_id VARCHAR(128) NOT NULL,native_run_id VARCHAR(128) NOT NULL,
 verified BOOLEAN NOT NULL DEFAULT false,application_committed BOOLEAN NOT NULL DEFAULT false,
 reconciliation_state VARCHAR(32) NOT NULL DEFAULT 'PENDING'
);
ALTER TABLE engine_artifact MODIFY body LONGBLOB NOT NULL;
INSERT IGNORE INTO engine_schema_version VALUES (3);
