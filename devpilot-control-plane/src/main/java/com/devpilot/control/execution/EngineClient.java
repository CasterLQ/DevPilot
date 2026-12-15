package com.devpilot.control.execution;

import java.net.*;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.HexFormat;
import com.devpilot.control.ops.TraceContext;
import com.devpilot.control.security.ApiException;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

@Component
public class EngineClient {
    private final String base,token;
    private final JsonMapper json=JsonMapper.builder().build();
    public EngineClient(Environment environment) {
        base=environment.getProperty("DEVPILOT_ENGINE_URL","http://agent-engine:8000");
        token=environment.getProperty("DEVPILOT_ENGINE_TOKEN","");
    }
    private byte[] read(String path,JsonNode event,int limit) {
        String query=(path.contains("?")?"&":"?")+"tenant_id="+encoded(event.path("tenant_id").asString())+"&project_id="+encoded(event.path("project_id").asString())
            +"&task_id="+encoded(event.path("task_id").asString())+"&execution_id="+encoded(event.path("execution_id").asString())+"&generation="+event.path("generation").asLong();
        try {
            var connection=(HttpURLConnection)URI.create(base+path+query).toURL().openConnection();
            connection.setConnectTimeout(3000); connection.setReadTimeout(5000); connection.setInstanceFollowRedirects(false);
            connection.setRequestProperty("Authorization","Bearer "+token);
            connection.setRequestProperty(TraceContext.HEADER_NAME, TraceContext.outboundTraceparent(event.path("trace_id").asString("")));
            try {
                if (connection.getResponseCode()!=200) throw new IOException("Engine resource unavailable");
                try (var stream=connection.getInputStream()) {
                    byte[] bytes=stream.readNBytes(limit+1);
                    if (bytes.length>limit) throw new ApiException(422,"ARTIFACT_TOO_LARGE");
                    return bytes;
                }
            } finally { connection.disconnect(); }
        } catch (IOException e) { throw new ApiException(503,"ENGINE_UNAVAILABLE"); }
    }
    public byte[] artifact(JsonNode event) {
        JsonNode reference=event.path("payload").path("report_ref");
        byte[] bytes=read("/internal/v1/artifacts/"+reference.path("artifact_id").asString(),event,16777216);
        try {
            String hash=HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
            if (bytes.length!=reference.path("size_bytes").asLong() || !hash.equals(reference.path("sha256").asString())
                    || !json.readTree(bytes).isObject()) throw new ApiException(422,"ARTIFACT_INVALID");
            return bytes;
        } catch (java.security.NoSuchAlgorithmException e) { throw new IllegalStateException(e); }
    }
    public JsonNode events(JsonNode event,long after) {
        return json.readTree(read("/internal/v1/executions/"+event.path("execution_id").asString()+"/events?after_sequence="+after+"&limit=100",event,8388608));
    }
    static String encoded(String value){return URLEncoder.encode(value,StandardCharsets.UTF_8);}
    public JsonNode lease(JsonNode command){return json.readTree(read("/internal/v1/executions/"+encoded(command.path("execution_id").asString())+"/lease",command,4096));}
}
