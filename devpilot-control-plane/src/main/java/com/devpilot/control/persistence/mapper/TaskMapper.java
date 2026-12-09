package com.devpilot.control.persistence.mapper;

import java.util.List;
import org.apache.ibatis.annotations.Param;
import com.devpilot.control.persistence.row.PersistenceRows.*;

public interface TaskMapper {
    List<CredentialLockRow> lockCredential(@Param("credentialId") String credentialId, @Param("tenantId") String tenantId, @Param("userId") String userId);
    List<TaskReplayRow> findTaskReplay(@Param("tenantId") String tenantId, @Param("requesterId") String requesterId, @Param("projectId") String projectId, @Param("idempotencyKey") String idempotencyKey);
    int insertSession(@Param("tenantId") String tenantId, @Param("sessionId") String sessionId, @Param("projectId") String projectId, @Param("userId") String userId);
    List<SessionLockRow> lockVisibleSession(@Param("tenantId") String tenantId, @Param("sessionId") String sessionId, @Param("projectId") String projectId, @Param("userId") String userId);
    int insertTask(@Param("taskId") String taskId, @Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("requesterId") String requesterId, @Param("sessionId") String sessionId, @Param("idempotencyKey") String idempotencyKey, @Param("payloadHash") String payloadHash, @Param("goal") String goal, @Param("executionId") String executionId, @Param("receiptJson") String receiptJson);
    int insertAttempt(@Param("executionId") String executionId, @Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("taskId") String taskId);
    int insertGrant(@Param("grantRef") String grantRef, @Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("taskId") String taskId, @Param("executionId") String executionId, @Param("userId") String userId, @Param("authVersion") Number authVersion, @Param("expiresAt") java.sql.Timestamp expiresAt);
    int insertCommand(@Param("messageId") String messageId, @Param("tenantId") String tenantId, @Param("taskId") String taskId, @Param("exchangeName") String exchangeName, @Param("routingKey") String routingKey, @Param("payload") byte[] payload);
    int insertTaskAudit(@Param("auditId") String auditId, @Param("tenantId") String tenantId, @Param("actorId") String actorId, @Param("taskId") String taskId);
    String receipt(@Param("taskId") String taskId);
    List<TaskStateRow> findOwnedTask(@Param("tenantId") String tenantId, @Param("requesterId") String requesterId, @Param("taskId") String taskId);
    EventCoverageRow eventCoverage(@Param("executionId") String executionId);
    List<ReportReferenceRow> reportReference(@Param("executionId") String executionId);
    List<TaskStateRow> lockOwnedTask(@Param("taskId") String taskId, @Param("tenantId") String tenantId, @Param("requesterId") String requesterId);
    int requestCancellation(@Param("taskId") String taskId);
    int revokeExecution(@Param("executionId") String executionId);
    CommandPayloadRow originalCommand(@Param("taskId") String taskId);
    List<ReportBodyRow> reportBody(@Param("taskId") String taskId, @Param("tenantId") String tenantId);
}
