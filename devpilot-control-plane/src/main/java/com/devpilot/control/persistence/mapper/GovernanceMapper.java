package com.devpilot.control.persistence.mapper;

import java.util.List;
import org.apache.ibatis.annotations.Param;
import com.devpilot.control.persistence.row.PersistenceRows.*;

public interface GovernanceMapper {
    int countActions(ActionQuery query);
    List<ActionIdRow> listActions(ActionQuery query);
    List<ActionIdRow> eligibleActions(@Param("repositories") java.util.Collection<String> repositories);
    int decideApproval(@Param("decision") String decision, @Param("approverId") String approverId, @Param("approverCredentialId") String approverCredentialId, @Param("approverAuthVersion") Number approverAuthVersion, @Param("approvedHash") String approvedHash, @Param("actionId") String actionId);
    int setActionState(@Param("state") String state, @Param("actionId") String actionId);
    List<ActionIdRow> findApprovalAction(@Param("approvalId") String approvalId, @Param("tenantId") String tenantId);
    int revokeApproval(@Param("actionId") String actionId);
    int revokeAction(@Param("actionId") String actionId);
    List<CredentialLockRow> lockCredential(@Param("credentialId") String credentialId, @Param("tenantId") String tenantId, @Param("userId") String userId);
    List<GovernedActionRow> findAction(@Param("actionId") String actionId, @Param("lock") boolean lock);
    ApprovalRow findApproval(@Param("actionId") String actionId, @Param("lock") boolean lock);
    OperationRow findOperation(@Param("actionId") String actionId, @Param("lock") boolean lock);
    List<TaskStateRow> findSourceTask(@Param("taskId") String taskId, @Param("tenantId") String tenantId, @Param("requesterId") String requesterId, @Param("projectId") String projectId, @Param("lock") boolean lock);
    List<SourceReportRow> findSourceReport(@Param("executionId") String executionId, @Param("lock") boolean lock);
    CommandPayloadRow originalCommand(@Param("taskId") String taskId);
    Integer countRevokedGrant(@Param("executionId") String executionId);
    List<ExecutionEventRow> sourceToolEvents(@Param("executionId") String executionId);
    int insertGovernanceAudit(@Param("auditId") String auditId, @Param("actionId") String actionId, @Param("actorId") String actorId, @Param("eventType") String eventType, @Param("detail") String detail);
    Boolean claimActive(@Param("actionId") String actionId);
    int consumePermit(@Param("permitId") String permitId, @Param("claimToken") String claimToken, @Param("claimSeconds") Number claimSeconds, @Param("actionId") String actionId, @Param("actionId2") String actionId2);
    Boolean actionExpired(@Param("actionId") String actionId);
    int consumeApproval(@Param("actionId") String actionId);
    int markActionDispatching(@Param("actionId") String actionId);
    int claimReconciliation(@Param("claimToken") String claimToken, @Param("claimSeconds") Number claimSeconds, @Param("actionId") String actionId);
    int markActionUnknown(@Param("actionId") String actionId);
    int finishOperation(@Param("state") String state, @Param("issueNumber") Number issueNumber, @Param("issueUrl") String issueUrl, @Param("errorCode") String errorCode, @Param("actionId") String actionId);
    int finishAction(@Param("state") String state, @Param("reasonCode") String reasonCode, @Param("actionId") String actionId);
    int invalidateApproval(@Param("decision") String decision, @Param("actionId") String actionId);
    int markLateCancel(@Param("actionId") String actionId);
    List<SourceProjectRow> findSourceProject(@Param("taskId") String taskId, @Param("tenantId") String tenantId, @Param("requesterId") String requesterId);
    List<ProposalReplayRow> findProposalReplay(@Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("requesterId") String requesterId, @Param("requestKey") String requestKey);
    int insertAction(@Param("actionId") String actionId, @Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("requesterId") String requesterId, @Param("requesterCredentialId") String requesterCredentialId, @Param("requesterAuthVersion") Number requesterAuthVersion, @Param("configVersion") Number configVersion, @Param("sourceTaskId") String sourceTaskId, @Param("sourceExecutionId") String sourceExecutionId, @Param("sourceReportHash") String sourceReportHash, @Param("sourceArtifactId") String sourceArtifactId, @Param("requestKey") String requestKey, @Param("payload") String payload, @Param("contentHash") String contentHash, @Param("expiresAt") java.sql.Timestamp expiresAt);
    int insertApproval(@Param("approvalId") String approvalId, @Param("actionId") String actionId);
    int insertOperation(@Param("operationId") String operationId, @Param("actionId") String actionId);
    List<GovernanceAuditRow> listAudit(@Param("actionId") String actionId, @Param("limit") Number limit, @Param("offset") Number offset);
    Integer countAudit(@Param("actionId") String actionId);
}
