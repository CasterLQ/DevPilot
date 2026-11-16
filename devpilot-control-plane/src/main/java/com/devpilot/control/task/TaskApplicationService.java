package com.devpilot.control.task;

import java.sql.Timestamp;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.*;
import com.devpilot.contracts.ContractValidator;
import com.devpilot.control.project.AuthorizationService;
import com.devpilot.control.messaging.RabbitTopology;
import com.devpilot.control.security.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.json.JsonMapper;

@Service
public class TaskApplicationService {
    private final JdbcTemplate db;
    private final ContractValidator contracts;
    private final AuthorizationService authorization;
    private static final JsonMapper JSON=JsonMapper.builder().build();
    public TaskApplicationService(JdbcTemplate db,ContractValidator contracts,AuthorizationService authorization) {
        this.db=db; this.contracts=contracts; this.authorization=authorization;
    }
    @Transactional
    public TaskReceipt submit(Actor actor,SubmitTaskCommand command,String idempotencyKey) {
        if (idempotencyKey==null || !idempotencyKey.matches("[A-Za-z0-9][A-Za-z0-9._:-]{0,127}"))
            throw new ApiException(400,"INVALID_IDEMPOTENCY_KEY");
        var input=contracts.validate("task-request",command.raw(),null);
        String projectId=input.path("project_id").asString();
        // This row is also locked by credential revocation, defining admission/revocation order.
        var credential=db.queryForList("""
            SELECT credential_id FROM access_credential WHERE credential_id=? AND tenant_id=? AND user_id=?
              AND enabled AND (expires_at IS NULL OR expires_at>CURRENT_TIMESTAMP(6)) FOR UPDATE
            """,actor.credentialId(),actor.tenantId(),actor.userId());
        if (credential.isEmpty()) throw new ApiException(401,"UNAUTHENTICATED");
        var project=authorization.project(actor,actor.tenantId(),projectId,"task:submit",true);
        if (Boolean.TRUE.equals(project.get("knowledge_blocked"))) throw new ApiException(409,"RESOURCE_CHANGE_PENDING");
        String fingerprint=contracts.requestFingerprint(command.raw());
        var existing=db.queryForList("""
            SELECT payload_hash,receipt_json FROM analysis_task
            WHERE tenant_id=? AND requester_id=? AND project_id=? AND idempotency_key=? FOR UPDATE
            """,actor.tenantId(),actor.userId(),projectId,idempotencyKey);
        if (!existing.isEmpty()) {
            var row=existing.getFirst();
            if (!fingerprint.equals(row.get("payload_hash"))) throw new ApiException(409,"IDEMPOTENCY_CONFLICT");
            return new TaskReceipt(row.get("receipt_json").toString());
        }
        String session=input.path("session_id").isString()?input.path("session_id").asString():null;
        if (session==null) {
            session=id("session");
            db.update("INSERT INTO analysis_session(tenant_id,session_id,project_id,user_id) VALUES (?,?,?,?)",
                actor.tenantId(),session,projectId,actor.userId());
        } else {
            var sessions=db.queryForList("""
                SELECT session_id FROM analysis_session WHERE tenant_id=? AND session_id=? AND project_id=? AND user_id=? FOR UPDATE
                """,actor.tenantId(),session,projectId,actor.userId());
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
        db.update("""
            INSERT INTO analysis_task(task_id,tenant_id,project_id,requester_id,session_id,idempotency_key,
              payload_hash,goal,execution_id,receipt_json) VALUES (?,?,?,?,?,?,?,?,?,?)
            """,task,actor.tenantId(),projectId,actor.userId(),session,idempotencyKey,fingerprint,input.path("message").asString(),execution,receiptJson);
        db.update("INSERT INTO task_attempt(execution_id,tenant_id,project_id,task_id,attempt_no,generation) VALUES (?,?,?,?,1,1)",
            execution,actor.tenantId(),projectId,task);
        db.update("""
            INSERT INTO execution_grant(grant_ref,tenant_id,project_id,task_id,execution_id,user_id,generation,auth_version,expires_at)
              VALUES (?,?,?,?,?,?,1,?,?)
            """,grant,actor.tenantId(),projectId,task,execution,actor.userId(),project.get("auth_version"),Timestamp.from(deadline));
        Map<String,Object> payload=new LinkedHashMap<>();
        payload.put("requested_by",actor.userId()); payload.put("session_id",session); payload.put("goal",input.path("message").asString());
        payload.put("repository_ref",project.get("repository_ref")); payload.put("project_config_version",project.get("config_version"));
        payload.put("knowledge_version",project.get("knowledge_version")); payload.put("execution_grant_ref",grant);
        payload.put("deadline_at",deadline.toString()); payload.put("context_budget",project.get("context_budget")); payload.put("output_budget",project.get("output_budget"));
        Map<String,Object> envelope=new LinkedHashMap<>();
        envelope.put("schema_version","1.0"); envelope.put("message_id",message); envelope.put("message_type","analysis.requested.v1");
        envelope.put("occurred_at",now.toString()); envelope.put("trace_id",id("trace")); envelope.put("tenant_id",actor.tenantId());
        envelope.put("project_id",projectId); envelope.put("task_id",task); envelope.put("execution_id",execution);
        envelope.put("attempt_no",1); envelope.put("generation",1); envelope.put("payload",payload);
        byte[] wire=JSON.writeValueAsBytes(envelope);
        contracts.validate("analysis-requested",wire,null);
        db.update("INSERT INTO outbox_event(message_id,tenant_id,task_id,exchange_name,routing_key,payload) VALUES (?,?,?,?,?,?)",
            message,actor.tenantId(),task,RabbitTopology.COMMANDS,RabbitTopology.ANALYSIS_REQUESTED,wire);
        db.update("INSERT INTO audit_event(audit_id,tenant_id,actor_id,action,task_id) VALUES (?,?,?,'task.submitted',?)",
            id("audit"),actor.tenantId(),actor.userId(),task);
        // Return the stored JSON representation on first admission and all later replays.
        return new TaskReceipt(db.queryForObject("SELECT receipt_json FROM analysis_task WHERE task_id=?",String.class,task));
    }
    @Transactional(readOnly=true)
    public String get(Actor actor,String taskId) {
        var rows=db.queryForList("SELECT * FROM analysis_task WHERE tenant_id=? AND requester_id=? AND task_id=?",
            actor.tenantId(),actor.userId(),taskId);
        if (rows.isEmpty()) throw new ApiException(404,"NOT_FOUND");
        var row=rows.getFirst();
        authorization.require(actor,actor.tenantId(),row.get("project_id").toString(),"task:read");
        var result=JSON.readTree(row.get("receipt_json").toString()).deepCopy();
        var object=(tools.jackson.databind.node.ObjectNode)result;
        object.put("lifecycle",row.get("lifecycle").toString());
        if (row.get("outcome")==null) object.putNull("outcome"); else object.put("outcome",row.get("outcome").toString());
        object.put("task_completed",Boolean.TRUE.equals(row.get("task_completed")));
        var coverage=db.queryForMap("SELECT COUNT(*) AS received,COALESCE(MAX(sequence),0) AS highest FROM execution_event WHERE execution_id=?",row.get("execution_id"));
        object.put("event_coverage",((Number)coverage.get("received")).longValue()==((Number)coverage.get("highest")).longValue()?"complete":"gap");
        var reports=db.queryForList("SELECT artifact_ref FROM analysis_report WHERE execution_id=?",row.get("execution_id"));
        if (reports.isEmpty()) object.putNull("report_ref"); else object.set("report_ref",JSON.readTree(reports.getFirst().get("artifact_ref").toString()));
        return JSON.writeValueAsString(object);
    }

    @Transactional
    public String cancel(Actor actor,String taskId) {
        var rows=db.queryForList("SELECT * FROM analysis_task WHERE task_id=? AND tenant_id=? AND requester_id=? FOR UPDATE",taskId,actor.tenantId(),actor.userId());
        if (rows.isEmpty()) throw new ApiException(404,"NOT_FOUND");
        var task=rows.getFirst();
        authorization.project(actor,actor.tenantId(),task.get("project_id").toString(),"task:submit",true);
        if (Set.of("SUCCEEDED","FAILED","CANCELLED","CANCEL_REQUESTED").contains(task.get("lifecycle").toString())) return get(actor,taskId);
        db.update("UPDATE analysis_task SET lifecycle='CANCEL_REQUESTED' WHERE task_id=?",taskId);
        db.update("UPDATE execution_grant SET revoked=true WHERE execution_id=?",task.get("execution_id"));
        byte[] original=db.queryForObject("SELECT payload FROM outbox_event WHERE task_id=? AND routing_key='analysis.requested.v1'",byte[].class,taskId);
        var command=(tools.jackson.databind.node.ObjectNode)JSON.readTree(original);
        String message=id("cancel");
        command.put("message_id",message).put("message_type","execution.cancel.requested.v1")
            .put("occurred_at",Instant.now().truncatedTo(ChronoUnit.MICROS).toString());
        command.set("payload",JSON.valueToTree(Map.of("requested_by",actor.userId(),"reason","user_requested")));
        byte[] wire=JSON.writeValueAsBytes(command);
        contracts.validate("cancel-requested",wire,null);
        db.update("INSERT INTO outbox_event(message_id,tenant_id,task_id,exchange_name,routing_key,payload) VALUES (?,?,?,?,?,?)",
            message,actor.tenantId(),taskId,RabbitTopology.COMMANDS,"execution.cancel.requested.v1",wire);
        return get(actor,taskId);
    }

    public byte[] report(Actor actor,String taskId) {
        get(actor,taskId);
        var rows=db.queryForList("SELECT r.body FROM analysis_report r JOIN analysis_task t ON t.execution_id=r.execution_id WHERE t.task_id=? AND t.tenant_id=?",taskId,actor.tenantId());
        if (rows.isEmpty()) throw new ApiException(404,"NOT_FOUND");
        return (byte[])rows.getFirst().get("body");
    }
    static String id(String kind) { return kind+"-"+UUID.randomUUID(); }
}
