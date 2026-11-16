package com.devpilot.control.resource;

import java.util.*;
import jakarta.servlet.http.HttpServletRequest;
import com.devpilot.control.security.*;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/mcp")
public class McpController {
    private final IndexJobService jobs;
    public McpController(IndexJobService jobs) { this.jobs=jobs; }
    @GetMapping("/servers") Map<String,Object> servers(@AuthenticationPrincipal Actor actor,@RequestParam("project_id") String project) {
        var p=jobs.auth.project(actor,actor.tenantId(),project,"resource:read",false);
        var checks=jobs.db.queryForList("SELECT result_json FROM resource_check WHERE tenant_id=? AND project_id=? AND user_id=? ORDER BY created_at DESC LIMIT 1",actor.tenantId(),project,actor.userId());
        Map<String,Object> server=new LinkedHashMap<>(Map.of("server_id","project-readonly","name","Project read-only MCP","transport","stdio","trust","built_in","read_only",true,"repository_configured",p.get("repository_ref")!=null));
        server.put("last_check",checks.isEmpty()?null:ResourceInput.JSON.readTree(checks.getFirst().get("result_json").toString()));
        return Map.of("project_id",project,"servers",List.of(server));
    }
    @GetMapping("/servers/{server}/tools") Map<String,Object> tools(@AuthenticationPrincipal Actor actor,@RequestParam("project_id") String project,@PathVariable String server) {
        return discover(actor,project,server,"resource:read");
    }
    @PostMapping("/servers/{server}/check") Map<String,Object> check(@AuthenticationPrincipal Actor actor,@PathVariable String server,HttpServletRequest request) throws java.io.IOException {
        var body=ResourceInput.read(request,"project_id");return discover(actor,ResourceInput.text(body,"project_id",128),server,"mcp:check");
    }
    Map<String,Object> discover(Actor actor,String project,String server,String permission) {
        if(!server.equals("project-readonly")) throw new ApiException(404,"NOT_FOUND");
        var result=jobs.call(actor,project,permission,"mcp_discover",Map.of());
        jobs.db.update("INSERT INTO resource_check VALUES (?,?,?,?,?,CURRENT_TIMESTAMP(6))",ResourceInput.id("check"),actor.tenantId(),project,actor.userId(),ResourceInput.JSON.writeValueAsString(result));
        return result;
    }
    @GetMapping("/calls") Map<String,Object> calls(@AuthenticationPrincipal Actor actor,@RequestParam("project_id") String project,
        @RequestParam(defaultValue="20") int limit,@RequestParam(defaultValue="0") int offset,@RequestParam(value="task_id",required=false) String task) {
        ResourceInput.page(limit,offset);Map<String,Object> input=new HashMap<>(Map.of("limit",limit,"offset",offset));
        if(task!=null) { if(task.isBlank()||task.length()>128) throw new ApiException(422,"INVALID_TASK_ID");input.put("task_id",task); }
        return jobs.call(actor,project,"resource:read","mcp_history",input);
    }
}
