package com.devpilot.control.resource;

import java.util.*;
import com.devpilot.control.security.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1")
public class ProductQueryController {
    private final IndexJobService jobs; private final JdbcTemplate db;
    public ProductQueryController(IndexJobService jobs,JdbcTemplate db) { this.jobs=jobs;this.db=db; }
    @GetMapping("/me") Map<String,Object> me(@AuthenticationPrincipal Actor actor) {
        return Map.of("tenant_id",actor.tenantId(),"user_id",actor.userId(),"projects",db.queryForList("SELECT p.project_id,m.role FROM project p JOIN project_membership m ON p.tenant_id=m.tenant_id AND p.project_id=m.project_id WHERE m.tenant_id=? AND m.user_id=? AND m.enabled AND p.enabled ORDER BY p.project_id",actor.tenantId(),actor.userId()),
            "capabilities",Map.of("analysis",true,"knowledge",true,"memory",true,"mcp_readonly",true,"governance_backend",true,"governance",false,"github_writer",false));
    }
    @GetMapping("/tasks") Map<String,Object> tasks(@AuthenticationPrincipal Actor actor,@RequestParam("project_id") String project,
        @RequestParam(defaultValue="20") int limit,@RequestParam(defaultValue="0") int offset,
        @RequestParam(value="lifecycle",required=false) String lifecycle,@RequestParam(value="session_id",required=false) String session) {
        jobs.scope(actor,project,"task:read");ResourceInput.page(limit,offset);
        String where="tenant_id=? AND project_id=? AND requester_id=?";List<Object> args=new ArrayList<>(List.of(actor.tenantId(),project,actor.userId()));
        if(lifecycle!=null) { if(!Set.of("QUEUED","DISPATCHED","RUNNING","SUCCEEDED","FAILED","CANCEL_REQUESTED","CANCELLED").contains(lifecycle)) throw new ApiException(422,"INVALID_LIFECYCLE");where+=" AND lifecycle=?";args.add(lifecycle); }
        if(session!=null) { if(session.length()>128) throw new ApiException(422,"INVALID_SESSION_ID");where+=" AND session_id=?";args.add(session); }
        int count=db.queryForObject("SELECT COUNT(*) FROM analysis_task WHERE "+where,Integer.class,args.toArray());args.add(limit);args.add(offset);
        var items=db.queryForList("SELECT task_id,execution_id,session_id,goal,lifecycle,outcome,task_completed,attempt_no,generation,created_at,updated_at FROM analysis_task WHERE "+where+" ORDER BY created_at DESC,task_id DESC LIMIT ? OFFSET ?",args.toArray());
        return Map.of("items",items,"total",count,"limit",limit,"offset",offset);
    }
    @GetMapping("/conversations") Map<String,Object> conversations(@AuthenticationPrincipal Actor actor,@RequestParam("project_id") String project,
        @RequestParam(defaultValue="20") int limit,@RequestParam(defaultValue="0") int offset) {
        jobs.scope(actor,project,"task:read");ResourceInput.page(limit,offset);
        var items=db.queryForList("SELECT s.session_id,s.created_at,COUNT(t.task_id) AS task_count,MAX(t.created_at) AS last_task_at FROM analysis_session s LEFT JOIN analysis_task t ON t.tenant_id=s.tenant_id AND t.session_id=s.session_id AND t.project_id=s.project_id AND t.requester_id=s.user_id WHERE s.tenant_id=? AND s.project_id=? AND s.user_id=? GROUP BY s.session_id,s.created_at ORDER BY s.created_at DESC,s.session_id DESC LIMIT ? OFFSET ?",actor.tenantId(),project,actor.userId(),limit,offset);
        int count=db.queryForObject("SELECT COUNT(*) FROM analysis_session WHERE tenant_id=? AND project_id=? AND user_id=?",Integer.class,actor.tenantId(),project,actor.userId());
        return Map.of("items",items,"total",count,"limit",limit,"offset",offset);
    }
    @GetMapping("/insights") Map<String,Object> insights(@AuthenticationPrincipal Actor actor,@RequestParam("project_id") String project) {
        jobs.scope(actor,project,"task:read");
        var totals=db.queryForMap("SELECT COUNT(*) AS tasks,COALESCE(SUM(task_completed),0) AS completed,COALESCE(SUM(lifecycle='FAILED'),0) AS failed FROM analysis_task WHERE tenant_id=? AND project_id=? AND requester_id=?",actor.tenantId(),project,actor.userId());
        var durations=db.queryForMap("SELECT COUNT(*) AS measured_tasks,AVG(TIMESTAMPDIFF(MICROSECOND,created_at,updated_at)/1000) AS average_task_wall_ms FROM analysis_task WHERE tenant_id=? AND project_id=? AND requester_id=? AND lifecycle IN ('SUCCEEDED','FAILED','CANCELLED')",actor.tenantId(),project,actor.userId());
        var usage=db.queryForList("SELECT e.payload FROM execution_event e JOIN analysis_task t ON t.execution_id=e.execution_id WHERE t.tenant_id=? AND t.project_id=? AND t.requester_id=? AND JSON_UNQUOTE(JSON_EXTRACT(e.payload,'$.message_type'))='execution.usage_reported.v1'",actor.tenantId(),project,actor.userId());
        long input=0,output=0,reported=0,missing=0;
        for(var row:usage) { var p=ResourceInput.JSON.readTree(row.get("payload").toString()).path("payload");
            if(p.path("usage_status").asString().equals("reported")&&p.path("input_tokens").isIntegralNumber()&&p.path("output_tokens").isIntegralNumber()) {reported++;input+=p.path("input_tokens").asLong();output+=p.path("output_tokens").asLong();} else missing++;
        }
        Map<String,Object> metered=new LinkedHashMap<>();metered.put("reported_requests",reported);metered.put("missing_requests",missing);metered.put("input_tokens",reported==0?null:input);metered.put("output_tokens",reported==0?null:output);metered.put("status",reported==0?"unavailable":missing>0?"partial":"reported");
        return Map.of("totals",totals,"duration",durations,"usage",metered,"duration_basis","task_wall_time_including_queue");
    }
}
