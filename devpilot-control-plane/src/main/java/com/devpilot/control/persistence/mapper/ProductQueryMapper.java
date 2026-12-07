package com.devpilot.control.persistence.mapper;

import com.devpilot.control.persistence.row.ProductRows.*;
import java.util.List;
import org.apache.ibatis.annotations.Param;

public interface ProductQueryMapper {
    List<ProjectRow> listProjects(@Param("tenantId") String tenantId, @Param("userId") String userId);
    List<TaskRow> findTasks(TaskQuery query);
    int countTasks(TaskQuery query);
    String findVisibleSession(@Param("tenantId") String tenantId, @Param("projectId") String projectId,
        @Param("userId") String userId, @Param("sessionId") String sessionId);
    List<ConversationRow> findConversations(ConversationQuery query);
    int countConversations(ConversationQuery query);
    TaskTotals taskTotals(Scope scope);
    TaskDurations taskDurations(Scope scope);
    List<String> usageEvents(Scope scope);
}
