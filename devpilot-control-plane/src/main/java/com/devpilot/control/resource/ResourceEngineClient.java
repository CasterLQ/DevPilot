package com.devpilot.control.resource;

import java.net.*;
import java.io.IOException;
import java.util.*;
import com.devpilot.control.ops.TraceContext;
import com.devpilot.control.security.ApiException;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;

@Component
public class ResourceEngineClient {
    private final String base,token;
    public ResourceEngineClient(Environment env) {
        base=env.getProperty("DEVPILOT_ENGINE_URL","http://agent-engine:8000"); token=env.getProperty("DEVPILOT_ENGINE_TOKEN","");
    }
    @SuppressWarnings("unchecked")
    public Map<String,Object> call(String operation,Map<String,Object> scope,Map<String,Object> input) {
        try {
            var c=(HttpURLConnection)URI.create(base+"/internal/v1/resources/"+operation).toURL().openConnection();
            c.setConnectTimeout(3000); c.setReadTimeout(20000); c.setInstanceFollowRedirects(false);
            c.setRequestMethod("POST"); c.setDoOutput(true);
            c.setRequestProperty("Authorization","Bearer "+token); c.setRequestProperty("Content-Type","application/json");
            c.setRequestProperty(TraceContext.HEADER_NAME, TraceContext.outboundTraceparent(String.valueOf(scope.getOrDefault("trace_id",""))));
            try {
                try(var out=c.getOutputStream()) { out.write(ResourceInput.JSON.writeValueAsBytes(Map.of("scope",scope,"input",input))); }
                int status=c.getResponseCode();
                if(status!=200) {
                    String code="ENGINE_UNAVAILABLE";
                    if(c.getErrorStream()!=null) code=ResourceInput.JSON.readTree(c.getErrorStream().readNBytes(4096)).path("detail").asString(code);
                    throw new ApiException(Set.of(400,401,403,404,409,413,422).contains(status)?status:503,code);
                }
                int limit=operation.equals("document")?KnowledgeLimits.MAX_REQUEST_BYTES:16777216;
                byte[] raw=c.getInputStream().readNBytes(limit+1);
                if(raw.length>limit) throw new ApiException(503,"ENGINE_RESPONSE_TOO_LARGE");
                return ResourceInput.JSON.readValue(raw,Map.class);
            } finally { c.disconnect(); }
        } catch(IOException e) { throw new ApiException(503,"ENGINE_UNAVAILABLE"); }
    }
}
