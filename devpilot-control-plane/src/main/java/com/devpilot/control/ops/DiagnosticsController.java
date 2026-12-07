package com.devpilot.control.ops;

import java.util.*;
import com.devpilot.control.resource.ResourceEngineClient;
import com.devpilot.control.project.AuthorizationService;
import com.devpilot.control.quota.QuotaService;
import com.devpilot.control.security.*;
import com.devpilot.control.persistence.mapper.DiagnosticsMapper;
import com.devpilot.control.persistence.row.PersistenceRows.*;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

@RestController
public class DiagnosticsController {
    final AuthorizationService auth;final DiagnosticsMapper mapper;final ResourceEngineClient engine;final QuotaService quota;
    public DiagnosticsController(AuthorizationService auth,DiagnosticsMapper mapper,ResourceEngineClient engine,QuotaService quota){this.auth=auth;this.mapper=mapper;this.engine=engine;this.quota=quota;}
    @GetMapping("/api/v1/ops/diagnostics") Map<String,Object> get(@AuthenticationPrincipal Actor actor,@RequestParam("project_id")String project){
        var p=auth.project(actor,actor.tenantId(),project,"ops:read",false);
        Map<String,Object> scope=Map.of("tenant_id",actor.tenantId(),"user_id",actor.userId(),"project_id",project,"credential_id",actor.credentialId(),"permission","resource:read","config_version",p.configVersion(),"auth_version",p.authVersion());
        var result=engine.call("diagnostics",scope,Map.of());auth.project(actor,actor.tenantId(),project,"ops:read",false);
        Map<String,Object> dlq=new LinkedHashMap<>();dlq.put("project_message_count",null);dlq.put("coverage","project_attribution_unavailable_use_host_diagnose");
        return Map.of("project_id",project,"engine",result,"quota",quota.summary(actor.tenantId(),project),"dlq",dlq,
            "tasks",mapper.taskCounts(actor.tenantId(),project),
            "outbox",mapper.outboxCounts(actor.tenantId(),project),
            "webhook",mapper.webhookCounts(actor.tenantId(),project));
    }
}
