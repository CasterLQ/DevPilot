package com.devpilot.control.persistence.row;

import java.util.Map;
import com.fasterxml.jackson.annotation.JsonProperty;

/** Typed database projections. JSON views retain the published snake_case field names. */
public final class PersistenceRows {
    private PersistenceRows() {}
    public record ActionQuery(String tenantId, String projectId, String userId, boolean admin,
            boolean approvals, String sourceTaskId, String state, int limit, int offset) {}
    public record CommandPayloadRow(byte[] payload) {}
    public record StreamCursorRow(@JsonProperty("task_sequence") Long taskSequence) {
        public Map<String, Object> view() { return ProductRows.view("task_sequence", taskSequence); }
    }
    public record StreamEventRow(@JsonProperty("event_id") String eventId,
            @JsonProperty("task_sequence") Long taskSequence,
            @JsonProperty("payload") String payload) {
        public Map<String, Object> view() { return ProductRows.view("event_id", eventId, "task_sequence", taskSequence, "payload", payload); }
    }
    public record ExecutionCommandRow(@JsonProperty("lifecycle") String lifecycle,
            @JsonProperty("payload") byte[] payload) {
        public Map<String, Object> view() { return ProductRows.view("lifecycle", lifecycle, "payload", payload); }
    }
    public record TaskBindingRow(@JsonProperty("tenant_id") String tenantId,
            @JsonProperty("project_id") String projectId,
            @JsonProperty("task_id") String taskId,
            @JsonProperty("execution_id") String executionId,
            @JsonProperty("attempt_no") Long attemptNo,
            @JsonProperty("generation") Long generation) {
        public Map<String, Object> view() { return ProductRows.view("tenant_id", tenantId, "project_id", projectId, "task_id", taskId, "execution_id", executionId, "attempt_no", attemptNo, "generation", generation); }
    }
    public record EventCoverageRow(@JsonProperty("received") Long received,
            @JsonProperty("highest") Long highest) {
        public Map<String, Object> view() { return ProductRows.view("received", received, "highest", highest); }
    }
    public record InboxRow(@JsonProperty("payload_hash") String payloadHash) {
        public Map<String, Object> view() { return ProductRows.view("payload_hash", payloadHash); }
    }
    public record TaskStateRow(@JsonProperty("task_id") String taskId,
            @JsonProperty("tenant_id") String tenantId,
            @JsonProperty("project_id") String projectId,
            @JsonProperty("requester_id") String requesterId,
            @JsonProperty("session_id") String sessionId,
            @JsonProperty("idempotency_key") String idempotencyKey,
            @JsonProperty("payload_hash") String payloadHash,
            @JsonProperty("goal") String goal,
            @JsonProperty("lifecycle") String lifecycle,
            @JsonProperty("outcome") String outcome,
            @JsonProperty("task_completed") Boolean taskCompleted,
            @JsonProperty("execution_id") String executionId,
            @JsonProperty("attempt_no") Long attemptNo,
            @JsonProperty("generation") Long generation,
            @JsonProperty("receipt_json") String receiptJson,
            @JsonProperty("created_at") java.sql.Timestamp createdAt,
            @JsonProperty("updated_at") java.sql.Timestamp updatedAt,
            @JsonProperty("event_sequence") Long eventSequence) {
        public Map<String, Object> view() { return ProductRows.view("task_id", taskId, "tenant_id", tenantId, "project_id", projectId, "requester_id", requesterId, "session_id", sessionId, "idempotency_key", idempotencyKey, "payload_hash", payloadHash, "goal", goal, "lifecycle", lifecycle, "outcome", outcome, "task_completed", taskCompleted, "execution_id", executionId, "attempt_no", attemptNo, "generation", generation, "receipt_json", receiptJson, "created_at", createdAt, "updated_at", updatedAt, "event_sequence", eventSequence); }
    }
    public record ExecutionEventRow(@JsonProperty("payload") String payload) {
        public Map<String, Object> view() { return ProductRows.view("payload", payload); }
    }
    public record AttemptEpochRow(@JsonProperty("lease_epoch") Long leaseEpoch) {
        public Map<String, Object> view() { return ProductRows.view("lease_epoch", leaseEpoch); }
    }
    public record ActionIdRow(@JsonProperty("action_id") String actionId) {
        public Map<String, Object> view() { return ProductRows.view("action_id", actionId); }
    }
    public record CredentialLockRow(@JsonProperty("credential_id") String credentialId) {
        public Map<String, Object> view() { return ProductRows.view("credential_id", credentialId); }
    }
    public record GovernedActionRow(@JsonProperty("action_id") String actionId,
            @JsonProperty("tenant_id") String tenantId,
            @JsonProperty("project_id") String projectId,
            @JsonProperty("requester_id") String requesterId,
            @JsonProperty("requester_credential_id") String requesterCredentialId,
            @JsonProperty("requester_auth_version") Long requesterAuthVersion,
            @JsonProperty("config_version") Long configVersion,
            @JsonProperty("source_task_id") String sourceTaskId,
            @JsonProperty("source_execution_id") String sourceExecutionId,
            @JsonProperty("source_report_hash") String sourceReportHash,
            @JsonProperty("source_artifact_id") String sourceArtifactId,
            @JsonProperty("request_key") String requestKey,
            @JsonProperty("payload") String payload,
            @JsonProperty("content_hash") String contentHash,
            @JsonProperty("expires_at") java.sql.Timestamp expiresAt,
            @JsonProperty("state") String state,
            @JsonProperty("reason_code") String reasonCode,
            @JsonProperty("late_cancel") Boolean lateCancel,
            @JsonProperty("created_at") java.sql.Timestamp createdAt,
            @JsonProperty("updated_at") java.sql.Timestamp updatedAt,
            @JsonProperty("expired") Boolean expired) {
        public Map<String, Object> view() { return ProductRows.view("action_id", actionId, "tenant_id", tenantId, "project_id", projectId, "requester_id", requesterId, "requester_credential_id", requesterCredentialId, "requester_auth_version", requesterAuthVersion, "config_version", configVersion, "source_task_id", sourceTaskId, "source_execution_id", sourceExecutionId, "source_report_hash", sourceReportHash, "source_artifact_id", sourceArtifactId, "request_key", requestKey, "payload", payload, "content_hash", contentHash, "expires_at", expiresAt, "state", state, "reason_code", reasonCode, "late_cancel", lateCancel, "created_at", createdAt, "updated_at", updatedAt, "expired", expired); }
    }
    public record ApprovalRow(@JsonProperty("approval_id") String approvalId,
            @JsonProperty("action_id") String actionId,
            @JsonProperty("version") Long version,
            @JsonProperty("decision") String decision,
            @JsonProperty("approver_id") String approverId,
            @JsonProperty("approver_credential_id") String approverCredentialId,
            @JsonProperty("approver_auth_version") Long approverAuthVersion,
            @JsonProperty("decided_at") java.sql.Timestamp decidedAt,
            @JsonProperty("approved_hash") String approvedHash) {
        public Map<String, Object> view() { return ProductRows.view("approval_id", approvalId, "action_id", actionId, "version", version, "decision", decision, "approver_id", approverId, "approver_credential_id", approverCredentialId, "approver_auth_version", approverAuthVersion, "decided_at", decidedAt, "approved_hash", approvedHash); }
    }
    public record OperationRow(@JsonProperty("operation_id") String operationId,
            @JsonProperty("action_id") String actionId,
            @JsonProperty("state") String state,
            @JsonProperty("permit_id") String permitId,
            @JsonProperty("consumed_at") java.sql.Timestamp consumedAt,
            @JsonProperty("dispatch_count") Integer dispatchCount,
            @JsonProperty("claim_token") String claimToken,
            @JsonProperty("claim_until") java.sql.Timestamp claimUntil,
            @JsonProperty("issue_number") Long issueNumber,
            @JsonProperty("issue_url") String issueUrl,
            @JsonProperty("error_code") String errorCode,
            @JsonProperty("created_at") java.sql.Timestamp createdAt,
            @JsonProperty("updated_at") java.sql.Timestamp updatedAt) {
        public Map<String, Object> view() { return ProductRows.view("operation_id", operationId, "action_id", actionId, "state", state, "permit_id", permitId, "consumed_at", consumedAt, "dispatch_count", dispatchCount, "claim_token", claimToken, "claim_until", claimUntil, "issue_number", issueNumber, "issue_url", issueUrl, "error_code", errorCode, "created_at", createdAt, "updated_at", updatedAt); }
    }
    public record SourceReportRow(@JsonProperty("body") byte[] body,
            @JsonProperty("artifact_ref") String artifactRef) {
        public Map<String, Object> view() { return ProductRows.view("body", body, "artifact_ref", artifactRef); }
    }
    public record SourceProjectRow(@JsonProperty("project_id") String projectId) {
        public Map<String, Object> view() { return ProductRows.view("project_id", projectId); }
    }
    public record ProposalReplayRow(@JsonProperty("action_id") String actionId,
            @JsonProperty("source_task_id") String sourceTaskId) {
        public Map<String, Object> view() { return ProductRows.view("action_id", actionId, "source_task_id", sourceTaskId); }
    }
    public record GovernanceAuditRow(@JsonProperty("audit_id") String auditId,
            @JsonProperty("actor_id") String actorId,
            @JsonProperty("event_type") String eventType,
            @JsonProperty("detail") String detail,
            @JsonProperty("created_at") java.sql.Timestamp createdAt) {
        public Map<String, Object> view() { return ProductRows.view("audit_id", auditId, "actor_id", actorId, "event_type", eventType, "detail", detail, "created_at", createdAt); }
    }
    public record OutboxMessageRow(@JsonProperty("message_id") String messageId,
            @JsonProperty("exchange_name") String exchangeName,
            @JsonProperty("routing_key") String routingKey,
            @JsonProperty("payload") byte[] payload) {
        public Map<String, Object> view() { return ProductRows.view("message_id", messageId, "exchange_name", exchangeName, "routing_key", routingKey, "payload", payload); }
    }
    public record TaskCountRow(@JsonProperty("lifecycle") String lifecycle,
            @JsonProperty("count") Long count) {
        public Map<String, Object> view() { return ProductRows.view("lifecycle", lifecycle, "count", count); }
    }
    public record OutboxCountRow(@JsonProperty("status") String status,
            @JsonProperty("count") Long count,
            @JsonProperty("maximum_attempts") Integer maximumAttempts) {
        public Map<String, Object> view() { return ProductRows.view("status", status, "count", count, "maximum_attempts", maximumAttempts); }
    }
    public record WebhookCountRow(@JsonProperty("status") String status,
            @JsonProperty("count") Long count) {
        public Map<String, Object> view() { return ProductRows.view("status", status, "count", count); }
    }
    public record ProjectAccessRow(@JsonProperty("tenant_id") String tenantId,
            @JsonProperty("project_id") String projectId,
            @JsonProperty("enabled") Boolean enabled,
            @JsonProperty("config_version") Long configVersion,
            @JsonProperty("repository_ref") String repositoryRef,
            @JsonProperty("knowledge_version") String knowledgeVersion,
            @JsonProperty("context_budget") Integer contextBudget,
            @JsonProperty("output_budget") Integer outputBudget,
            @JsonProperty("resources_initialized") Boolean resourcesInitialized,
            @JsonProperty("knowledge_blocked") Boolean knowledgeBlocked,
            @JsonProperty("role") String role,
            @JsonProperty("auth_version") Long authVersion) {
        public Map<String, Object> view() { return ProductRows.view("tenant_id", tenantId, "project_id", projectId, "enabled", enabled, "config_version", configVersion, "repository_ref", repositoryRef, "knowledge_version", knowledgeVersion, "context_budget", contextBudget, "output_budget", outputBudget, "resources_initialized", resourcesInitialized, "knowledge_blocked", knowledgeBlocked, "role", role, "auth_version", authVersion); }
    }
    public record QuotaPolicyRow(@JsonProperty("token_limit") Long tokenLimit) {
        public Map<String, Object> view() { return ProductRows.view("token_limit", tokenLimit); }
    }
    public record QuotaBucketRow(@JsonProperty("used_tokens") Long usedTokens) {
        public Map<String, Object> view() { return ProductRows.view("used_tokens", usedTokens); }
    }
    public record QuotaReservationRow(@JsonProperty("call_id") String callId,
            @JsonProperty("tenant_id") String tenantId,
            @JsonProperty("project_id") String projectId,
            @JsonProperty("execution_id") String executionId,
            @JsonProperty("generation") Long generation,
            @JsonProperty("lease_epoch") Long leaseEpoch,
            @JsonProperty("worker_id") String workerId,
            @JsonProperty("request_hash") String requestHash,
            @JsonProperty("quota_day") java.sql.Date quotaDay,
            @JsonProperty("reserved_tokens") Long reservedTokens,
            @JsonProperty("state") String state,
            @JsonProperty("actual_tokens") Long actualTokens,
            @JsonProperty("settlement_hash") String settlementHash,
            @JsonProperty("created_at") java.sql.Timestamp createdAt,
            @JsonProperty("updated_at") java.sql.Timestamp updatedAt) {
        public Map<String, Object> view() { return ProductRows.view("call_id", callId, "tenant_id", tenantId, "project_id", projectId, "execution_id", executionId, "generation", generation, "lease_epoch", leaseEpoch, "worker_id", workerId, "request_hash", requestHash, "quota_day", quotaDay, "reserved_tokens", reservedTokens, "state", state, "actual_tokens", actualTokens, "settlement_hash", settlementHash, "created_at", createdAt, "updated_at", updatedAt); }
    }
    public record ReservationCountRow(@JsonProperty("state") String state,
            @JsonProperty("count") Long count) {
        public Map<String, Object> view() { return ProductRows.view("state", state, "count", count); }
    }
    public record ResourceJobRow(@JsonProperty("job_id") String jobId,
            @JsonProperty("tenant_id") String tenantId,
            @JsonProperty("project_id") String projectId,
            @JsonProperty("user_id") String userId,
            @JsonProperty("idempotency_key") String idempotencyKey,
            @JsonProperty("request_hash") String requestHash,
            @JsonProperty("action") String action,
            @JsonProperty("status") String status,
            @JsonProperty("base_version") Long baseVersion,
            @JsonProperty("target_version") Long targetVersion,
            @JsonProperty("error_code") String errorCode,
            @JsonProperty("result_json") String resultJson,
            @JsonProperty("created_at") java.sql.Timestamp createdAt,
            @JsonProperty("updated_at") java.sql.Timestamp updatedAt) {
        public Map<String, Object> view() { return ProductRows.view("job_id", jobId, "tenant_id", tenantId, "project_id", projectId, "user_id", userId, "idempotency_key", idempotencyKey, "request_hash", requestHash, "action", action, "status", status, "base_version", baseVersion, "target_version", targetVersion, "error_code", errorCode, "result_json", resultJson, "created_at", createdAt, "updated_at", updatedAt); }
    }
    public record DocumentRow(@JsonProperty("filename") String filename,
            @JsonProperty("content_hash") String contentHash,
            @JsonProperty("size_bytes") Integer sizeBytes) {
        public Map<String, Object> view() { return ProductRows.view("filename", filename, "content_hash", contentHash, "size_bytes", sizeBytes); }
    }
    public record ResourceCommandRow(@JsonProperty("payload") String payload) {
        public Map<String, Object> view() { return ProductRows.view("payload", payload); }
    }
    public record ResourceOutboxRow(@JsonProperty("job_id") String jobId,
            @JsonProperty("payload") String payload,
            @JsonProperty("status") String status,
            @JsonProperty("claim_token") String claimToken,
            @JsonProperty("claim_until") java.sql.Timestamp claimUntil,
            @JsonProperty("available_at") java.sql.Timestamp availableAt,
            @JsonProperty("attempts") Integer attempts) {
        public Map<String, Object> view() { return ProductRows.view("job_id", jobId, "payload", payload, "status", status, "claim_token", claimToken, "claim_until", claimUntil, "available_at", availableAt, "attempts", attempts); }
    }
    public record ResourceClaimRow(@JsonProperty("job_id") String jobId) {
        public Map<String, Object> view() { return ProductRows.view("job_id", jobId); }
    }
    public record ProjectRow(@JsonProperty("tenant_id") String tenantId,
            @JsonProperty("project_id") String projectId,
            @JsonProperty("enabled") Boolean enabled,
            @JsonProperty("config_version") Long configVersion,
            @JsonProperty("repository_ref") String repositoryRef,
            @JsonProperty("knowledge_version") String knowledgeVersion,
            @JsonProperty("context_budget") Integer contextBudget,
            @JsonProperty("output_budget") Integer outputBudget,
            @JsonProperty("resources_initialized") Boolean resourcesInitialized,
            @JsonProperty("knowledge_blocked") Boolean knowledgeBlocked) {
        public Map<String, Object> view() { return ProductRows.view("tenant_id", tenantId, "project_id", projectId, "enabled", enabled, "config_version", configVersion, "repository_ref", repositoryRef, "knowledge_version", knowledgeVersion, "context_budget", contextBudget, "output_budget", outputBudget, "resources_initialized", resourcesInitialized, "knowledge_blocked", knowledgeBlocked); }
    }
    public record CredentialRow(@JsonProperty("tenant_id") String tenantId,
            @JsonProperty("user_id") String userId,
            @JsonProperty("credential_id") String credentialId) {
        public Map<String, Object> view() { return ProductRows.view("tenant_id", tenantId, "user_id", userId, "credential_id", credentialId); }
    }
    public record TaskReplayRow(@JsonProperty("payload_hash") String payloadHash,
            @JsonProperty("receipt_json") String receiptJson) {
        public Map<String, Object> view() { return ProductRows.view("payload_hash", payloadHash, "receipt_json", receiptJson); }
    }
    public record SessionLockRow(@JsonProperty("session_id") String sessionId) {
        public Map<String, Object> view() { return ProductRows.view("session_id", sessionId); }
    }
    public record ReportReferenceRow(@JsonProperty("artifact_ref") String artifactRef) {
        public Map<String, Object> view() { return ProductRows.view("artifact_ref", artifactRef); }
    }
    public record ReportBodyRow(@JsonProperty("body") byte[] body) {
        public Map<String, Object> view() { return ProductRows.view("body", body); }
    }
    public record WebhookDeliveryRow(@JsonProperty("delivery_id") String deliveryId,
            @JsonProperty("request_hash") String requestHash,
            @JsonProperty("event_name") String eventName,
            @JsonProperty("action_name") String actionName,
            @JsonProperty("status") String status,
            @JsonProperty("reason_code") String reasonCode,
            @JsonProperty("tenant_id") String tenantId,
            @JsonProperty("project_id") String projectId,
            @JsonProperty("task_id") String taskId,
            @JsonProperty("created_at") java.sql.Timestamp createdAt) {
        public Map<String, Object> view() { return ProductRows.view("delivery_id", deliveryId, "request_hash", requestHash, "event_name", eventName, "action_name", actionName, "status", status, "reason_code", reasonCode, "tenant_id", tenantId, "project_id", projectId, "task_id", taskId, "created_at", createdAt); }
    }
    public record WebhookBindingRow(@JsonProperty("installation_id") Long installationId,
            @JsonProperty("repository_id") Long repositoryId,
            @JsonProperty("repository_full_name") String repositoryFullName,
            @JsonProperty("tenant_id") String tenantId,
            @JsonProperty("project_id") String projectId,
            @JsonProperty("user_id") String userId,
            @JsonProperty("credential_id") String credentialId,
            @JsonProperty("enabled") Boolean enabled) {
        public Map<String, Object> view() { return ProductRows.view("installation_id", installationId, "repository_id", repositoryId, "repository_full_name", repositoryFullName, "tenant_id", tenantId, "project_id", projectId, "user_id", userId, "credential_id", credentialId, "enabled", enabled); }
    }
    public record RepositoryConfigurationRow(@JsonProperty("project_id") String projectId,
            @JsonProperty("repository_ref") String repositoryRef) {
        public Map<String, Object> view() { return ProductRows.view("project_id", projectId, "repository_ref", repositoryRef); }
    }
}
