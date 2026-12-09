package com.devpilot.control.execution;

import java.util.Map;
import jakarta.servlet.http.HttpServletRequest;
import com.devpilot.contracts.ContractValidator;
import com.devpilot.control.security.ApiException;
import com.devpilot.control.persistence.mapper.ExecutionMapper;
import com.devpilot.control.persistence.row.PersistenceRows.*;
import org.springframework.web.bind.annotation.*;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

@RestController
public class ExecutionAuthorizationController {
    private final ExecutionMapper mapper;
    private final ContractValidator contracts;
    private final JsonMapper json=JsonMapper.builder().build();
    public ExecutionAuthorizationController(ExecutionMapper mapper,ContractValidator contracts) { this.mapper=mapper; this.contracts=contracts; }
    @PostMapping("/internal/v1/executions/authorize")
    Map<String,Boolean> authorize(HttpServletRequest request) throws java.io.IOException {
        byte[] raw=request.getInputStream().readNBytes(262145);
        return authorizeCommand(raw);
    }
    public Map<String,Boolean> authorizeCommand(byte[] raw) {
        var preliminary=json.readTree(raw);
        boolean cancel="execution.cancel.requested.v1".equals(preliminary.path("message_type").asString());
        var input=contracts.validate(cancel?"cancel-requested":"analysis-requested",raw,null);
        var rows=mapper.findAuthorizedCommand(input.path("tenant_id").asString(),input.path("project_id").asString(),input.path("task_id").asString(),input.path("execution_id").asString(),input.path("generation").asLong(),input.path("attempt_no").asLong(),input.path("message_type").asString());
        if (rows.isEmpty()) throw new ApiException(403,"EXECUTION_NOT_AUTHORIZED");
        ObjectNode supplied=(ObjectNode)input.deepCopy(); supplied.remove("message_id");
        ObjectNode original=(ObjectNode)json.readTree((byte[])rows.getFirst().payload()); original.remove("message_id");
        if (!supplied.equals(original)) throw new ApiException(403,"EXECUTION_NOT_AUTHORIZED");
        if (cancel) return Map.of("authorized",true);
        Integer count=mapper.countActiveGrant(input.path("payload").path("execution_grant_ref").asString(),input.path("execution_id").asString(),input.path("generation").asLong(),input.path("payload").path("project_config_version").asLong());
        if (count!=1 || !java.util.Set.of("QUEUED","DISPATCHED","RUNNING").contains(rows.getFirst().lifecycle().toString()))
            throw new ApiException(403,"EXECUTION_NOT_AUTHORIZED");
        return Map.of("authorized",true);
    }
}
