package com.devpilot.control.persistence.mapper;

import java.util.List;
import org.apache.ibatis.annotations.Param;
import com.devpilot.control.persistence.row.PersistenceRows.*;

public interface ExecutionMapper {
    List<StreamCursorRow> findStreamCursor(@Param("eventId") String eventId, @Param("taskId") String taskId, @Param("tenantId") String tenantId);
    List<StreamEventRow> listStreamEvents(@Param("taskId") String taskId, @Param("tenantId") String tenantId, @Param("taskSequence") Number taskSequence);
    List<ExecutionCommandRow> findAuthorizedCommand(@Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("taskId") String taskId, @Param("executionId") String executionId, @Param("generation") Number generation, @Param("attemptNo") Number attemptNo, @Param("routingKey") String routingKey);
    Integer countActiveGrant(@Param("grantRef") String grantRef, @Param("executionId") String executionId, @Param("generation") Number generation, @Param("configVersion") Number configVersion);
    List<TaskBindingRow> findTaskBinding(@Param("executionId") String executionId);
    EventCoverageRow eventCoverage(@Param("executionId") String executionId);
    Long firstSequence(@Param("executionId") String executionId);
    Long lastContiguousSequence(@Param("executionId") String executionId);
    List<InboxRow> findInbox(@Param("messageId") String messageId);
    List<TaskStateRow> lockProjectionTask(@Param("taskId") String taskId, @Param("tenantId") String tenantId, @Param("projectId") String projectId);
    List<ExecutionEventRow> findExecutionEvent(@Param("executionId") String executionId, @Param("sequence") Number sequence);
    int insertInbox(@Param("messageId") String messageId, @Param("payloadHash") String payloadHash);
    AttemptEpochRow lockAttempt(@Param("executionId") String executionId);
    int insertExecutionEvent(@Param("executionId") String executionId, @Param("sequence") Number sequence, @Param("payload") String payload);
    int advanceLease(@Param("epoch") Number epoch, @Param("executionId") String executionId);
    int markDispatched(@Param("taskId") String taskId);
    int markAttemptAccepted(@Param("executionId") String executionId);
    int markRunning(@Param("taskId") String taskId);
    int markAttemptRunning(@Param("executionId") String executionId);
    int insertReport(@Param("executionId") String executionId, @Param("artifactRef") String artifactRef, @Param("body") byte[] body);
    int finishTask(@Param("lifecycle") String lifecycle, @Param("outcome") String outcome, @Param("taskCompleted") Boolean taskCompleted, @Param("taskId") String taskId);
    int finishAttempt(@Param("state") String state, @Param("executionId") String executionId);
    int insertTaskEvent(@Param("eventId") String eventId, @Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("taskId") String taskId, @Param("taskSequence") Number taskSequence, @Param("eventType") String eventType, @Param("payload") String payload);
    int advanceTaskSequence(@Param("eventSequence") Number eventSequence, @Param("taskId") String taskId);
    List<ExecutionEventRow> findGapEvents();
}
