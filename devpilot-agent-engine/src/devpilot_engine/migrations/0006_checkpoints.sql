CREATE TABLE IF NOT EXISTS m7_step_checkpoint (
 checkpoint_id VARCHAR(128) PRIMARY KEY,
 execution_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 task_id VARCHAR(128) NOT NULL,
 tenant_id VARCHAR(128) NOT NULL,
 project_id VARCHAR(128) NOT NULL,
 user_id VARCHAR(128) NOT NULL,
 session_id VARCHAR(128) NOT NULL,
 step_name VARCHAR(64) NOT NULL,
 step_order INT NOT NULL,
 resume_key CHAR(64) NOT NULL,
 memory_fingerprint CHAR(64) NOT NULL,
 state_json LONGTEXT NOT NULL,
 created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 INDEX m7_cp_lookup(tenant_id,project_id,user_id,session_id,resume_key,step_order),
 INDEX m7_cp_exec(execution_id,step_order)
);
INSERT IGNORE INTO engine_schema_version VALUES (6);
