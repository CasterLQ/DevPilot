package com.devpilot.control.governance;

import java.util.*;
import com.devpilot.control.persistence.row.PersistenceRows.*;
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
        if(!onlyReconcile&&!actor.userId().equals(store.action(id,false).requesterId()))throw new ApiException(404,"NOT_FOUND");
        advanceInternal(id,onlyReconcile,number);
        return store.view(actor,id);
    }
    void advanceInternal(String id,boolean onlyReconcile,Long number) {
        Dispatch dispatch=store.tx.execute(s->{
            var a=store.action(id,true);var approval=store.approval(id,true);var op=store.operation(id,true);
            String state=op.state().toString();boolean post=state.equals("PREPARED");
            if(Set.of("SUCCEEDED","FAILED").contains(state))return null;
            if(onlyReconcile&&post)throw new ApiException(409,"OPERATION_NOT_DISPATCHED");
            if(post) {
                if(!Set.of("PENDING_APPROVAL","APPROVED").contains(a.state().toString()))return null;
                if(ActionSnapshot.expired(a.expired())){stop(id,"EXPIRED","approval_expired");return null;}
                if(!"APPROVED".equals(a.state()))return null;
                try{store.validate(a,true);}
                catch(ApiException e){if(e.status()>=500)throw e;stop(id,"FAILED",e.getMessage());return null;}
            }
            var payload=store.payload(a);writer.require(payload.get("repository").toString());
            if(op.claimUntil()!=null&&store.mapper.claimActive(id))return null;
            String claim=UUID.randomUUID().toString();
            if(post){
                // Single transaction: recheck authority -> mint/consume permit -> durable dispatch fence.
                int consumed=store.mapper.consumePermit(UUID.randomUUID().toString(),claim,claimSeconds,id,id);
                if(consumed!=1){
                    boolean expired=Boolean.TRUE.equals(store.mapper.actionExpired(id));
                    stop(id,expired?"EXPIRED":"FAILED",expired?"approval_expired":"credential_expired");return null;
                }
                store.mapper.consumeApproval(id);
                store.mapper.markActionDispatching(id);
                store.audit(id,"java-dispatcher","operation.dispatching",Map.of("dispatch_count",1,"content_hash",a.contentHash()));
            }else{
                if(!ActionSnapshot.hash(payload).equals(a.contentHash()))throw new ApiException(409,"ACTION_HASH_CHANGED");
                store.mapper.claimReconciliation(claim,claimSeconds,id);
                store.mapper.markActionUnknown(id);
                store.audit(id,"java-reconciler","operation.reconciliation_started",Map.of());
            }
            return new Dispatch(id,claim,post,payload,number);
        });
        if(dispatch==null)return;
        // No network operation holds a database transaction or retries a consumed POST.
        var result=dispatch.post()?writer.post(dispatch.payload()):reconciler.reconcile(dispatch.payload(),dispatch.number());
        store.tx.executeWithoutResult(s->{
            store.action(id,true);var op=store.operation(id,true);
            if(!dispatch.claim().equals(op.claimToken())||"SUCCEEDED".equals(op.state()))return;
            store.mapper.finishOperation(result.state(),result.number(),result.url(),result.error(),id);
            store.mapper.finishAction(result.state(),result.error(),id);
            store.audit(id,dispatch.post()?"java-writer":"java-reconciler","operation."+result.state().toLowerCase(Locale.ROOT),Map.of("operation_state",result.state()));
        });
    }
    void stop(String id,String state,String reason) {
        store.mapper.finishAction(state,reason,id);
        store.mapper.invalidateApproval(state.equals("EXPIRED")?"EXPIRED":"REVOKED",id);
        store.audit(id,"java-dispatcher","action.invalidated",Map.of("state",state,"reason_code",reason));
    }
    public Map<String,Object> cancel(Actor actor,String id){
        store.tx.executeWithoutResult(s->{
            var a=store.visible(actor,id,true);store.credential(actor);
            if(!actor.userId().equals(a.requesterId()))throw new ApiException(404,"NOT_FOUND");
            if(Set.of("DISPATCHING","UNKNOWN").contains(a.state().toString())){
                store.mapper.markLateCancel(id);store.audit(id,actor.userId(),"action.late_cancel",Map.of("in_flight",true));
            }else if(Set.of("PENDING_APPROVAL","APPROVED").contains(a.state().toString())){
                stop(id,"CANCELLED","cancelled_before_dispatch");store.audit(id,actor.userId(),"action.cancelled",Map.of());
            }
        });return store.view(actor,id);
    }
}
