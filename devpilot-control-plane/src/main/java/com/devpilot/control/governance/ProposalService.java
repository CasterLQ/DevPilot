package com.devpilot.control.governance;

import java.sql.Timestamp;
import java.time.Instant;
import java.util.*;
import com.devpilot.control.resource.ResourceInput;
import com.devpilot.control.security.*;
import org.springframework.stereotype.Service;
import org.springframework.core.env.Environment;

@Service
public class ProposalService {
    final GovernanceStore store; final long ttl;
    public ProposalService(GovernanceStore store,Environment env){this.store=store;ttl=Math.clamp(env.getProperty("DEVPILOT_APPROVAL_TTL_SECONDS",Long.class,86400L),1,86400);}
    public Map<String,Object> propose(Actor actor,String task,String key) {
        if(key==null||!key.matches("[A-Za-z0-9][A-Za-z0-9._:-]{0,127}"))throw new ApiException(400,"INVALID_IDEMPOTENCY_KEY");
        String id=store.tx.execute(s->{
            store.credential(actor);
            var tasks=store.db.queryForList("SELECT project_id FROM analysis_task WHERE task_id=? AND tenant_id=? AND requester_id=?",task,actor.tenantId(),actor.userId());
            if(tasks.size()!=1)throw new ApiException(404,"NOT_FOUND");String project=tasks.getFirst().get("project_id").toString();
            var p=store.auth.project(actor,actor.tenantId(),project,"governance:propose",true);
            var replay=store.db.queryForList("SELECT action_id,source_task_id FROM governed_action WHERE tenant_id=? AND project_id=? AND requester_id=? AND request_key=?",actor.tenantId(),project,actor.userId(),key);
            if(!replay.isEmpty()){if(!task.equals(replay.getFirst().get("source_task_id")))throw new ApiException(409,"IDEMPOTENCY_CONFLICT");return replay.getFirst().get("action_id").toString();}
            var source=store.source(actor,task,p,true);
            String action=ResourceInput.id("action"),approval=ResourceInput.id("approval"),operation=ResourceInput.id("operation");
            var payload=ActionSnapshot.from(GovernanceStore.cast(source.get("report")),Objects.toString(p.get("repository_ref"),""),operation,GovernanceStore.toolSources(source));
            store.db.update("""
                INSERT INTO governed_action(action_id,tenant_id,project_id,requester_id,requester_credential_id,requester_auth_version,config_version,
                 source_task_id,source_execution_id,source_report_hash,source_artifact_id,request_key,payload,content_hash,expires_at)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,action,actor.tenantId(),project,actor.userId(),actor.credentialId(),p.get("auth_version"),p.get("config_version"),task,source.get("execution_id"),source.get("sha256"),source.get("artifact_id"),key,ResourceInput.JSON.writeValueAsString(payload),ActionSnapshot.hash(payload),Timestamp.from(Instant.now().plusSeconds(ttl)));
            store.db.update("INSERT INTO approval_record(approval_id,action_id) VALUES (?,?)",approval,action);
            store.db.update("INSERT INTO operation_ledger(operation_id,action_id) VALUES (?,?)",operation,action);
            store.audit(action,actor.userId(),"action.proposed",Map.of("content_hash",ActionSnapshot.hash(payload),"source_report_hash",source.get("sha256")));
            return action;
        });return store.view(actor,id);
    }
    public Map<String,Object> get(Actor actor,String id){return store.view(actor,id);}
    public Map<String,Object> page(Actor actor,String project,int limit,int offset,String source,String state,boolean approvals) {
        ResourceInput.page(limit,offset);var p=store.auth.project(actor,actor.tenantId(),project,"governance:read",false);
        String where="tenant_id=? AND project_id=?";List<Object> args=new ArrayList<>(List.of(actor.tenantId(),project));
        if(!"ADMIN".equals(p.get("role"))){where+=" AND requester_id=?";args.add(actor.userId());}
        if(approvals){where+=" AND requester_id<>?";args.add(actor.userId());}
        if(source!=null){if(source.length()>128)throw new ApiException(422,"INVALID_SOURCE_TASK");where+=" AND source_task_id=?";args.add(source);}
        if(state!=null){if(!Set.of("PENDING_APPROVAL","APPROVED","DISPATCHING","UNKNOWN","SUCCEEDED","FAILED","REJECTED","REVOKED","EXPIRED","CANCELLED").contains(state))throw new ApiException(422,"INVALID_STATE");where+=" AND state=?";args.add(state);}
        int total=store.db.queryForObject("SELECT COUNT(*) FROM governed_action WHERE "+where,Integer.class,args.toArray());args.add(limit);args.add(offset);
        var rows=store.db.queryForList("SELECT action_id FROM governed_action WHERE "+where+" ORDER BY created_at DESC,action_id DESC LIMIT ? OFFSET ?",args.toArray());
        return Map.of("items",rows.stream().map(r->store.view(actor,r.get("action_id").toString())).toList(),"total",total,"limit",limit,"offset",offset);
    }
    public Map<String,Object> audit(Actor actor,String id,int limit,int offset){store.visible(actor,id,false);ResourceInput.page(limit,offset);return Map.of("items",store.db.queryForList("SELECT audit_id,actor_id,event_type,detail,created_at FROM governance_audit WHERE action_id=? ORDER BY created_at,audit_id LIMIT ? OFFSET ?",id,limit,offset),"total",store.db.queryForObject("SELECT COUNT(*) FROM governance_audit WHERE action_id=?",Integer.class,id),"limit",limit,"offset",offset);}
}
