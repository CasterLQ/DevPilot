package com.devpilot.control.integration.github.webhook;

import jakarta.servlet.http.HttpServletRequest;
import com.devpilot.control.security.ApiException;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
public class WebhookController {
    private final WebhookService service;public WebhookController(WebhookService service){this.service=service;}
    @PostMapping("/api/v1/integrations/github/webhook") ResponseEntity<?> receive(HttpServletRequest request)throws java.io.IOException{
        byte[] raw=request.getInputStream().readNBytes(262145);if(raw.length>262144)throw new ApiException(413,"WEBHOOK_TOO_LARGE");
        return ResponseEntity.accepted().body(service.receive(request.getHeader("X-GitHub-Delivery"),request.getHeader("X-GitHub-Event"),request.getHeader("X-Hub-Signature-256"),raw));
    }
}
