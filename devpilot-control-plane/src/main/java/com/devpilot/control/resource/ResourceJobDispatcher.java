package com.devpilot.control.resource;

import java.util.*;
import com.devpilot.control.security.*;
import com.devpilot.control.persistence.mapper.ResourceJobMapper;
import com.devpilot.control.persistence.row.PersistenceRows.*;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionTemplate;

@Component
public class ResourceJobDispatcher {
    private final ResourceJobMapper mapper;private final TransactionTemplate tx;private final ResourceEngineClient engine;
    private final ResourceAuthorizationController authority;
    public ResourceJobDispatcher(ResourceJobMapper mapper,TransactionTemplate tx,ResourceEngineClient engine,ResourceAuthorizationController authority) {
        this.mapper=mapper;this.tx=tx;this.engine=engine;this.authority=authority;
    }
    @Scheduled(fixedDelay=1000)
    @SuppressWarnings("unchecked")
    public void tick() {
        String claim=UUID.randomUUID().toString();
        var row=tx.execute(s->{
            var rows=mapper.claimableResourceJob();
            if(rows.isEmpty()) return null;
            var item=rows.getFirst();
            mapper.claimResourceJob(claim,item.jobId());
            return item;
        });
        if(row==null) return;
        String job=row.jobId().toString();
        Map<String,Object> command=ResourceInput.JSON.readValue(row.payload().toString(),Map.class);
        try {
            authority.authorize(command);
            var state=engine.call("job",command,Map.of());
            String status=state.get("status").toString();
            if(status.equals("READY")) {
                var result=(Map<String,Object>)state.get("result");
                tx.executeWithoutResult(s->{
                    if(mapper.lockResourceClaim(job,claim).isEmpty()) return;
                    var project=mapper.lockResourceProject(java.util.Objects.toString(command.get("tenant_id"),null),java.util.Objects.toString(command.get("project_id"),null));
                    authority.authorize(command);
                    if(((Number)result.get("config_version")).longValue()!=((Number)command.get("target_version")).longValue()) throw new ApiException(409,"RESOURCE_VERSION_MISMATCH");
                    for(var document:(List<Map<String,Object>>)command.get("documents")) {
                        mapper.publishDocument(java.util.Objects.toString(command.get("tenant_id"),null),java.util.Objects.toString(command.get("project_id"),null),java.util.Objects.toString(document.get("filename"),null),java.util.Objects.toString(document.get("content_hash"),null),(Number)(document.get("size_bytes")));
                    }
                    mapper.publishProject((Number)(command.get("target_version")),java.util.Objects.toString(result.get("knowledge_version"),null),java.util.Objects.toString(command.get("tenant_id"),null),java.util.Objects.toString(command.get("project_id"),null),project.configVersion());
                    mapper.succeedResourceJob(ResourceInput.JSON.writeValueAsString(result),job);
                    mapper.completeResourceOutbox(job);
                });
            } else if(status.equals("FAILED")) fail(job,claim,state.getOrDefault("error_code","INDEX_BUILD_FAILED").toString());
            else {
                mapper.runResourceJob(job);
                release(job,claim);
            }
        } catch(ApiException error) {
            if(error.status()==503) release(job,claim); else fail(job,claim,error.getMessage());
        } catch(org.springframework.dao.DataAccessException error) { release(job,claim); }
    }
    void release(String job,String claim) {
        mapper.releaseResourceJob(job,claim);
    }
    void fail(String job,String claim,String error) {
        tx.executeWithoutResult(s->{
            if(mapper.finishResourceClaim(job,claim)==1)
                mapper.failResourceJob(error,job);
        });
    }
}
