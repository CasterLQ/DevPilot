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
        // Eligibility is filtered before LIMIT. Order by the ledger so unsuccessful GET checks rotate too.
        for(var item:operations.store.mapper.eligibleActions(repositories)){
            try{operations.advanceInternal(item.actionId(),false,null);}
            catch(ApiException|org.springframework.dao.DataAccessException error){/* Durable state remains available for the next tick or operator. */}
        }
    }
}
