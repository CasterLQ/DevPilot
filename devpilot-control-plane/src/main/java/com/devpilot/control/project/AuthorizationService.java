package com.devpilot.control.project;

import java.util.Map;
import com.devpilot.control.security.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

@Service
public class AuthorizationService {
    private final JdbcTemplate db;
    public AuthorizationService(JdbcTemplate db) { this.db=db; }
    public void require(Actor actor,String tenantId,String projectId,String permission) {
        project(actor,tenantId,projectId,permission,false);
    }
    public Map<String,Object> project(Actor actor,String tenantId,String projectId,String permission,boolean lock) {
        if (!actor.tenantId().equals(tenantId)) throw new ApiException(404,"NOT_FOUND");
        var rows=db.queryForList("""
            SELECT p.*,m.role,m.auth_version FROM project p JOIN project_membership m
              ON p.tenant_id=m.tenant_id AND p.project_id=m.project_id
            JOIN app_user u ON u.tenant_id=m.tenant_id AND u.user_id=m.user_id
            JOIN tenant t ON t.tenant_id=p.tenant_id
            WHERE p.tenant_id=? AND p.project_id=? AND m.user_id=?
              AND p.enabled AND m.enabled AND u.enabled AND t.enabled
            """+(lock?" FOR UPDATE":""),tenantId,projectId,actor.userId());
        if (rows.isEmpty()) throw new ApiException(404,"NOT_FOUND");
        var row=rows.getFirst();
        if (permission.equals("task:submit") && row.get("role").equals("READER")) throw new ApiException(403,"FORBIDDEN");
        if (java.util.Set.of("resource:write","mcp:check").contains(permission) && row.get("role").equals("READER")) throw new ApiException(403,"FORBIDDEN");
        if (permission.startsWith("governance:") && row.get("role").equals("READER")) throw new ApiException(403,"FORBIDDEN");
        if (permission.equals("governance:decide") && !row.get("role").equals("ADMIN")) throw new ApiException(403,"FORBIDDEN");
        if (permission.equals("ops:read") && !row.get("role").equals("ADMIN")) throw new ApiException(403,"FORBIDDEN");
        if (!java.util.Set.of("task:submit","task:read","resource:read","resource:write","mcp:check","governance:read","governance:propose","governance:decide","ops:read").contains(permission)) throw new ApiException(403,"FORBIDDEN");
        return row;
    }
}
