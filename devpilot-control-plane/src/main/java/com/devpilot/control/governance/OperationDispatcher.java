package com.devpilot.control.governance;

import org.springframework.core.env.Environment;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import com.devpilot.control.security.ApiException;

@Component
public class OperationDispatcher {
    private final OperationService operations; private final boolean automatic;
    public OperationDispatcher(OperationService operations,Environment env){this.operations=operations;automatic=env.getProperty("DEVPILOT_GOVERNANCE_AUTODISPATCH",Boolean.class,true);}
    @Scheduled(fixedDelay=2000) public void tick(){
        if(!automatic||!operations.writer.enabled()||operations.writer.repositories().isEmpty())return;
        var repositories=operations.writer.repositories();
        String placeholders=String.join(",",java.util.Collections.nCopies(repositories.size(),"?"));
        // Eligibility is filtered before LIMIT. Order by the ledger so unsuccessful GET checks rotate too.
        String query="SELECT a.action_id FROM governed_action a JOIN operation_ledger o ON a.action_id=o.action_id "+
            "WHERE a.state IN ('APPROVED','DISPATCHING','UNKNOWN') AND (o.claim_until IS NULL OR o.claim_until<=CURRENT_TIMESTAMP(6)) "+
            "AND JSON_UNQUOTE(JSON_EXTRACT(a.payload,'$.repository')) IN ("+placeholders+") ORDER BY o.updated_at,a.action_id LIMIT 5";
        for(var item:operations.store.db.queryForList(query,repositories.toArray())){
            try{operations.advanceInternal(item.get("action_id").toString(),false,null);}
            catch(ApiException|org.springframework.dao.DataAccessException error){/* Durable state remains available for the next tick or operator. */}
        }
    }
}
