package com.devpilot.control.project;

import java.util.Map;
import com.devpilot.control.security.*;
import com.devpilot.control.persistence.mapper.AuthorizationMapper;
import com.devpilot.control.persistence.row.PersistenceRows.*;
import org.springframework.stereotype.Service;

@Service
public class AuthorizationService {
    private final AuthorizationMapper mapper;
    public AuthorizationService(AuthorizationMapper mapper) { this.mapper=mapper; }
    public void require(Actor actor,String tenantId,String projectId,String permission) {
        project(actor,tenantId,projectId,permission,false);
    }
    public ProjectAccessRow project(Actor actor,String tenantId,String projectId,String permission,boolean lock) {
        if (!actor.tenantId().equals(tenantId)) throw new ApiException(404,"NOT_FOUND");
        var rows=mapper.findProjectAccess(tenantId,projectId,actor.userId(),lock);
        if (rows.isEmpty()) throw new ApiException(404,"NOT_FOUND");
        var row=rows.getFirst();
        if (permission.equals("task:submit") && row.role().equals("READER")) throw new ApiException(403,"FORBIDDEN");
        if (java.util.Set.of("resource:write","mcp:check").contains(permission) && row.role().equals("READER")) throw new ApiException(403,"FORBIDDEN");
        if (permission.startsWith("governance:") && row.role().equals("READER")) throw new ApiException(403,"FORBIDDEN");
        if (permission.equals("governance:decide") && !row.role().equals("ADMIN")) throw new ApiException(403,"FORBIDDEN");
        if (permission.equals("ops:read") && !row.role().equals("ADMIN")) throw new ApiException(403,"FORBIDDEN");
        if (!java.util.Set.of("task:submit","task:read","resource:read","resource:write","mcp:check","governance:read","governance:propose","governance:decide","ops:read").contains(permission)) throw new ApiException(403,"FORBIDDEN");
        return row;
    }
}
