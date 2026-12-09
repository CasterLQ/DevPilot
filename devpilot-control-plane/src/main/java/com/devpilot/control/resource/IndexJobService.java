package com.devpilot.control.resource;

import java.util.*;
import com.devpilot.control.project.AuthorizationService;
import com.devpilot.control.security.*;
import com.devpilot.control.persistence.mapper.ResourceJobMapper;
import com.devpilot.control.persistence.row.PersistenceRows.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

@Service
public class IndexJobService {
    final ResourceJobMapper mapper;
    final AuthorizationService auth;
    final ResourceEngineClient engine;
    final TransactionTemplate tx;
    public IndexJobService(ResourceJobMapper mapper,AuthorizationService auth,ResourceEngineClient engine,TransactionTemplate tx) {
        this.mapper=mapper;this.auth=auth;this.engine=engine;this.tx=tx;
    }
    public Map<String,Object> scope(Actor actor,String project,String permission) {
        var p=auth.project(actor,actor.tenantId(),project,permission,false);
        return new LinkedHashMap<>(Map.of("tenant_id",actor.tenantId(),"user_id",actor.userId(),"project_id",project,
            "config_version",p.configVersion(),"auth_version",p.authVersion(),"permission",permission,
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
        if(Boolean.TRUE.equals(current.resourcesInitialized())) return;
        var inventory=call(actor,project,"resource:read","inventory",Map.of());
        tx.executeWithoutResult(status->{
            var locked=auth.project(actor,actor.tenantId(),project,"resource:read",true);
            if(Boolean.TRUE.equals(locked.resourcesInitialized())) return;
            if(!locked.configVersion().equals(current.configVersion())) throw new ApiException(409,"CONFIG_CHANGED");
            for(var item:(List<Map<String,Object>>)inventory.get("documents")) {
                mapper.insertDocument(actor.tenantId(),project,java.util.Objects.toString(item.get("filename"),null),java.util.Objects.toString(item.get("content_hash"),null),(Number)(item.get("size_bytes")));
            }
            mapper.markInitialized(actor.tenantId(),project);
        });
    }
    public Map<String,Object> submit(Actor actor,String project,String action,Map<String,Object> input,String key) {
        if(key==null||!key.matches("[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")) throw new ApiException(400,"INVALID_IDEMPOTENCY_KEY");
        scope(actor,project,"resource:write"); initialize(actor,project);
        return tx.execute(status->{
            if(mapper.lockCredential(actor.tenantId(),actor.userId(),actor.credentialId()).isEmpty()) throw new ApiException(401,"UNAUTHENTICATED");
            var p=auth.project(actor,actor.tenantId(),project,"resource:write",true);
            Map<String,Object> fingerprint=new TreeMap<>(input); fingerprint.put("action",action);
            String hash=ResourceInput.fingerprint(fingerprint);
            var replay=mapper.findJobReplay(actor.tenantId(),project,actor.userId(),key);
            if(!replay.isEmpty()) {
                if(!hash.equals(replay.getFirst().requestHash())) throw new ApiException(409,"IDEMPOTENCY_CONFLICT");
                return jobView(replay.getFirst());
            }
            if(mapper.countActiveJobs(actor.tenantId(),project)>0)
                throw new ApiException(409,"RESOURCE_JOB_ACTIVE");
            String filename=action.equals("REINDEX")?null:ResourceInput.text(input,"filename",128);
            if(filename!=null) ResourceInput.filename(filename);
            if(action.equals("DELETE")) {
                if(mapper.countDocument(actor.tenantId(),project,filename)!=1)
                    throw new ApiException(404,"NOT_FOUND");
                // A committed deletion blocks new tasks and invalidates existing grants before engine synchronization.
                mapper.blockKnowledge(actor.tenantId(),project);
                mapper.disableDocument(actor.tenantId(),project,filename);
                mapper.revokeProjectGrants(actor.tenantId(),project);
            }
            if(action.equals("UPLOAD")) {
                if(!(input.get("content") instanceof String content)) throw new ApiException(422,"INVALID_CONTENT");
                KnowledgeLimits.validateContent(content);
                if(mapper.countDocument(actor.tenantId(),project,filename)>0)
                    throw new ApiException(409,"DOCUMENT_EXISTS");
                if(mapper.countDocuments(actor.tenantId(),project)>=200)
                    throw new ApiException(409,"DOCUMENT_LIMIT");
            }
            String job=ResourceInput.id("resource");long base=((Number)p.configVersion()).longValue();
            Map<String,Object> envelope=new LinkedHashMap<>(scope(actor,project,"resource:write"));
            envelope.put("schema_version","1.0"); envelope.put("job_id",job);envelope.put("action",action);
            envelope.put("target_version",base+1);envelope.put("input",input);
            var docs=mapper.listDocuments(actor.tenantId(),project);
            docs=new ArrayList<>(docs);
            if(action.equals("DELETE")) docs.removeIf(d->d.filename().equals(filename));
            if(action.equals("UPLOAD")) docs.add(new DocumentRow(filename,CredentialService.hash((String)input.get("content")),((String)input.get("content")).getBytes(java.nio.charset.StandardCharsets.UTF_8).length));
            envelope.put("documents",docs);
            mapper.insertJob(job,actor.tenantId(),project,actor.userId(),key,hash,action,base,base+1);
            mapper.insertResourceOutbox(job,ResourceInput.JSON.writeValueAsString(envelope));
            return job(actor,job);
        });
    }
    public Map<String,Object> job(Actor actor,String job) {
        var rows=mapper.findOwnedJob(job,actor.tenantId(),actor.userId());
        if(rows.isEmpty()) throw new ApiException(404,"NOT_FOUND");
        scope(actor,rows.getFirst().projectId().toString(),"resource:read");return jobView(rows.getFirst());
    }
    Map<String,Object> jobView(ResourceJobRow row) {
        Map<String,Object> view=new LinkedHashMap<>();
        for(String field:List.of("job_id","project_id","action","status","base_version","target_version","error_code")) view.put(field,row.view().get(field));
        return view;
    }
}
