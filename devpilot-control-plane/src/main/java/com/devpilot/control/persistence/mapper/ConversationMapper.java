package com.devpilot.control.persistence.mapper;

import org.apache.ibatis.annotations.Param;

public interface ConversationMapper {
    String lockCredential(@Param("tenantId") String tenantId, @Param("userId") String userId, @Param("credentialId") String credentialId);
    String lockOwnedSession(@Param("tenantId") String tenantId, @Param("projectId") String projectId,
        @Param("userId") String userId, @Param("sessionId") String sessionId);
    int markDeleted(@Param("tenantId") String tenantId, @Param("projectId") String projectId,
        @Param("userId") String userId, @Param("sessionId") String sessionId);
}
