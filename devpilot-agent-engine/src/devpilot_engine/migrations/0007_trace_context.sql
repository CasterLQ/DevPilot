CREATE TABLE IF NOT EXISTS engine_trace_context (
 execution_id VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY,
 traceparent VARCHAR(128) NOT NULL,
 updated_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
);
INSERT IGNORE INTO engine_schema_version VALUES (7);
