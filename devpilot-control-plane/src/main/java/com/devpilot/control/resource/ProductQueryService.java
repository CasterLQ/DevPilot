package com.devpilot.control.resource;

import com.devpilot.control.persistence.mapper.ProductQueryMapper;
import com.devpilot.control.persistence.row.ProductRows.*;
import com.devpilot.control.security.*;
import java.util.*;
import org.springframework.stereotype.Service;

@Service
public class ProductQueryService {
    private final IndexJobService jobs;
    private final ProductQueryMapper mapper;
    public ProductQueryService(IndexJobService jobs, ProductQueryMapper mapper) { this.jobs = jobs; this.mapper = mapper; }

    public Map<String, Object> me(Actor actor) {
        return Map.of("tenant_id", actor.tenantId(), "user_id", actor.userId(),
            "projects", mapper.listProjects(actor.tenantId(), actor.userId()).stream().map(ProjectRow::view).toList(),
            "capabilities", Map.of("analysis", true, "knowledge", true, "memory", true, "mcp_readonly", true,
                "governance_backend", true, "governance", false, "github_writer", false));
    }
    public Map<String, Object> tasks(Actor actor, String project, int limit, int offset, String lifecycle, String session) {
        jobs.scope(actor, project, "task:read");
        ResourceInput.page(limit, offset);
        if (lifecycle != null && !Set.of("QUEUED", "DISPATCHED", "RUNNING", "SUCCEEDED", "FAILED",
                "CANCEL_REQUESTED", "CANCELLED").contains(lifecycle)) throw new ApiException(422, "INVALID_LIFECYCLE");
        if (session != null) {
            if (session.length() > 128) throw new ApiException(422, "INVALID_SESSION_ID");
            if (mapper.findVisibleSession(actor.tenantId(), project, actor.userId(), session) == null)
                throw new ApiException(404, "NOT_FOUND");
        }
        var query = new TaskQuery(actor.tenantId(), project, actor.userId(), lifecycle, session, limit, offset);
        int total = mapper.countTasks(query);
        var items = mapper.findTasks(query).stream().map(TaskRow::view).toList();
        return Map.of("items", items, "total", total, "limit", limit, "offset", offset);
    }
    public Map<String, Object> conversations(Actor actor, String project, int limit, int offset) {
        jobs.scope(actor, project, "task:read");
        ResourceInput.page(limit, offset);
        var query = new ConversationQuery(actor.tenantId(), project, actor.userId(), limit, offset);
        var items = mapper.findConversations(query).stream().map(ConversationRow::view).toList();
        return Map.of("items", items, "total", mapper.countConversations(query), "limit", limit, "offset", offset);
    }
    public Map<String, Object> insights(Actor actor, String project) {
        jobs.scope(actor, project, "task:read");
        var scope = new Scope(actor.tenantId(), project, actor.userId());
        var totals = mapper.taskTotals(scope).view();
        var durations = mapper.taskDurations(scope).view();
        long input = 0, output = 0, reported = 0, missing = 0;
        for (var event : mapper.usageEvents(scope)) {
            var p = ResourceInput.JSON.readTree(event).path("payload");
            if (p.path("usage_status").asString().equals("reported") && p.path("input_tokens").isIntegralNumber()
                    && p.path("output_tokens").isIntegralNumber()) {
                reported++; input += p.path("input_tokens").asLong(); output += p.path("output_tokens").asLong();
            } else missing++;
        }
        Map<String, Object> metered = new LinkedHashMap<>();
        metered.put("reported_requests", reported); metered.put("missing_requests", missing);
        metered.put("input_tokens", reported == 0 ? null : input); metered.put("output_tokens", reported == 0 ? null : output);
        metered.put("status", reported == 0 ? "unavailable" : missing > 0 ? "partial" : "reported");
        return Map.of("totals", totals, "duration", durations, "usage", metered, "duration_basis", "task_wall_time_including_queue");
    }
}
