package com.devpilot.control.resource;

import java.util.*;
import com.devpilot.control.project.AuthorizationService;
import com.devpilot.control.security.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;

@RestController
public class ResourceAuthorizationController {
    private final JdbcTemplate db;private final AuthorizationService auth;private final CredentialService credentials;
    public ResourceAuthorizationController(JdbcTemplate db,AuthorizationService auth,CredentialService credentials) { this.db=db;this.auth=auth;this.credentials=credentials; }
    @PostMapping("/internal/v1/resources/authorize")
    Map<String,Boolean> authorize(@RequestBody Map<String,Object> scope) {
        Actor actor=new Actor(scope.get("tenant_id").toString(),scope.get("user_id").toString(),scope.get("credential_id").toString());
        credentials.requireActive(actor);
        var project=auth.project(actor,actor.tenantId(),scope.get("project_id").toString(),scope.get("permission").toString(),false);
        if(((Number)project.get("auth_version")).longValue()!=((Number)scope.get("auth_version")).longValue() ||
           ((Number)project.get("config_version")).longValue()!=((Number)scope.get("config_version")).longValue()) throw new ApiException(403,"RESOURCE_AUTHORIZATION_CHANGED");
        if(scope.containsKey("job_id")) {
            var rows=db.queryForList("SELECT o.payload FROM resource_job j JOIN resource_outbox o ON o.job_id=j.job_id WHERE j.job_id=? AND j.tenant_id=? AND j.project_id=? AND j.user_id=? AND j.status IN ('PENDING','RUNNING')",
                scope.get("job_id"),actor.tenantId(),scope.get("project_id"),actor.userId());
            if(rows.size()!=1 || !ResourceInput.JSON.readTree(rows.getFirst().get("payload").toString()).equals(ResourceInput.JSON.valueToTree(scope))) throw new ApiException(403,"RESOURCE_JOB_NOT_AUTHORIZED");
        }
        return Map.of("authorized",true);
    }
}
