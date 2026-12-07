package com.devpilot.control.resource;

import com.devpilot.control.persistence.mapper.ConversationMapper;
import com.devpilot.control.project.AuthorizationService;
import com.devpilot.control.security.*;
import java.util.Map;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class ConversationService {
    private final ConversationMapper mapper;
    private final AuthorizationService authorization;
    public ConversationService(ConversationMapper mapper, AuthorizationService authorization) { this.mapper = mapper; this.authorization = authorization; }
    @Transactional
    public Map<String, Object> delete(Actor actor, String sessionId, String projectId) {
        // Match task admission: credential -> project -> session, all through Mappers.
        if (mapper.lockCredential(actor.tenantId(), actor.userId(), actor.credentialId()) == null) throw new ApiException(401, "UNAUTHENTICATED");
        authorization.project(actor, actor.tenantId(), projectId, "task:read", true);
        if (mapper.lockOwnedSession(actor.tenantId(), projectId, actor.userId(), sessionId) == null) throw new ApiException(404, "NOT_FOUND");
        mapper.markDeleted(actor.tenantId(), projectId, actor.userId(), sessionId);
        return Map.of("deleted", true, "session_id", sessionId, "project_id", projectId);
    }
}
