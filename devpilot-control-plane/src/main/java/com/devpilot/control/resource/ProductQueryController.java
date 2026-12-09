package com.devpilot.control.resource;

import java.util.Map;
import com.devpilot.control.security.Actor;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1")
public class ProductQueryController {
    private final ProductQueryService queries;
    public ProductQueryController(ProductQueryService queries) { this.queries = queries; }
    @GetMapping("/me") Map<String, Object> me(@AuthenticationPrincipal Actor actor) { return queries.me(actor); }
    @GetMapping("/tasks") Map<String, Object> tasks(@AuthenticationPrincipal Actor actor,
            @RequestParam("project_id") String project, @RequestParam(defaultValue="20") int limit,
            @RequestParam(defaultValue="0") int offset, @RequestParam(value="lifecycle", required=false) String lifecycle,
            @RequestParam(value="session_id", required=false) String session) {
        return queries.tasks(actor, project, limit, offset, lifecycle, session);
    }
    @GetMapping("/conversations") Map<String, Object> conversations(@AuthenticationPrincipal Actor actor,
            @RequestParam("project_id") String project, @RequestParam(defaultValue="20") int limit,
            @RequestParam(defaultValue="0") int offset) {
        return queries.conversations(actor, project, limit, offset);
    }
    @GetMapping("/insights") Map<String, Object> insights(@AuthenticationPrincipal Actor actor,
            @RequestParam("project_id") String project) { return queries.insights(actor, project); }
}
