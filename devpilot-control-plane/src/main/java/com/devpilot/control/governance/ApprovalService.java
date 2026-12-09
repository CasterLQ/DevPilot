package com.devpilot.control.governance;

import java.util.*;
import com.devpilot.control.persistence.row.PersistenceRows.*;
import com.devpilot.control.security.*;
import org.springframework.stereotype.Service;

@Service
public class ApprovalService {
    final GovernanceStore store;
    public ApprovalService(GovernanceStore store){this.store=store;}
    public Map<String,Object> decide(Actor actor,String approvalId,long version,String hash,String decision) {
        if(!Set.of("APPROVED","REJECTED").contains(decision))throw new ApiException(422,"INVALID_DECISION");
        String id=find(actor,approvalId);
        store.tx.executeWithoutResult(s->{
            var a=store.visible(actor,id,true);var approval=store.approval(id,true);store.credential(actor);
            var p=store.auth.project(actor,actor.tenantId(),a.projectId().toString(),"governance:decide",true);
            if(actor.userId().equals(a.requesterId()))throw new ApiException(403,"SELF_APPROVAL_FORBIDDEN");
            if(!hash.equals(a.contentHash()))throw new ApiException(409,"PREVIEW_HASH_MISMATCH");
            if(decision.equals(approval.decision())&&actor.userId().equals(approval.approverId())&&version+1==approval.version().longValue())return;
            if(!"PENDING_APPROVAL".equals(a.state())||!"PENDING".equals(approval.decision())||version!=approval.version().longValue())throw new ApiException(409,"APPROVAL_VERSION_CONFLICT");
            store.validate(a,false);
            store.mapper.decideApproval(decision,actor.userId(),actor.credentialId(),p.authVersion(),hash,id);
            store.mapper.setActionState(decision.equals("APPROVED")?"APPROVED":"REJECTED",id);
            store.audit(id,actor.userId(),"approval."+decision.toLowerCase(Locale.ROOT),Map.of("expected_version",version,"content_hash",hash));
        });return store.view(actor,id);
    }
    String find(Actor actor,String approvalId){var rows=store.mapper.findApprovalAction(approvalId,actor.tenantId());if(rows.isEmpty())throw new ApiException(404,"NOT_FOUND");return rows.getFirst().actionId().toString();}
    public Map<String,Object> revoke(Actor actor,String approvalId,long version,String hash) {
        String id=find(actor,approvalId);
        store.tx.executeWithoutResult(s->{
            var a=store.visible(actor,id,true);var r=store.approval(id,true);store.credential(actor);
            if(!actor.userId().equals(a.requesterId()))store.auth.project(actor,actor.tenantId(),a.projectId().toString(),"governance:decide",true);
            if(!hash.equals(a.contentHash())||version!=r.version().longValue())throw new ApiException(409,"APPROVAL_VERSION_CONFLICT");
            if(!Set.of("PENDING_APPROVAL","APPROVED").contains(a.state().toString()))throw new ApiException(409,"ACTION_IN_FLIGHT_OR_TERMINAL");
            store.mapper.revokeApproval(id);
            store.mapper.revokeAction(id);store.audit(id,actor.userId(),"approval.revoked",Map.of());
        });return store.view(actor,id);
    }
}
