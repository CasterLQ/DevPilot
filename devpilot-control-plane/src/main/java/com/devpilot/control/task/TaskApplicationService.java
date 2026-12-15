package com.devpilot.control.task;

import java.sql.Timestamp;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.*;
import com.devpilot.contracts.ContractValidator;
import com.devpilot.control.project.AuthorizationService;
import com.devpilot.control.messaging.RabbitTopology;
import com.devpilot.control.ops.TraceContext;
import com.devpilot.control.security.*;
import com.devpilot.control.persistence.mapper.TaskMapper;
import com.devpilot.control.persistence.row.PersistenceRows.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.json.JsonMapper;

@Service
public class TaskApplicationService {
    private final TaskMapper mapper;
    private final ContractValidator contracts;
    private final AuthorizationService authorization;
    private static final JsonMapper JSON=JsonMapper.builder().build();
    public TaskApplicationService(TaskMapper mapper,ContractValidator contracts,AuthorizationService authorization) {
        this.mapper=mapper; this.contracts=contracts; this.authorization=authorization;
    }
    @Transactional
    public TaskReceipt submit(Actor actor,SubmitTaskCommand command,String idempotencyKey) {
        if (idempotencyKey==null || !idempotencyKey.matches("[A-Za-z0-9][A-Za-z0-9._:-]{0,127}"))
            throw new ApiException(400,"INVALID_IDEMPOTENCY_KEY");
        var input=contracts.validate("task-request",command.raw(),null);
        String projectId=input.path("project_id").asString();
        // This row is also locked by credential revocation, defining admission/revocation order.
        var credential=mapper.lockCredential(actor.credentialId(),actor.tenantId(),actor.userId());
        if (credential.isEmpty()) throw new ApiException(401,"UNAUTHENTICATED");
        var project=authorization.project(actor,actor.tenantId(),projectId,"task:submit",true);
        if (Boolean.TRUE.equals(project.knowledgeBlocked())) throw new ApiException(409,"RESOURCE_CHANGE_PENDING");
        String fingerprint=contracts.requestFingerprint(command.raw());
        var existing=mapper.findTaskReplay(actor.tenantId(),actor.userId(),projectId,idempotencyKey);
        if (!existing.isEmpty()) {
            var row=existing.getFirst();
            if (!fingerprint.equals(row.payloadHash())) throw new ApiException(409,"IDEMPOTENCY_CONFLICT");
            return new TaskReceipt(row.receiptJson().toString());
        }
        String session=input.path("session_id").isString()?input.path("session_id").asString():null;
        if (session==null) {
            session=id("session");
            mapper.insertSession(actor.tenantId(),session,projectId,actor.userId());
        } else {
            var sessions=mapper.lockVisibleSession(actor.tenantId(),session,projectId,actor.userId());
            if (sessions.isEmpty()) throw new ApiException(404,"NOT_FOUND");
        }
        String task=id("task"), execution=id("execution"), message=id("message"), grant=id("grant");
        Instant now=Instant.now().truncatedTo(ChronoUnit.MICROS), deadline=now.plusSeconds(600);
        Map<String,Object> receipt=new LinkedHashMap<>();
        receipt.put("task_id",task); receipt.put("execution_id",execution); receipt.put("attempt_no",1);
        receipt.put("generation",1); receipt.put("project_id",projectId); receipt.put("session_id",session);
        receipt.put("lifecycle","QUEUED"); receipt.put("outcome",null); receipt.put("task_completed",false);
        String receiptJson=JSON.writeValueAsString(receipt);
        contracts.validate("task-receipt",JSON.writeValueAsBytes(receipt),null);
        mapper.insertTask(task,actor.tenantId(),projectId,actor.userId(),session,idempotencyKey,fingerprint,input.path("message").asString(),execution,receiptJson);
        mapper.insertAttempt(execution,actor.tenantId(),projectId,task);
        mapper.insertGrant(grant,actor.tenantId(),projectId,task,execution,actor.userId(),project.authVersion(),Timestamp.from(deadline));
        Map<String,Object> payload=new LinkedHashMap<>();
        payload.put("requested_by",actor.userId()); payload.put("session_id",session); payload.put("goal",input.path("message").asString());
        payload.put("repository_ref",project.repositoryRef()); payload.put("project_config_version",project.configVersion());
        payload.put("knowledge_version",project.knowledgeVersion()); payload.put("execution_grant_ref",grant);
        payload.put("deadline_at",deadline.toString()); payload.put("context_budget",project.contextBudget()); payload.put("output_budget",project.outputBudget());
        Map<String,Object> envelope=new LinkedHashMap<>();
        envelope.put("schema_version","1.0"); envelope.put("message_id",message); envelope.put("message_type","analysis.requested.v1");
        envelope.put("occurred_at",now.toString()); envelope.put("trace_id",TraceContext.appTraceId()); envelope.put("tenant_id",actor.tenantId());
        envelope.put("project_id",projectId); envelope.put("task_id",task); envelope.put("execution_id",execution);
        envelope.put("attempt_no",1); envelope.put("generation",1); envelope.put("payload",payload);
        byte[] wire=JSON.writeValueAsBytes(envelope);
        contracts.validate("analysis-requested",wire,null);
        mapper.insertCommand(message,actor.tenantId(),task,RabbitTopology.COMMANDS,RabbitTopology.ANALYSIS_REQUESTED,wire);
        mapper.insertTaskAudit(id("audit"),actor.tenantId(),actor.userId(),task);
        // Return the stored JSON representation on first admission and all later replays.
        return new TaskReceipt(mapper.receipt(task));
    }
    @Transactional(readOnly=true)
    public String get(Actor actor,String taskId) {
        var rows=mapper.findOwnedTask(actor.tenantId(),actor.userId(),taskId);
        if (rows.isEmpty()) throw new ApiException(404,"NOT_FOUND");
        var row=rows.getFirst();
        authorization.require(actor,actor.tenantId(),row.projectId().toString(),"task:read");
        var result=JSON.readTree(row.receiptJson().toString()).deepCopy();
        var object=(tools.jackson.databind.node.ObjectNode)result;
        object.put("lifecycle",row.lifecycle().toString());
        if (row.outcome()==null) object.putNull("outcome"); else object.put("outcome",row.outcome().toString());
        object.put("task_completed",Boolean.TRUE.equals(row.taskCompleted()));
        var coverage=mapper.eventCoverage(row.executionId());
        object.put("event_coverage",((Number)coverage.received()).longValue()==((Number)coverage.highest()).longValue()?"complete":"gap");
        var reports=mapper.reportReference(row.executionId());
        if (reports.isEmpty()) object.putNull("report_ref"); else object.set("report_ref",JSON.readTree(reports.getFirst().artifactRef().toString()));
        return JSON.writeValueAsString(object);
    }

