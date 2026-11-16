package com.devpilot.control.execution;

import java.util.Map;
import jakarta.servlet.http.HttpServletRequest;
import com.devpilot.contracts.ContractValidator;
import com.devpilot.control.security.ApiException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

@RestController
public class ExecutionAuthorizationController {
    private final JdbcTemplate db;
    private final ContractValidator contracts;
    private final JsonMapper json=JsonMapper.builder().build();
    public ExecutionAuthorizationController(JdbcTemplate db,ContractValidator contracts) { this.db=db; this.contracts=contracts; }
    @PostMapping("/internal/v1/executions/authorize")
    Map<String,Boolean> authorize(HttpServletRequest request) throws java.io.IOException {
        byte[] raw=request.getInputStream().readNBytes(262145);
        return authorizeCommand(raw);
    }
    public Map<String,Boolean> authorizeCommand(byte[] raw) {
        var preliminary=json.readTree(raw);
        boolean cancel="execution.cancel.requested.v1".equals(preliminary.path("message_type").asString());
        var input=contracts.validate(cancel?"cancel-requested":"analysis-requested",raw,null);
        var rows=db.queryForList("""
            SELECT t.lifecycle,o.payload FROM analysis_task t JOIN outbox_event o ON o.task_id=t.task_id
            WHERE t.tenant_id=? AND t.project_id=? AND t.task_id=? AND t.execution_id=? AND t.generation=? AND t.attempt_no=?
              AND o.routing_key=?
            """,input.path("tenant_id").asString(),input.path("project_id").asString(),input.path("task_id").asString(),input.path("execution_id").asString(),input.path("generation").asLong(),input.path("attempt_no").asLong(),input.path("message_type").asString());
        if (rows.isEmpty()) throw new ApiException(403,"EXECUTION_NOT_AUTHORIZED");
        ObjectNode supplied=(ObjectNode)input.deepCopy(); supplied.remove("message_id");
        ObjectNode original=(ObjectNode)json.readTree((byte[])rows.getFirst().get("payload")); original.remove("message_id");
        if (!supplied.equals(original)) throw new ApiException(403,"EXECUTION_NOT_AUTHORIZED");
        if (cancel) return Map.of("authorized",true);
        Integer count=db.queryForObject("""
            SELECT COUNT(*) FROM execution_grant g
            JOIN project_membership m ON g.tenant_id=m.tenant_id AND g.project_id=m.project_id AND g.user_id=m.user_id
            JOIN project p ON p.tenant_id=g.tenant_id AND p.project_id=g.project_id
            JOIN app_user u ON u.tenant_id=g.tenant_id AND u.user_id=g.user_id JOIN tenant n ON n.tenant_id=g.tenant_id
            WHERE g.grant_ref=? AND g.execution_id=? AND g.generation=? AND NOT g.revoked
              AND g.expires_at>CURRENT_TIMESTAMP(6) AND g.auth_version=m.auth_version AND m.enabled AND p.enabled AND u.enabled AND n.enabled
              AND m.role IN ('ANALYST','ADMIN') AND p.config_version=?
            """,Integer.class,input.path("payload").path("execution_grant_ref").asString(),input.path("execution_id").asString(),input.path("generation").asLong(),input.path("payload").path("project_config_version").asLong());
        if (count!=1 || !java.util.Set.of("QUEUED","DISPATCHED","RUNNING").contains(rows.getFirst().get("lifecycle").toString()))
            throw new ApiException(403,"EXECUTION_NOT_AUTHORIZED");
        return Map.of("authorized",true);
    }
}
