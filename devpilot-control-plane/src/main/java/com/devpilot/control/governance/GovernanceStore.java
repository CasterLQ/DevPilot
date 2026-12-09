package com.devpilot.control.governance;

import java.util.*;
import java.security.*;
import com.devpilot.control.project.AuthorizationService;
import com.devpilot.control.resource.ResourceInput;
import com.devpilot.control.security.*;
import com.devpilot.control.persistence.mapper.GovernanceMapper;
import com.devpilot.control.persistence.row.PersistenceRows.*;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionTemplate;

@Component
public class GovernanceStore {
    final GovernanceMapper mapper; final TransactionTemplate tx; final AuthorizationService auth; final CredentialService credentials;
    public GovernanceStore(GovernanceMapper mapper,TransactionTemplate tx,AuthorizationService auth,CredentialService credentials) {
        this.mapper=mapper;this.tx=tx;this.auth=auth;this.credentials=credentials;
    }
    void credential(Actor actor) {
        if(mapper.lockCredential(actor.credentialId(),actor.tenantId(),actor.userId()).isEmpty()) throw new ApiException(401,"UNAUTHENTICATED");
        credentials.requireActive(actor);
    }
    GovernedActionRow action(String id,boolean lock) {
        var rows=mapper.findAction(id,lock);
        if(rows.isEmpty()) throw new ApiException(404,"NOT_FOUND");return rows.getFirst();
    }
    ApprovalRow approval(String id,boolean lock) {return mapper.findApproval(id,lock);}
    OperationRow operation(String id,boolean lock) {return mapper.findOperation(id,lock);}
    GovernedActionRow visible(Actor actor,String id,boolean lock) {
        var a=action(id,lock);auth.project(actor,a.tenantId().toString(),a.projectId().toString(),"governance:read",lock);
        if(!actor.userId().equals(a.requesterId())&&!auth.project(actor,actor.tenantId(),a.projectId().toString(),"governance:read",lock).role().equals("ADMIN")) throw new ApiException(404,"NOT_FOUND");
        return a;
    }
    @SuppressWarnings("unchecked") Map<String,Object> payload(GovernedActionRow action) {return ResourceInput.JSON.readValue(action.payload().toString(),Map.class);}
    static String digest(byte[] bytes) {
        try {return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));}
        catch(NoSuchAlgorithmException e){throw new IllegalStateException(e);}
    }
    @SuppressWarnings("unchecked") Map<String,Object> source(Actor actor,String task,ProjectAccessRow project,boolean lock) {
        var rows=mapper.findSourceTask(task,actor.tenantId(),actor.userId(),project.projectId(),lock);
        if(rows.size()!=1) throw new ApiException(404,"NOT_FOUND");var t=rows.getFirst();
        if(!"SUCCEEDED".equals(t.lifecycle())||!Boolean.TRUE.equals(t.taskCompleted())||!"completed".equals(t.outcome())) throw new ApiException(409,"COMPLETED_SOURCE_REQUIRED");
        var reports=mapper.findSourceReport(t.executionId(),lock);
        if(reports.size()!=1)throw new ApiException(409,"SOURCE_REPORT_UNAVAILABLE");var r=reports.getFirst();
        byte[] bytes=(byte[])r.body();var reference=ResourceInput.JSON.readTree(r.artifactRef().toString());
        String sha=digest(bytes);
        if(!reference.path("sha256").asString().equals(sha)||reference.path("size_bytes").asLong()!=bytes.length) throw new ApiException(409,"SOURCE_REPORT_CHANGED");
        byte[] wire=mapper.originalCommand(task).payload();
        var original=ResourceInput.JSON.readTree(wire).path("payload");
        if(project.configVersion().longValue()!=original.path("project_config_version").asLong()||!Objects.equals(project.repositoryRef(),original.path("repository_ref").asString())||Boolean.TRUE.equals(project.knowledgeBlocked())) throw new ApiException(409,"SOURCE_CONFIG_CHANGED");
        if(mapper.countRevokedGrant(t.executionId())>0) throw new ApiException(409,"SOURCE_REVOKED");
        var report=ResourceInput.JSON.readValue(bytes,Map.class);
        if(!t.executionId().equals(report.get("execution_id"))) throw new ApiException(409,"SOURCE_EXECUTION_MISMATCH");
        Set<String> refs=new HashSet<>();
        for(var event:mapper.sourceToolEvents(t.executionId())) {
            var payload=ResourceInput.JSON.readTree(event.payload().toString()).path("payload");
            for(var ref:payload.path("source_refs"))if(ref.isString())refs.add(ref.asString());
        }
        return Map.of("report",report,"sha256",sha,"execution_id",t.executionId(),"artifact_id",reference.path("artifact_id").asString(),"tool_sources",refs);
    }
    ProjectAccessRow validate(GovernedActionRow a,boolean approverRequired) {
        Actor requester=new Actor(a.tenantId().toString(),a.requesterId().toString(),a.requesterCredentialId().toString());
        credential(requester);
        var p=auth.project(requester,requester.tenantId(),a.projectId().toString(),"governance:propose",true);
        if(p.authVersion().longValue()!=a.requesterAuthVersion().longValue()||p.configVersion().longValue()!=a.configVersion().longValue()) throw new ApiException(409,"AUTHORIZATION_OR_CONFIG_CHANGED");
        if(ActionSnapshot.expired(a.expired())) throw new ApiException(409,"APPROVAL_EXPIRED");
        if(!ActionSnapshot.hash(payload(a)).equals(a.contentHash())) throw new ApiException(409,"ACTION_HASH_CHANGED");
        var s=source(requester,a.sourceTaskId().toString(),p,true);
        if(!Objects.equals(s.get("sha256"),a.sourceReportHash())||!Objects.equals(s.get("execution_id"),a.sourceExecutionId())||!Objects.equals(s.get("artifact_id"),a.sourceArtifactId()))throw new ApiException(409,"SOURCE_REPORT_CHANGED");
        var derived=ActionSnapshot.from(cast(s.get("report")),p.repositoryRef().toString(),operation(a.actionId().toString(),false).operationId().toString(),toolSources(s));
        if(!ActionSnapshot.hash(derived).equals(a.contentHash()))throw new ApiException(409,"ACTION_SOURCE_CHANGED");
        if(approverRequired) {
            var decision=approval(a.actionId().toString(),true);
            if(!"APPROVED".equals(decision.decision())||requester.userId().equals(decision.approverId())) throw new ApiException(409,"APPROVAL_REQUIRED");
            if(!a.contentHash().equals(decision.approvedHash()))throw new ApiException(409,"APPROVED_SNAPSHOT_CHANGED");
            Actor approver=new Actor(requester.tenantId(),decision.approverId().toString(),decision.approverCredentialId().toString());credential(approver);
            var permissions=auth.project(approver,requester.tenantId(),a.projectId().toString(),"governance:decide",true);
            if(permissions.authVersion().longValue()!=decision.approverAuthVersion().longValue())throw new ApiException(409,"APPROVER_AUTHORIZATION_CHANGED");
        }
        return p;
    }
    @SuppressWarnings("unchecked") static Map<String,Object> cast(Object value){return (Map<String,Object>)value;}
    @SuppressWarnings("unchecked") static Collection<String> toolSources(Map<String,Object> source){return (Collection<String>)source.get("tool_sources");}
    void audit(String id,String actor,String type,Map<String,Object> detail){mapper.insertGovernanceAudit(ResourceInput.id("audit"),id,actor,type,ResourceInput.JSON.writeValueAsString(detail));}
    Map<String,Object> view(Actor actor,String id) {
        return tx.execute(s->viewSnapshot(actor,id));
    }
    private Map<String,Object> viewSnapshot(Actor actor,String id) {
        var a=visible(actor,id,false);var approval=approval(id,false);var op=operation(id,false);
        Map<String,Object> view=new LinkedHashMap<>();
        for(String key:List.of("action_id","project_id","requester_id","source_task_id","source_execution_id","source_report_hash","source_artifact_id","config_version","content_hash","expires_at","state","reason_code","late_cancel","created_at"))view.put(key,a.view().get(key));
        view.put("schema_version","1.0");view.put("payload",payload(a));
        Map<String,Object> decision=new LinkedHashMap<>();for(String k:List.of("approval_id","version","decision","approver_id","decided_at"))decision.put(k,approval.view().get(k));view.put("approval",decision);
        Map<String,Object> operation=new LinkedHashMap<>();for(String k:List.of("operation_id","state","dispatch_count","issue_number","issue_url","error_code"))operation.put(k,op.view().get(k));view.put("operation",operation);
        view.put("task_completed","SUCCEEDED".equals(op.state()));return view;
    }
}
