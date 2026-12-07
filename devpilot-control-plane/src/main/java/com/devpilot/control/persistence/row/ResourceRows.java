package com.devpilot.control.persistence.row;

import java.util.Map;

public final class ResourceRows {
    private ResourceRows() {}
    public record DocumentQuery(String tenantId, String projectId, int limit, int offset) {}
    public record DocumentRow(String filename, String contentHash, Integer sizeBytes) {
        public Map<String, Object> view() {
            return ProductRows.view("filename", filename, "content_hash", contentHash, "size_bytes", sizeBytes);
        }
    }
    public record JobRow(String jobId, String status, String action, String errorCode) {
        public Map<String, Object> view() {
            return ProductRows.view("job_id", jobId, "status", status, "action", action, "error_code", errorCode);
        }
    }
    public record ResourceCheck(String checkId, String tenantId, String projectId, String userId, String resultJson) {}
}
