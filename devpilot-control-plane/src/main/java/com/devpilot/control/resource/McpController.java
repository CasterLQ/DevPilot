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
    private final McpService mcp;
    public McpController(IndexJobService jobs, McpService mcp) { this.jobs=jobs;this.mcp=mcp; }
    @GetMapping("/servers") Map<String,Object> servers(@AuthenticationPrincipal Actor actor,@RequestParam("project_id") String project) {
        return mcp.servers(actor,project);
    }
    @GetMapping("/servers/{server}/tools") Map<String,Object> tools(@AuthenticationPrincipal Actor actor,@RequestParam("project_id") String project,@PathVariable String server) {
        return discover(actor,project,server,"resource:read");
    }
    @PostMapping("/servers/{server}/check") Map<String,Object> check(@AuthenticationPrincipal Actor actor,@PathVariable String server,HttpServletRequest request) throws java.io.IOException {
        var body=ResourceInput.read(request,"project_id");return discover(actor,ResourceInput.text(body,"project_id",128),server,"mcp:check");
    }
    Map<String,Object> discover(Actor actor,String project,String server,String permission) {
        return mcp.discover(actor,project,server,permission);
    }
    @GetMapping("/calls") Map<String,Object> calls(@AuthenticationPrincipal Actor actor,@RequestParam("project_id") String project,
        @RequestParam(defaultValue="20") int limit,@RequestParam(defaultValue="0") int offset,@RequestParam(value="task_id",required=false) String task) {
        ResourceInput.page(limit,offset);Map<String,Object> input=new HashMap<>(Map.of("limit",limit,"offset",offset));
        if(task!=null) { if(task.isBlank()||task.length()>128) throw new ApiException(422,"INVALID_TASK_ID");input.put("task_id",task); }
        return jobs.call(actor,project,"resource:read","mcp_history",input);
    }
}
