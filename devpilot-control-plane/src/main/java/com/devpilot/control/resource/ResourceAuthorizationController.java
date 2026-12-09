package com.devpilot.control.resource;

import java.util.*;
import com.devpilot.control.project.AuthorizationService;
import com.devpilot.control.security.*;
import com.devpilot.control.persistence.mapper.ResourceJobMapper;
import com.devpilot.control.persistence.row.PersistenceRows.*;
import org.springframework.web.bind.annotation.*;

@RestController
public class ResourceAuthorizationController {
    private final ResourceJobMapper mapper;private final AuthorizationService auth;private final CredentialService credentials;
    public ResourceAuthorizationController(ResourceJobMapper mapper,AuthorizationService auth,CredentialService credentials) { this.mapper=mapper;this.auth=auth;this.credentials=credentials; }
    @PostMapping("/internal/v1/resources/authorize")
    Map<String,Boolean> authorize(@RequestBody Map<String,Object> scope) {
        Actor actor=new Actor(scope.get("tenant_id").toString(),scope.get("user_id").toString(),scope.get("credential_id").toString());
        credentials.requireActive(actor);
        var project=auth.project(actor,actor.tenantId(),scope.get("project_id").toString(),scope.get("permission").toString(),false);
        if(((Number)project.authVersion()).longValue()!=((Number)scope.get("auth_version")).longValue() ||
           ((Number)project.configVersion()).longValue()!=((Number)scope.get("config_version")).longValue()) throw new ApiException(403,"RESOURCE_AUTHORIZATION_CHANGED");
        if(scope.containsKey("job_id")) {
            var rows=mapper.findAuthorizedResourceCommand(java.util.Objects.toString(scope.get("job_id"),null),actor.tenantId(),java.util.Objects.toString(scope.get("project_id"),null),actor.userId());
            if(rows.size()!=1 || !ResourceInput.JSON.readTree(rows.getFirst().payload().toString()).equals(ResourceInput.JSON.valueToTree(scope))) throw new ApiException(403,"RESOURCE_JOB_NOT_AUTHORIZED");
        }
        return Map.of("authorized",true);
    }
}
