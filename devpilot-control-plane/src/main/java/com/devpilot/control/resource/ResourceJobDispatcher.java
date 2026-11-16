package com.devpilot.control.resource;

import java.util.*;
import com.devpilot.control.security.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionTemplate;

@Component
public class ResourceJobDispatcher {
    private final JdbcTemplate db;private final TransactionTemplate tx;private final ResourceEngineClient engine;
    private final ResourceAuthorizationController authority;
    public ResourceJobDispatcher(JdbcTemplate db,TransactionTemplate tx,ResourceEngineClient engine,ResourceAuthorizationController authority) {
        this.db=db;this.tx=tx;this.engine=engine;this.authority=authority;
    }
    @Scheduled(fixedDelay=1000)
    @SuppressWarnings("unchecked")
    public void tick() {
        String claim=UUID.randomUUID().toString();
        var row=tx.execute(s->{
            var rows=db.queryForList("SELECT * FROM resource_outbox WHERE status='PENDING' AND available_at<=CURRENT_TIMESTAMP(6) AND (claim_until IS NULL OR claim_until<CURRENT_TIMESTAMP(6)) LIMIT 1 FOR UPDATE SKIP LOCKED");
            if(rows.isEmpty()) return null;
            var item=rows.getFirst();
            db.update("UPDATE resource_outbox SET claim_token=?,claim_until=TIMESTAMPADD(SECOND,30,CURRENT_TIMESTAMP(6)),attempts=attempts+1 WHERE job_id=?",claim,item.get("job_id"));
            return item;
        });
        if(row==null) return;
        String job=row.get("job_id").toString();
        Map<String,Object> command=ResourceInput.JSON.readValue(row.get("payload").toString(),Map.class);
        try {
            authority.authorize(command);
            var state=engine.call("job",command,Map.of());
            String status=state.get("status").toString();
            if(status.equals("READY")) {
                var result=(Map<String,Object>)state.get("result");
                tx.executeWithoutResult(s->{
                    if(db.queryForList("SELECT job_id FROM resource_outbox WHERE job_id=? AND claim_token=? AND status='PENDING' FOR UPDATE",job,claim).isEmpty()) return;
                    var project=db.queryForMap("SELECT * FROM project WHERE tenant_id=? AND project_id=? FOR UPDATE",command.get("tenant_id"),command.get("project_id"));
                    authority.authorize(command);
                    if(((Number)result.get("config_version")).longValue()!=((Number)command.get("target_version")).longValue()) throw new ApiException(409,"RESOURCE_VERSION_MISMATCH");
                    for(var document:(List<Map<String,Object>>)command.get("documents")) {
                        db.update("INSERT INTO knowledge_document VALUES (?,?,?,?,?,true) ON DUPLICATE KEY UPDATE content_hash=VALUES(content_hash),size_bytes=VALUES(size_bytes),enabled=true",
                            command.get("tenant_id"),command.get("project_id"),document.get("filename"),document.get("content_hash"),document.get("size_bytes"));
                    }
                    db.update("UPDATE project SET config_version=?,knowledge_version=?,knowledge_blocked=false WHERE tenant_id=? AND project_id=? AND config_version=?",
                        command.get("target_version"),result.get("knowledge_version"),command.get("tenant_id"),command.get("project_id"),project.get("config_version"));
                    db.update("UPDATE resource_job SET status='SUCCEEDED',result_json=? WHERE job_id=?",ResourceInput.JSON.writeValueAsString(result),job);
                    db.update("UPDATE resource_outbox SET status='DONE',claim_token=NULL,claim_until=NULL,payload=JSON_REMOVE(payload,'$.input.content') WHERE job_id=?",job);
                });
            } else if(status.equals("FAILED")) fail(job,claim,state.getOrDefault("error_code","INDEX_BUILD_FAILED").toString());
            else {
                db.update("UPDATE resource_job SET status='RUNNING' WHERE job_id=? AND status='PENDING'",job);
                release(job,claim);
            }
        } catch(ApiException error) {
            if(error.status()==503) release(job,claim); else fail(job,claim,error.getMessage());
        } catch(org.springframework.dao.DataAccessException error) { release(job,claim); }
    }
    void release(String job,String claim) {
        db.update("UPDATE resource_outbox SET claim_token=NULL,claim_until=NULL,available_at=TIMESTAMPADD(SECOND,2,CURRENT_TIMESTAMP(6)) WHERE job_id=? AND claim_token=?",job,claim);
    }
    void fail(String job,String claim,String error) {
        tx.executeWithoutResult(s->{
            if(db.update("UPDATE resource_outbox SET status='DONE',claim_until=NULL,claim_token=NULL,payload=JSON_REMOVE(payload,'$.input.content') WHERE job_id=? AND claim_token=?",job,claim)==1)
                db.update("UPDATE resource_job SET status='FAILED',error_code=? WHERE job_id=?",error,job);
        });
    }
}
