package com.devpilot.control.integration.github.webhook;

import java.util.*;
import com.devpilot.control.governance.ActionSnapshot;
import com.devpilot.control.resource.ResourceInput;
import com.devpilot.control.security.*;
import com.devpilot.control.task.*;
import org.springframework.core.env.Environment;
import com.devpilot.control.persistence.mapper.WebhookMapper;
import com.devpilot.control.persistence.row.PersistenceRows.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class WebhookService {
    private final WebhookMapper mapper;private final TaskApplicationService tasks;private final String secret;private final boolean enabled;
    public WebhookService(WebhookMapper mapper,TaskApplicationService tasks,Environment env){this.mapper=mapper;this.tasks=tasks;secret=env.getProperty("DEVPILOT_GITHUB_WEBHOOK_SECRET","");enabled=env.getProperty("DEVPILOT_GITHUB_WEBHOOK_ENABLED",Boolean.class,false);}
    @Transactional public Map<String,Object> receive(String delivery,String event,String signature,byte[] raw){
        if(!enabled)throw new ApiException(503,"WEBHOOK_DISABLED");WebhookVerifier.verify(secret,raw,signature);
        if(delivery==null||!delivery.matches("[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")||event==null||!event.matches("[a-z_]{1,64}"))throw new ApiException(400,"INVALID_WEBHOOK_HEADERS");
        tools.jackson.databind.JsonNode body;
        try{body=ResourceInput.JSON.readTree(raw);if(!body.isObject())throw new IllegalArgumentException();}
        catch(Exception error){throw new ApiException(400,"INVALID_WEBHOOK_JSON");}
        String action=body.path("action").asString("");if(action.length()>64)throw new ApiException(422,"INVALID_WEBHOOK_ACTION");
        String fingerprint=CredentialService.hash(event+"\n"+Base64.getEncoder().encodeToString(raw));
        mapper.insertDelivery(delivery,fingerprint,event,action);
        var row=mapper.lockDelivery(delivery);
        if(!fingerprint.equals(row.requestHash()))throw new ApiException(409,"WEBHOOK_DELIVERY_CONFLICT");
        if(!"RECEIVING".equals(row.status()))return view(row);
        if(!event.equals("issues")||!Set.of("opened","reopened").contains(action))return ignored(delivery,"UNSUPPORTED_EVENT_ACTION");
        if("Bot".equals(body.path("sender").path("type").asString())||"Bot".equals(body.path("issue").path("user").path("type").asString())||body.path("issue").path("body").asString("").contains("<!-- devpilot-operation:"))return ignored(delivery,"SELF_OR_BOT_EVENT");
        var installation=body.path("installation").path("id");var repository=body.path("repository");var number=body.path("issue").path("number");
        if(!installation.isIntegralNumber()||installation.asLong()<=0||!repository.path("id").isIntegralNumber()||repository.path("id").asLong()<=0||!number.isIntegralNumber()||number.asLong()<=0)throw new ApiException(422,"INVALID_WEBHOOK_IDS");
        String full=repository.path("full_name").asString("");ActionSnapshot.repository(full);
        var bindings=mapper.findBinding(installation.asLong(),repository.path("id").asLong(),full);
        if(bindings.size()!=1)return ignored(delivery,"UNMAPPED_REPOSITORY");var binding=bindings.getFirst();
        mapper.lockBindingCredential(binding.credentialId());
        var configured=mapper.lockBindingProject(binding.tenantId(),binding.projectId());
        if(!full.equals(configured.repositoryRef()))throw new ApiException(409,"WEBHOOK_BINDING_CONFIG_CHANGED");
        Actor actor=new Actor(binding.tenantId().toString(),binding.userId().toString(),binding.credentialId().toString());
        var request=Map.of("project_id",binding.projectId(),"message","结合项目文档、最近提交和未解决Issue进行只读分析。GitHub "+event+"/"+action+" 触发，关注 Issue #"+number.asLong()+"；仅生成报告。");
        var receipt=tasks.submit(actor,new SubmitTaskCommand(ResourceInput.JSON.writeValueAsBytes(request)),"github:"+CredentialService.hash(delivery));
        String task=ResourceInput.JSON.readTree(receipt.json()).path("task_id").asString();
        mapper.acceptDelivery(actor.tenantId(),binding.projectId(),task,delivery);
        return view(mapper.findDelivery(delivery));
    }
    private Map<String,Object> ignored(String id,String reason){mapper.ignoreDelivery(reason,id);return view(mapper.findDelivery(id));}
    private Map<String,Object> view(WebhookDeliveryRow row){var result=new LinkedHashMap<String,Object>();for(String k:List.of("delivery_id","status","reason_code","task_id"))result.put(k,row.view().get(k));return result;}
}
