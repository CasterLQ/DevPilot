package com.devpilot.control.persistence.row;

import java.math.BigDecimal;
import java.sql.Timestamp;
import java.util.LinkedHashMap;
import java.util.Map;

public final class ProductRows {
    private ProductRows() {}

    // Explicit wire views preserve the existing snake_case keys and nullable columns.
    public static Map<String, Object> view(Object... entries) {
        Map<String, Object> result = new LinkedHashMap<>();
        for (int i = 0; i < entries.length; i += 2) result.put((String) entries[i], entries[i + 1]);
        return result;
    }

    public record Scope(String tenantId, String projectId, String userId) {}
    public record TaskQuery(String tenantId, String projectId, String userId,
            String lifecycle, String sessionId, int limit, int offset) {}
    public record ConversationQuery(String tenantId, String projectId, String userId, int limit, int offset) {}
    public record ProjectRow(String projectId, String role) {
        public Map<String, Object> view() { return ProductRows.view("project_id", projectId, "role", role); }
    }
    public record TaskRow(String taskId, String executionId, String sessionId, String goal,
            String lifecycle, String outcome, Boolean taskCompleted, Long attemptNo,
            Long generation, Timestamp createdAt, Timestamp updatedAt) {
        public Map<String, Object> view() {
            return ProductRows.view("task_id", taskId, "execution_id", executionId, "session_id", sessionId,
                "goal", goal, "lifecycle", lifecycle, "outcome", outcome, "task_completed", taskCompleted,
                "attempt_no", attemptNo, "generation", generation, "created_at", createdAt, "updated_at", updatedAt);
        }
    }
    public record ConversationRow(String sessionId, Timestamp createdAt, Long taskCount, Timestamp lastTaskAt) {
        public Map<String, Object> view() {
            return ProductRows.view("session_id", sessionId, "created_at", createdAt,
                "task_count", taskCount, "last_task_at", lastTaskAt);
        }
    }
    public record TaskTotals(Long tasks, BigDecimal completed, BigDecimal failed) {
        public Map<String, Object> view() { return ProductRows.view("tasks", tasks, "completed", completed, "failed", failed); }
    }
    public record TaskDurations(Long measuredTasks, BigDecimal averageTaskWallMs) {
        public Map<String, Object> view() { return ProductRows.view("measured_tasks", measuredTasks, "average_task_wall_ms", averageTaskWallMs); }
    }
}
