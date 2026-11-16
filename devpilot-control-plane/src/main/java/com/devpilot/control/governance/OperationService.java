package com.devpilot.control.governance;

import java.util.*;
import com.devpilot.control.integration.github.*;
import com.devpilot.control.security.*;
import org.springframework.stereotype.Service;
import org.springframework.core.env.Environment;

@Service
public class OperationService {
    final GovernanceStore store; final GitHubIssueWriter writer; final GitHubIssueReconciler reconciler; final int claimSeconds;
    public OperationService(GovernanceStore store,GitHubIssueWriter writer,GitHubIssueReconciler reconciler,Environment env){this.store=store;this.writer=writer;this.reconciler=reconciler;claimSeconds=Math.clamp(env.getProperty("DEVPILOT_GOVERNANCE_CLAIM_SECONDS",Integer.class,30),2,300);}
    record Dispatch(String id,String claim,boolean post,Map<String,Object> payload,Long number) {}
    public Map<String,Object> advance(Actor actor,String id,boolean onlyReconcile,Long number) {
        store.visible(actor,id,false);
        if(!onlyReconcile&&!actor.userId().equals(store.action(id,false).get("requester_id")))throw new ApiException(404,"NOT_FOUND");
        advanceInternal(id,onlyReconcile,number);
        return store.view(actor,id);
    }
    void advanceInternal(String id,boolean onlyReconcile,Long number) {
        Dispatch dispatch=store.tx.execute(s->{
            var a=store.action(id,true);var approval=store.approval(id,true);var op=store.operation(id,true);
            String state=op.get("state").toString();boolean post=state.equals("PREPARED");
            if(Set.of("SUCCEEDED","FAILED").contains(state))return null;
            if(onlyReconcile&&post)throw new ApiException(409,"OPERATION_NOT_DISPATCHED");
            if(post) {
                if(!Set.of("PENDING_APPROVAL","APPROVED").contains(a.get("state").toString()))return null;
                if(ActionSnapshot.expired(a.get("expired"))){stop(id,"EXPIRED","approval_expired");return null;}
                if(!"APPROVED".equals(a.get("state")))return null;
                try{store.validate(a,true);}
                catch(ApiException e){if(e.status()>=500)throw e;stop(id,"FAILED",e.getMessage());return null;}
            }
            var payload=store.payload(a);writer.require(payload.get("repository").toString());
            if(op.get("claim_until")!=null&&store.db.queryForObject("SELECT claim_until>CURRENT_TIMESTAMP(6) FROM operation_ledger WHERE action_id=?",Boolean.class,id))return null;
            String claim=UUID.randomUUID().toString();
            if(post){
                // Single transaction: recheck authority -> mint/consume permit -> durable dispatch fence.
                int consumed=store.db.update("""
                    UPDATE operation_ledger SET permit_id=?,consumed_at=CURRENT_TIMESTAMP(6),dispatch_count=1,state='DISPATCHING',
                     claim_token=?,claim_until=TIMESTAMPADD(SECOND,?,CURRENT_TIMESTAMP(6))
                    WHERE action_id=? AND state='PREPARED' AND consumed_at IS NULL AND EXISTS (
                      SELECT 1 FROM governed_action a JOIN approval_record r ON a.action_id=r.action_id
                      JOIN access_credential req ON req.credential_id=a.requester_credential_id
                      JOIN access_credential rev ON rev.credential_id=r.approver_credential_id
                      WHERE a.action_id=? AND a.expires_at>CURRENT_TIMESTAMP(6)
                       AND req.enabled AND rev.enabled
                       AND (req.expires_at IS NULL OR req.expires_at>CURRENT_TIMESTAMP(6))
                       AND (rev.expires_at IS NULL OR rev.expires_at>CURRENT_TIMESTAMP(6)))
                    """,UUID.randomUUID().toString(),claim,claimSeconds,id,id);
                if(consumed!=1){
                    boolean expired=Boolean.TRUE.equals(store.db.queryForObject("SELECT expires_at<=CURRENT_TIMESTAMP(6) FROM governed_action WHERE action_id=?",Boolean.class,id));
                    stop(id,expired?"EXPIRED":"FAILED",expired?"approval_expired":"credential_expired");return null;
                }
                store.db.update("UPDATE approval_record SET decision='CONSUMED',version=version+1 WHERE action_id=?",id);
                store.db.update("UPDATE governed_action SET state='DISPATCHING' WHERE action_id=?",id);
                store.audit(id,"java-dispatcher","operation.dispatching",Map.of("dispatch_count",1,"content_hash",a.get("content_hash")));
            }else{
                if(!ActionSnapshot.hash(payload).equals(a.get("content_hash")))throw new ApiException(409,"ACTION_HASH_CHANGED");
                store.db.update("UPDATE operation_ledger SET state='UNKNOWN',claim_token=?,claim_until=TIMESTAMPADD(SECOND,?,CURRENT_TIMESTAMP(6)) WHERE action_id=?",claim,claimSeconds,id);
                store.db.update("UPDATE governed_action SET state='UNKNOWN' WHERE action_id=?",id);
                store.audit(id,"java-reconciler","operation.reconciliation_started",Map.of());
            }
            return new Dispatch(id,claim,post,payload,number);
        });
        if(dispatch==null)return;
        // No network operation holds a database transaction or retries a consumed POST.
        var result=dispatch.post()?writer.post(dispatch.payload()):reconciler.reconcile(dispatch.payload(),dispatch.number());
        store.tx.executeWithoutResult(s->{
            store.action(id,true);var op=store.operation(id,true);
            if(!dispatch.claim().equals(op.get("claim_token"))||"SUCCEEDED".equals(op.get("state")))return;
            store.db.update("UPDATE operation_ledger SET state=?,issue_number=?,issue_url=?,error_code=?,claim_token=NULL,claim_until=NULL WHERE action_id=?",result.state(),result.number(),result.url(),result.error(),id);
            store.db.update("UPDATE governed_action SET state=?,reason_code=? WHERE action_id=?",result.state(),result.error(),id);
            store.audit(id,dispatch.post()?"java-writer":"java-reconciler","operation."+result.state().toLowerCase(Locale.ROOT),Map.of("operation_state",result.state()));
        });
    }
    void stop(String id,String state,String reason) {
        store.db.update("UPDATE governed_action SET state=?,reason_code=? WHERE action_id=?",state,reason,id);
        store.db.update("UPDATE approval_record SET decision=?,version=version+1 WHERE action_id=? AND decision IN ('PENDING','APPROVED')",state.equals("EXPIRED")?"EXPIRED":"REVOKED",id);
        store.audit(id,"java-dispatcher","action.invalidated",Map.of("state",state,"reason_code",reason));
    }
    public Map<String,Object> cancel(Actor actor,String id){
        store.tx.executeWithoutResult(s->{
            var a=store.visible(actor,id,true);store.credential(actor);
            if(!actor.userId().equals(a.get("requester_id")))throw new ApiException(404,"NOT_FOUND");
            if(Set.of("DISPATCHING","UNKNOWN").contains(a.get("state").toString())){
                store.db.update("UPDATE governed_action SET late_cancel=true WHERE action_id=?",id);store.audit(id,actor.userId(),"action.late_cancel",Map.of("in_flight",true));
            }else if(Set.of("PENDING_APPROVAL","APPROVED").contains(a.get("state").toString())){
                stop(id,"CANCELLED","cancelled_before_dispatch");store.audit(id,actor.userId(),"action.cancelled",Map.of());
            }
        });return store.view(actor,id);
    }
}
