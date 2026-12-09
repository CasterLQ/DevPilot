package com.devpilot.control.resource;

import com.devpilot.control.persistence.mapper.McpCheckMapper;
import com.devpilot.control.persistence.row.ResourceRows.ResourceCheck;
import com.devpilot.control.security.*;
import java.util.*;
import org.springframework.stereotype.Service;

@Service
public class McpService {
    private final IndexJobService jobs;
    private final McpCheckMapper mapper;
    public McpService(IndexJobService jobs, McpCheckMapper mapper) { this.jobs = jobs; this.mapper = mapper; }
    public Map<String, Object> servers(Actor actor, String project) {
        var p = jobs.auth.project(actor, actor.tenantId(), project, "resource:read", false);
        String check = mapper.latestCheck(actor.tenantId(), project, actor.userId());
        Map<String, Object> server = new LinkedHashMap<>(Map.of("server_id", "project-readonly", "name", "Project read-only MCP",
            "transport", "stdio", "trust", "built_in", "read_only", true, "repository_configured", p.repositoryRef() != null));
        server.put("last_check", check == null ? null : ResourceInput.JSON.readTree(check));
        return Map.of("project_id", project, "servers", List.of(server));
    }
    public Map<String, Object> discover(Actor actor, String project, String server, String permission) {
        if (!server.equals("project-readonly")) throw new ApiException(404, "NOT_FOUND");
        var result = jobs.call(actor, project, permission, "mcp_discover", Map.of());
        mapper.insertCheck(new ResourceCheck(ResourceInput.id("check"), actor.tenantId(), project, actor.userId(),
            ResourceInput.JSON.writeValueAsString(result)));
        return result;
    }
}
