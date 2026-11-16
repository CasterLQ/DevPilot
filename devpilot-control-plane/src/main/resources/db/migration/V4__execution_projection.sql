ALTER TABLE analysis_task ADD event_sequence BIGINT NOT NULL DEFAULT 0;
ALTER TABLE task_attempt ADD lease_epoch BIGINT NOT NULL DEFAULT 0;
CREATE TABLE execution_event (
 execution_id VARCHAR(128) COLLATE utf8mb4_bin NOT NULL,
 sequence BIGINT NOT NULL,
 payload JSON NOT NULL,
 PRIMARY KEY(execution_id,sequence),
 FOREIGN KEY(execution_id) REFERENCES task_attempt(execution_id)
);
CREATE TABLE analysis_report (
 execution_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
 artifact_ref JSON NOT NULL,
 body MEDIUMBLOB NOT NULL,
 FOREIGN KEY(execution_id) REFERENCES task_attempt(execution_id)
);
