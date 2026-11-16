package com.devpilot.control.governance;

import java.util.*;
import java.security.*;
import com.devpilot.control.project.AuthorizationService;
import com.devpilot.control.resource.ResourceInput;
import com.devpilot.control.security.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionTemplate;

@Component
public class GovernanceStore {
    final JdbcTemplate db; final TransactionTemplate tx; final AuthorizationService auth; final CredentialService credentials;
    public GovernanceStore(JdbcTemplate db,TransactionTemplate tx,AuthorizationService auth,CredentialService credentials) {
        this.db=db;this.tx=tx;this.auth=auth;this.credentials=credentials;
    }
    void credential(Actor actor) {
        if(db.queryForList("SELECT credential_id FROM access_credential WHERE credential_id=? AND tenant_id=? AND user_id=? AND enabled AND (expires_at IS NULL OR expires_at>CURRENT_TIMESTAMP(6)) FOR UPDATE",actor.credentialId(),actor.tenantId(),actor.userId()).isEmpty()) throw new ApiException(401,"UNAUTHENTICATED");
        credentials.requireActive(actor);
    }
    Map<String,Object> action(String id,boolean lock) {
        var rows=db.queryForList("SELECT *,expires_at<=CURRENT_TIMESTAMP(6) AS expired FROM governed_action WHERE action_id=?"+(lock?" FOR UPDATE":""),id);
        if(rows.isEmpty()) throw new ApiException(404,"NOT_FOUND");return rows.getFirst();
    }
    Map<String,Object> approval(String id,boolean lock) {return db.queryForMap("SELECT * FROM approval_record WHERE action_id=?"+(lock?" FOR UPDATE":""),id);}
    Map<String,Object> operation(String id,boolean lock) {return db.queryForMap("SELECT * FROM operation_ledger WHERE action_id=?"+(lock?" FOR UPDATE":""),id);}
    Map<String,Object> visible(Actor actor,String id,boolean lock) {
        var a=action(id,lock);auth.project(actor,a.get("tenant_id").toString(),a.get("project_id").toString(),"governance:read",lock);
        if(!actor.userId().equals(a.get("requester_id"))&&!auth.project(actor,actor.tenantId(),a.get("project_id").toString(),"governance:read",lock).get("role").equals("ADMIN")) throw new ApiException(404,"NOT_FOUND");
        return a;
    }
    @SuppressWarnings("unchecked") Map<String,Object> payload(Map<String,Object> action) {return ResourceInput.JSON.readValue(action.get("payload").toString(),Map.class);}
    static long number(Map<String,Object> row,String key) {return ((Number)row.get(key)).longValue();}
    static String digest(byte[] bytes) {
        try {return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));}
        catch(NoSuchAlgorithmException e){throw new IllegalStateException(e);}
    }
    @SuppressWarnings("unchecked") Map<String,Object> source(Actor actor,String task,Map<String,Object> project,boolean lock) {
        var rows=db.queryForList("SELECT * FROM analysis_task WHERE task_id=? AND tenant_id=? AND requester_id=? AND project_id=?"+(lock?" FOR UPDATE":""),task,actor.tenantId(),actor.userId(),project.get("project_id"));
        if(rows.size()!=1) throw new ApiException(404,"NOT_FOUND");var t=rows.getFirst();
        if(!"SUCCEEDED".equals(t.get("lifecycle"))||!Boolean.TRUE.equals(t.get("task_completed"))||!"completed".equals(t.get("outcome"))) throw new ApiException(409,"COMPLETED_SOURCE_REQUIRED");
        var reports=db.queryForList("SELECT body,artifact_ref FROM analysis_report WHERE execution_id=?"+(lock?" FOR UPDATE":""),t.get("execution_id"));
        if(reports.size()!=1)throw new ApiException(409,"SOURCE_REPORT_UNAVAILABLE");var r=reports.getFirst();
        byte[] bytes=(byte[])r.get("body");var reference=ResourceInput.JSON.readTree(r.get("artifact_ref").toString());
        String sha=digest(bytes);
        if(!reference.path("sha256").asString().equals(sha)||reference.path("size_bytes").asLong()!=bytes.length) throw new ApiException(409,"SOURCE_REPORT_CHANGED");
        byte[] wire=db.queryForObject("SELECT payload FROM outbox_event WHERE task_id=? AND routing_key='analysis.requested.v1'",byte[].class,task);
        var original=ResourceInput.JSON.readTree(wire).path("payload");
        if(number(project,"config_version")!=original.path("project_config_version").asLong()||!Objects.equals(project.get("repository_ref"),original.path("repository_ref").asString())||Boolean.TRUE.equals(project.get("knowledge_blocked"))) throw new ApiException(409,"SOURCE_CONFIG_CHANGED");
        if(db.queryForObject("SELECT COUNT(*) FROM execution_grant WHERE execution_id=? AND revoked",Integer.class,t.get("execution_id"))>0) throw new ApiException(409,"SOURCE_REVOKED");
        var report=ResourceInput.JSON.readValue(bytes,Map.class);
        if(!t.get("execution_id").equals(report.get("execution_id"))) throw new ApiException(409,"SOURCE_EXECUTION_MISMATCH");
        Set<String> refs=new HashSet<>();
        for(var event:db.queryForList("SELECT payload FROM execution_event WHERE execution_id=? AND JSON_UNQUOTE(JSON_EXTRACT(payload,'$.message_type'))='execution.tool_completed.v1'",t.get("execution_id"))) {
            var payload=ResourceInput.JSON.readTree(event.get("payload").toString()).path("payload");
            for(var ref:payload.path("source_refs"))if(ref.isString())refs.add(ref.asString());
        }
        return Map.of("report",report,"sha256",sha,"execution_id",t.get("execution_id"),"artifact_id",reference.path("artifact_id").asString(),"tool_sources",refs);
    }
    Map<String,Object> validate(Map<String,Object> a,boolean approverRequired) {
        Actor requester=new Actor(a.get("tenant_id").toString(),a.get("requester_id").toString(),a.get("requester_credential_id").toString());
        credential(requester);
        var p=auth.project(requester,requester.tenantId(),a.get("project_id").toString(),"governance:propose",true);
        if(number(p,"auth_version")!=number(a,"requester_auth_version")||number(p,"config_version")!=number(a,"config_version")) throw new ApiException(409,"AUTHORIZATION_OR_CONFIG_CHANGED");
        if(ActionSnapshot.expired(a.get("expired"))) throw new ApiException(409,"APPROVAL_EXPIRED");
        if(!ActionSnapshot.hash(payload(a)).equals(a.get("content_hash"))) throw new ApiException(409,"ACTION_HASH_CHANGED");
        var s=source(requester,a.get("source_task_id").toString(),p,true);
        if(!Objects.equals(s.get("sha256"),a.get("source_report_hash"))||!Objects.equals(s.get("execution_id"),a.get("source_execution_id"))||!Objects.equals(s.get("artifact_id"),a.get("source_artifact_id")))throw new ApiException(409,"SOURCE_REPORT_CHANGED");
        var derived=ActionSnapshot.from(cast(s.get("report")),p.get("repository_ref").toString(),operation(a.get("action_id").toString(),false).get("operation_id").toString(),toolSources(s));
        if(!ActionSnapshot.hash(derived).equals(a.get("content_hash")))throw new ApiException(409,"ACTION_SOURCE_CHANGED");
        if(approverRequired) {
            var decision=approval(a.get("action_id").toString(),true);
            if(!"APPROVED".equals(decision.get("decision"))||requester.userId().equals(decision.get("approver_id"))) throw new ApiException(409,"APPROVAL_REQUIRED");
            if(!a.get("content_hash").equals(decision.get("approved_hash")))throw new ApiException(409,"APPROVED_SNAPSHOT_CHANGED");
            Actor approver=new Actor(requester.tenantId(),decision.get("approver_id").toString(),decision.get("approver_credential_id").toString());credential(approver);
            var permissions=auth.project(approver,requester.tenantId(),a.get("project_id").toString(),"governance:decide",true);
            if(number(permissions,"auth_version")!=number(decision,"approver_auth_version"))throw new ApiException(409,"APPROVER_AUTHORIZATION_CHANGED");
        }
        return p;
    }
    @SuppressWarnings("unchecked") static Map<String,Object> cast(Object value){return (Map<String,Object>)value;}
    @SuppressWarnings("unchecked") static Collection<String> toolSources(Map<String,Object> source){return (Collection<String>)source.get("tool_sources");}
    void audit(String id,String actor,String type,Map<String,Object> detail){db.update("INSERT INTO governance_audit VALUES (?,?,?,?,?,CURRENT_TIMESTAMP(6))",ResourceInput.id("audit"),id,actor,type,ResourceInput.JSON.writeValueAsString(detail));}
    Map<String,Object> view(Actor actor,String id) {
        return tx.execute(s->viewSnapshot(actor,id));
    }
    private Map<String,Object> viewSnapshot(Actor actor,String id) {
        var a=visible(actor,id,false);var approval=approval(id,false);var op=operation(id,false);
        Map<String,Object> view=new LinkedHashMap<>();
        for(String key:List.of("action_id","project_id","requester_id","source_task_id","source_execution_id","source_report_hash","source_artifact_id","config_version","content_hash","expires_at","state","reason_code","late_cancel","created_at"))view.put(key,a.get(key));
        view.put("schema_version","1.0");view.put("payload",payload(a));
        Map<String,Object> decision=new LinkedHashMap<>();for(String k:List.of("approval_id","version","decision","approver_id","decided_at"))decision.put(k,approval.get(k));view.put("approval",decision);
        Map<String,Object> operation=new LinkedHashMap<>();for(String k:List.of("operation_id","state","dispatch_count","issue_number","issue_url","error_code"))operation.put(k,op.get(k));view.put("operation",operation);
        view.put("task_completed","SUCCEEDED".equals(op.get("state")));return view;
    }
}
