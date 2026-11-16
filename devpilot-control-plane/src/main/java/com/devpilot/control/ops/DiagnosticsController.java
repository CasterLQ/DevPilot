package com.devpilot.control.ops;

import java.util.*;
import com.devpilot.control.resource.ResourceEngineClient;
import com.devpilot.control.project.AuthorizationService;
import com.devpilot.control.quota.QuotaService;
import com.devpilot.control.security.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

@RestController
public class DiagnosticsController {
    final AuthorizationService auth;final JdbcTemplate db;final ResourceEngineClient engine;final QuotaService quota;
    public DiagnosticsController(AuthorizationService auth,JdbcTemplate db,ResourceEngineClient engine,QuotaService quota){this.auth=auth;this.db=db;this.engine=engine;this.quota=quota;}
    @GetMapping("/api/v1/ops/diagnostics") Map<String,Object> get(@AuthenticationPrincipal Actor actor,@RequestParam("project_id")String project){
        var p=auth.project(actor,actor.tenantId(),project,"ops:read",false);
        var scope=Map.of("tenant_id",actor.tenantId(),"user_id",actor.userId(),"project_id",project,"credential_id",actor.credentialId(),"permission","resource:read","config_version",p.get("config_version"),"auth_version",p.get("auth_version"));
        var result=engine.call("diagnostics",scope,Map.of());auth.project(actor,actor.tenantId(),project,"ops:read",false);
        Map<String,Object> dlq=new LinkedHashMap<>();dlq.put("project_message_count",null);dlq.put("coverage","project_attribution_unavailable_use_host_diagnose");
        return Map.of("project_id",project,"engine",result,"quota",quota.summary(actor.tenantId(),project),"dlq",dlq,
            "tasks",db.queryForList("SELECT lifecycle,COUNT(*) AS count FROM analysis_task WHERE tenant_id=? AND project_id=? GROUP BY lifecycle",actor.tenantId(),project),
            "outbox",db.queryForList("SELECT o.status,COUNT(*) AS count,MAX(o.attempts) AS maximum_attempts FROM outbox_event o JOIN analysis_task t ON o.task_id=t.task_id WHERE t.tenant_id=? AND t.project_id=? GROUP BY o.status",actor.tenantId(),project),
            "webhook",db.queryForList("SELECT status,COUNT(*) AS count FROM github_webhook_delivery WHERE tenant_id=? AND project_id=? GROUP BY status",actor.tenantId(),project));
    }
}