    @Transactional
    public String cancel(Actor actor,String taskId) {
        var rows=mapper.lockOwnedTask(taskId,actor.tenantId(),actor.userId());
        if (rows.isEmpty()) throw new ApiException(404,"NOT_FOUND");
        var task=rows.getFirst();
        authorization.project(actor,actor.tenantId(),task.projectId().toString(),"task:submit",true);
        if (Set.of("SUCCEEDED","FAILED","CANCELLED","CANCEL_REQUESTED").contains(task.lifecycle().toString())) return get(actor,taskId);
        mapper.requestCancellation(taskId);
        mapper.revokeExecution(task.executionId());
        byte[] original=mapper.originalCommand(taskId).payload();
        var command=(tools.jackson.databind.node.ObjectNode)JSON.readTree(original);
        String message=id("cancel");
        command.put("message_id",message).put("message_type","execution.cancel.requested.v1")
            .put("occurred_at",Instant.now().truncatedTo(ChronoUnit.MICROS).toString());
        command.set("payload",JSON.valueToTree(Map.of("requested_by",actor.userId(),"reason","user_requested")));
        byte[] wire=JSON.writeValueAsBytes(command);
        contracts.validate("cancel-requested",wire,null);
        mapper.insertCommand(message,actor.tenantId(),taskId,RabbitTopology.COMMANDS,"execution.cancel.requested.v1",wire);
        return get(actor,taskId);
    }

    public byte[] report(Actor actor,String taskId) {
        get(actor,taskId);
        var rows=mapper.reportBody(taskId,actor.tenantId());
        if (rows.isEmpty()) throw new ApiException(404,"NOT_FOUND");
        return (byte[])rows.getFirst().body();
    }
    static String id(String kind) { return kind+"-"+UUID.randomUUID(); }
}
