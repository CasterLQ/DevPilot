package com.devpilot.control.quota;

import java.util.*;
import jakarta.servlet.http.HttpServletRequest;
import com.devpilot.control.project.AuthorizationService;
import com.devpilot.control.resource.ResourceInput;
import com.devpilot.control.security.Actor;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

@RestController
public class QuotaController {
    private final QuotaService quota;private final AuthorizationService auth;
    public QuotaController(QuotaService quota,AuthorizationService auth){this.quota=quota;this.auth=auth;}
    @PostMapping("/internal/v1/quota/reserve") Map<String,Object> reserve(HttpServletRequest request)throws java.io.IOException{return quota.reserve(ResourceInput.read(request,"schema_version","call_id","command","worker_id","lease_epoch","role","provider"));}
    @PostMapping("/internal/v1/quota/settle") Map<String,Object> settle(HttpServletRequest request)throws java.io.IOException{return quota.settle(ResourceInput.read(request,"schema_version","call_id","execution_id","generation","lease_epoch","worker_id","usage_status","input_tokens","output_tokens"));}
    @GetMapping("/api/v1/quota") Map<String,Object> summary(@AuthenticationPrincipal Actor actor,@RequestParam("project_id")String project){auth.project(actor,actor.tenantId(),project,"resource:read",false);return quota.summary(actor.tenantId(),project);}
}
