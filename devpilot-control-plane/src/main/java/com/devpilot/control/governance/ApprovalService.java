package com.devpilot.control.governance;

import java.util.*;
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
            var p=store.auth.project(actor,actor.tenantId(),a.get("project_id").toString(),"governance:decide",true);
            if(actor.userId().equals(a.get("requester_id")))throw new ApiException(403,"SELF_APPROVAL_FORBIDDEN");
            if(!hash.equals(a.get("content_hash")))throw new ApiException(409,"PREVIEW_HASH_MISMATCH");
            if(decision.equals(approval.get("decision"))&&actor.userId().equals(approval.get("approver_id"))&&version+1==GovernanceStore.number(approval,"version"))return;
            if(!"PENDING_APPROVAL".equals(a.get("state"))||!"PENDING".equals(approval.get("decision"))||version!=GovernanceStore.number(approval,"version"))throw new ApiException(409,"APPROVAL_VERSION_CONFLICT");
            store.validate(a,false);
            store.db.update("UPDATE approval_record SET decision=?,version=version+1,approver_id=?,approver_credential_id=?,approver_auth_version=?,approved_hash=?,decided_at=CURRENT_TIMESTAMP(6) WHERE action_id=?",decision,actor.userId(),actor.credentialId(),p.get("auth_version"),hash,id);
            store.db.update("UPDATE governed_action SET state=? WHERE action_id=?",decision.equals("APPROVED")?"APPROVED":"REJECTED",id);
            store.audit(id,actor.userId(),"approval."+decision.toLowerCase(Locale.ROOT),Map.of("expected_version",version,"content_hash",hash));
        });return store.view(actor,id);
    }
    String find(Actor actor,String approvalId){var rows=store.db.queryForList("SELECT a.action_id FROM approval_record r JOIN governed_action a ON a.action_id=r.action_id WHERE r.approval_id=? AND a.tenant_id=?",approvalId,actor.tenantId());if(rows.isEmpty())throw new ApiException(404,"NOT_FOUND");return rows.getFirst().get("action_id").toString();}
    public Map<String,Object> revoke(Actor actor,String approvalId,long version,String hash) {
        String id=find(actor,approvalId);
        store.tx.executeWithoutResult(s->{
            var a=store.visible(actor,id,true);var r=store.approval(id,true);store.credential(actor);
            if(!actor.userId().equals(a.get("requester_id")))store.auth.project(actor,actor.tenantId(),a.get("project_id").toString(),"governance:decide",true);
            if(!hash.equals(a.get("content_hash"))||version!=GovernanceStore.number(r,"version"))throw new ApiException(409,"APPROVAL_VERSION_CONFLICT");
            if(!Set.of("PENDING_APPROVAL","APPROVED").contains(a.get("state").toString()))throw new ApiException(409,"ACTION_IN_FLIGHT_OR_TERMINAL");
            store.db.update("UPDATE approval_record SET decision='REVOKED',version=version+1 WHERE action_id=?",id);
            store.db.update("UPDATE governed_action SET state='REVOKED',reason_code='approval_revoked' WHERE action_id=?",id);store.audit(id,actor.userId(),"approval.revoked",Map.of());
        });return store.view(actor,id);
    }
}
