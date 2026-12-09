package com.devpilot.control;

import com.devpilot.control.integration.github.webhook.WebhookVerifier;
import com.devpilot.control.security.ApiException;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class WebhookVerifierTest {
    @Test void analysisRepositoryAcceptsTrustedFullNameWhileRejectingPaths()throws Exception{
        var validator=new com.devpilot.contracts.ContractValidator();
        var node=(tools.jackson.databind.node.ObjectNode)com.devpilot.control.resource.ResourceInput.JSON.readTree(java.nio.file.Files.readAllBytes(java.nio.file.Path.of("..","contracts","v1","examples","analysis-requested.json")));
        var payload=(tools.jackson.databind.node.ObjectNode)node.path("payload");payload.put("repository_ref","suite/test");
        assertDoesNotThrow(()->validator.validate("analysis-requested",com.devpilot.control.resource.ResourceInput.JSON.writeValueAsBytes(node),null));
        payload.put("repository_ref","suite/../other");assertThrows(com.devpilot.contracts.ContractException.class,()->validator.validate("analysis-requested",com.devpilot.control.resource.ResourceInput.JSON.writeValueAsBytes(node),null));
    }
    @Test void authenticatesExactBytesAndRejectsMissingMalformedOrChangedSignature(){
        byte[] raw="{\"text\":\"中文\"}".getBytes(java.nio.charset.StandardCharsets.UTF_8);
        String signature=WebhookVerifier.sign("fixture-secret",raw);
        assertDoesNotThrow(()->WebhookVerifier.verify("fixture-secret",raw,signature));
        assertThrows(ApiException.class,()->WebhookVerifier.verify("fixture-secret",raw,null));
        assertThrows(ApiException.class,()->WebhookVerifier.verify("fixture-secret",raw,"sha256=bad"));
        assertThrows(ApiException.class,()->WebhookVerifier.verify("fixture-secret",(new String(raw,java.nio.charset.StandardCharsets.UTF_8)+" ").getBytes(java.nio.charset.StandardCharsets.UTF_8),signature));
    }
}
