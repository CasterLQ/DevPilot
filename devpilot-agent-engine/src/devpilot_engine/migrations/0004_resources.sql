CREATE TABLE IF NOT EXISTS m4_resource_job (
 job_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
 command_hash CHAR(64) NOT NULL, command_json JSON NOT NULL,
 status VARCHAR(16) NOT NULL DEFAULT 'ACCEPTED',
 result_json JSON NULL, error_code VARCHAR(64) NULL,
 created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
);
CREATE TABLE IF NOT EXISTS m4_document_blob (
 tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 filename VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 content_hash CHAR(64) NOT NULL, content MEDIUMTEXT NOT NULL,
 PRIMARY KEY(tenant_id,project_id,filename,content_hash)
);
CREATE TABLE IF NOT EXISTS m4_document_version (
 tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 config_version BIGINT NOT NULL, filename VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 content_hash CHAR(64) NOT NULL,
 PRIMARY KEY(tenant_id,project_id,config_version,filename)
);
CREATE TABLE IF NOT EXISTS m4_memory_request (
 tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 user_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 request_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 request_hash CHAR(64) NOT NULL, response_json JSON NOT NULL,
 PRIMARY KEY(tenant_id,user_id,project_id,request_id)
);
CREATE TABLE IF NOT EXISTS m4_tool_call (
 event_id VARCHAR(128) PRIMARY KEY,execution_id VARCHAR(128) NOT NULL,
 tenant_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,project_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 user_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,task_id VARCHAR(128) NOT NULL,
 stage VARCHAR(128) NOT NULL,tool VARCHAR(128) NOT NULL,status VARCHAR(16) NOT NULL,
 duration_ms BIGINT NOT NULL,created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 INDEX m4_tool_scope(tenant_id,project_id,user_id,created_at)
);
INSERT IGNORE INTO engine_schema_version VALUES (4);
