package com.devpilot.control.resource;

import java.util.*;
import com.devpilot.control.project.AuthorizationService;
import com.devpilot.control.security.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

@Service
public class IndexJobService {
    final JdbcTemplate db;
    final AuthorizationService auth;
    final ResourceEngineClient engine;
    final TransactionTemplate tx;
    public IndexJobService(JdbcTemplate db,AuthorizationService auth,ResourceEngineClient engine,TransactionTemplate tx) {
        this.db=db;this.auth=auth;this.engine=engine;this.tx=tx;
    }
    public Map<String,Object> scope(Actor actor,String project,String permission) {
        var p=auth.project(actor,actor.tenantId(),project,permission,false);
        return new LinkedHashMap<>(Map.of("tenant_id",actor.tenantId(),"user_id",actor.userId(),"project_id",project,
            "config_version",p.get("config_version"),"auth_version",p.get("auth_version"),"permission",permission,
            "credential_id",actor.credentialId()));
    }
    public Map<String,Object> call(Actor actor,String project,String permission,String operation,Map<String,Object> input) {
        var scope=scope(actor,project,permission);
        var result=engine.call(operation,scope,input);
        scope(actor,project,permission);
        return result;
    }
    @SuppressWarnings("unchecked")
    void initialize(Actor actor,String project) {
        var current=auth.project(actor,actor.tenantId(),project,"resource:read",false);
        if(Boolean.TRUE.equals(current.get("resources_initialized"))) return;
        var inventory=call(actor,project,"resource:read","inventory",Map.of());
        tx.executeWithoutResult(status->{
            var locked=auth.project(actor,actor.tenantId(),project,"resource:read",true);
            if(Boolean.TRUE.equals(locked.get("resources_initialized"))) return;
            if(!locked.get("config_version").equals(current.get("config_version"))) throw new ApiException(409,"CONFIG_CHANGED");
            for(var item:(List<Map<String,Object>>)inventory.get("documents")) {
                db.update("INSERT INTO knowledge_document VALUES (?,?,?,?,?,true)",actor.tenantId(),project,item.get("filename"),item.get("content_hash"),item.get("size_bytes"));
            }
            db.update("UPDATE project SET resources_initialized=true WHERE tenant_id=? AND project_id=?",actor.tenantId(),project);
        });
    }
    public Map<String,Object> submit(Actor actor,String project,String action,Map<String,Object> input,String key) {
        if(key==null||!key.matches("[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")) throw new ApiException(400,"INVALID_IDEMPOTENCY_KEY");
        scope(actor,project,"resource:write"); initialize(actor,project);
        return tx.execute(status->{
            if(db.queryForList("SELECT credential_id FROM access_credential WHERE tenant_id=? AND user_id=? AND credential_id=? AND enabled AND (expires_at IS NULL OR expires_at>CURRENT_TIMESTAMP(6)) FOR UPDATE",actor.tenantId(),actor.userId(),actor.credentialId()).isEmpty()) throw new ApiException(401,"UNAUTHENTICATED");
            var p=auth.project(actor,actor.tenantId(),project,"resource:write",true);
            Map<String,Object> fingerprint=new TreeMap<>(input); fingerprint.put("action",action);
            String hash=ResourceInput.fingerprint(fingerprint);
            var replay=db.queryForList("SELECT * FROM resource_job WHERE tenant_id=? AND project_id=? AND user_id=? AND idempotency_key=?",actor.tenantId(),project,actor.userId(),key);
            if(!replay.isEmpty()) {
                if(!hash.equals(replay.getFirst().get("request_hash"))) throw new ApiException(409,"IDEMPOTENCY_CONFLICT");
                return jobView(replay.getFirst());
            }
            if(db.queryForObject("SELECT COUNT(*) FROM resource_job WHERE tenant_id=? AND project_id=? AND status IN ('PENDING','RUNNING')",Integer.class,actor.tenantId(),project)>0)
                throw new ApiException(409,"RESOURCE_JOB_ACTIVE");
            String filename=action.equals("REINDEX")?null:ResourceInput.text(input,"filename",128);
            if(filename!=null) ResourceInput.filename(filename);
            if(action.equals("DELETE")) {
                if(db.queryForObject("SELECT COUNT(*) FROM knowledge_document WHERE tenant_id=? AND project_id=? AND filename=? AND enabled",Integer.class,actor.tenantId(),project,filename)!=1)
                    throw new ApiException(404,"NOT_FOUND");
                // A committed deletion blocks new tasks and invalidates existing grants before engine synchronization.
                db.update("UPDATE project SET knowledge_blocked=true WHERE tenant_id=? AND project_id=?",actor.tenantId(),project);
                db.update("UPDATE knowledge_document SET enabled=false WHERE tenant_id=? AND project_id=? AND filename=?",actor.tenantId(),project,filename);
                db.update("UPDATE execution_grant SET revoked=true WHERE tenant_id=? AND project_id=?",actor.tenantId(),project);
            }
            if(action.equals("UPLOAD")) {
                String content=ResourceInput.text(input,"content",65536);
                if(content.getBytes(java.nio.charset.StandardCharsets.UTF_8).length>65536) throw new ApiException(413,"DOCUMENT_TOO_LARGE");
                if(db.queryForObject("SELECT COUNT(*) FROM knowledge_document WHERE tenant_id=? AND project_id=? AND filename=? AND enabled",Integer.class,actor.tenantId(),project,filename)>0)
                    throw new ApiException(409,"DOCUMENT_EXISTS");
                if(db.queryForObject("SELECT COUNT(*) FROM knowledge_document WHERE tenant_id=? AND project_id=? AND enabled",Integer.class,actor.tenantId(),project)>=200)
                    throw new ApiException(409,"DOCUMENT_LIMIT");
            }
            String job=ResourceInput.id("resource");long base=((Number)p.get("config_version")).longValue();
            Map<String,Object> envelope=new LinkedHashMap<>(scope(actor,project,"resource:write"));
            envelope.put("schema_version","1.0"); envelope.put("job_id",job);envelope.put("action",action);
            envelope.put("target_version",base+1);envelope.put("input",input);
            var docs=db.queryForList("SELECT filename,content_hash,size_bytes FROM knowledge_document WHERE tenant_id=? AND project_id=? AND enabled ORDER BY filename",actor.tenantId(),project);
            docs=new ArrayList<>(docs);
            if(action.equals("DELETE")) docs.removeIf(d->d.get("filename").equals(filename));
            if(action.equals("UPLOAD")) docs.add(Map.of("filename",filename,"content_hash",CredentialService.hash((String)input.get("content")),"size_bytes",((String)input.get("content")).getBytes(java.nio.charset.StandardCharsets.UTF_8).length));
            envelope.put("documents",docs);
            db.update("INSERT INTO resource_job(job_id,tenant_id,project_id,user_id,idempotency_key,request_hash,action,base_version,target_version) VALUES (?,?,?,?,?,?,?,?,?)",
                job,actor.tenantId(),project,actor.userId(),key,hash,action,base,base+1);
            db.update("INSERT INTO resource_outbox(job_id,payload) VALUES (?,?)",job,ResourceInput.JSON.writeValueAsString(envelope));
            return job(actor,job);
        });
    }
    public Map<String,Object> job(Actor actor,String job) {
        var rows=db.queryForList("SELECT * FROM resource_job WHERE job_id=? AND tenant_id=? AND user_id=?",job,actor.tenantId(),actor.userId());
        if(rows.isEmpty()) throw new ApiException(404,"NOT_FOUND");
        scope(actor,rows.getFirst().get("project_id").toString(),"resource:read");return jobView(rows.getFirst());
    }
    Map<String,Object> jobView(Map<String,Object> row) {
        Map<String,Object> view=new LinkedHashMap<>();
        for(String field:List.of("job_id","project_id","action","status","base_version","target_version","error_code")) view.put(field,row.get(field));
        return view;
    }
}
