package com.devpilot.control.persistence.mapper;

import java.util.List;
import org.apache.ibatis.annotations.Param;
import com.devpilot.control.persistence.row.PersistenceRows.*;

public interface ResourceJobMapper {
    int insertDocument(@Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("filename") String filename, @Param("contentHash") String contentHash, @Param("sizeBytes") Number sizeBytes);
    int markInitialized(@Param("tenantId") String tenantId, @Param("projectId") String projectId);
    List<CredentialLockRow> lockCredential(@Param("tenantId") String tenantId, @Param("userId") String userId, @Param("credentialId") String credentialId);
    List<ResourceJobRow> findJobReplay(@Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("userId") String userId, @Param("idempotencyKey") String idempotencyKey);
    Integer countActiveJobs(@Param("tenantId") String tenantId, @Param("projectId") String projectId);
    Integer countDocument(@Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("filename") String filename);
    int blockKnowledge(@Param("tenantId") String tenantId, @Param("projectId") String projectId);
    int disableDocument(@Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("filename") String filename);
    int revokeProjectGrants(@Param("tenantId") String tenantId, @Param("projectId") String projectId);
    Integer countDocuments(@Param("tenantId") String tenantId, @Param("projectId") String projectId);
    List<DocumentRow> listDocuments(@Param("tenantId") String tenantId, @Param("projectId") String projectId);
    int insertJob(@Param("jobId") String jobId, @Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("userId") String userId, @Param("idempotencyKey") String idempotencyKey, @Param("requestHash") String requestHash, @Param("action") String action, @Param("baseVersion") Number baseVersion, @Param("targetVersion") Number targetVersion);
    int insertResourceOutbox(@Param("jobId") String jobId, @Param("payload") String payload);
    List<ResourceJobRow> findOwnedJob(@Param("jobId") String jobId, @Param("tenantId") String tenantId, @Param("userId") String userId);
    List<ResourceCommandRow> findAuthorizedResourceCommand(@Param("jobId") String jobId, @Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("userId") String userId);
    List<ResourceOutboxRow> claimableResourceJob();
    int claimResourceJob(@Param("claimToken") String claimToken, @Param("jobId") String jobId);
    List<ResourceClaimRow> lockResourceClaim(@Param("jobId") String jobId, @Param("claimToken") String claimToken);
    ProjectRow lockResourceProject(@Param("tenantId") String tenantId, @Param("projectId") String projectId);
    int publishDocument(@Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("filename") String filename, @Param("contentHash") String contentHash, @Param("sizeBytes") Number sizeBytes);
    int publishProject(@Param("configVersion") Number configVersion, @Param("knowledgeVersion") String knowledgeVersion, @Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("configVersion2") Number configVersion2);
    int succeedResourceJob(@Param("resultJson") String resultJson, @Param("jobId") String jobId);
    int completeResourceOutbox(@Param("jobId") String jobId);
    int runResourceJob(@Param("jobId") String jobId);
    int releaseResourceJob(@Param("jobId") String jobId, @Param("claimToken") String claimToken);
    int finishResourceClaim(@Param("jobId") String jobId, @Param("claimToken") String claimToken);
    int failResourceJob(@Param("errorCode") String errorCode, @Param("jobId") String jobId);
}
