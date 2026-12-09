package com.devpilot.control.persistence.mapper;

import java.util.List;
import org.apache.ibatis.annotations.Param;
import com.devpilot.control.persistence.row.PersistenceRows.*;

public interface DiagnosticsMapper {
    List<TaskCountRow> taskCounts(@Param("tenantId") String tenantId, @Param("projectId") String projectId);
    List<OutboxCountRow> outboxCounts(@Param("tenantId") String tenantId, @Param("projectId") String projectId);
    List<WebhookCountRow> webhookCounts(@Param("tenantId") String tenantId, @Param("projectId") String projectId);
}
