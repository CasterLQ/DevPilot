package com.devpilot.control.governance;

import java.sql.Timestamp;
import java.time.Instant;
import java.util.*;
import com.devpilot.control.persistence.row.PersistenceRows.*;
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
            var tasks=store.mapper.findSourceProject(task,actor.tenantId(),actor.userId());
            if(tasks.size()!=1)throw new ApiException(404,"NOT_FOUND");String project=tasks.getFirst().projectId().toString();
            var p=store.auth.project(actor,actor.tenantId(),project,"governance:propose",true);
            var replay=store.mapper.findProposalReplay(actor.tenantId(),project,actor.userId(),key);
            if(!replay.isEmpty()){if(!task.equals(replay.getFirst().sourceTaskId()))throw new ApiException(409,"IDEMPOTENCY_CONFLICT");return replay.getFirst().actionId().toString();}
            var source=store.source(actor,task,p,true);
            String action=ResourceInput.id("action"),approval=ResourceInput.id("approval"),operation=ResourceInput.id("operation");
            var payload=ActionSnapshot.from(GovernanceStore.cast(source.get("report")),Objects.toString(p.repositoryRef(),""),operation,GovernanceStore.toolSources(source));
            store.mapper.insertAction(action,actor.tenantId(),project,actor.userId(),actor.credentialId(),p.authVersion(),p.configVersion(),task,java.util.Objects.toString(source.get("execution_id"),null),java.util.Objects.toString(source.get("sha256"),null),java.util.Objects.toString(source.get("artifact_id"),null),key,ResourceInput.JSON.writeValueAsString(payload),ActionSnapshot.hash(payload),Timestamp.from(Instant.now().plusSeconds(ttl)));
            store.mapper.insertApproval(approval,action);
            store.mapper.insertOperation(operation,action);
            store.audit(action,actor.userId(),"action.proposed",Map.of("content_hash",ActionSnapshot.hash(payload),"source_report_hash",source.get("sha256")));
            return action;
        });return store.view(actor,id);
    }
    public Map<String,Object> get(Actor actor,String id){return store.view(actor,id);}
    public Map<String,Object> page(Actor actor,String project,int limit,int offset,String source,String state,boolean approvals) {
        ResourceInput.page(limit,offset);var p=store.auth.project(actor,actor.tenantId(),project,"governance:read",false);
        if(source!=null&&source.length()>128)throw new ApiException(422,"INVALID_SOURCE_TASK");
        if(state!=null&&!Set.of("PENDING_APPROVAL","APPROVED","DISPATCHING","UNKNOWN","SUCCEEDED","FAILED","REJECTED","REVOKED","EXPIRED","CANCELLED").contains(state))throw new ApiException(422,"INVALID_STATE");
        var query=new ActionQuery(actor.tenantId(),project,actor.userId(),"ADMIN".equals(p.role()),approvals,source,state,limit,offset);
        int total=store.mapper.countActions(query);
        var rows=store.mapper.listActions(query);
        return Map.of("items",rows.stream().map(r->store.view(actor,r.actionId().toString())).toList(),"total",total,"limit",limit,"offset",offset);
    }
    public Map<String,Object> audit(Actor actor,String id,int limit,int offset){store.visible(actor,id,false);ResourceInput.page(limit,offset);return Map.of("items",store.mapper.listAudit(id,limit,offset),"total",store.mapper.countAudit(id),"limit",limit,"offset",offset);}
}
