package com.devpilot.control;

import com.devpilot.control.resource.KnowledgeLimits;
import com.devpilot.control.resource.ResourceInput;
import com.devpilot.control.security.ApiException;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;
import static org.junit.jupiter.api.Assertions.*;

class KnowledgeUploadTest {
    @Test void acceptsThreeMibInUtf8AndRejectsOneByteMore() {
        KnowledgeLimits.validateContent("a".repeat(3145728));
        KnowledgeLimits.validateContent("中".repeat(1048576));
        assertThrows(ApiException.class, () -> KnowledgeLimits.validateContent("中".repeat(1048576) + "a"));
        assertThrows(ApiException.class, () -> KnowledgeLimits.validateContent("a".repeat(3145729)));
    }
    @Test void acceptsEscapedUploadButKeepsDefaultResourceRequestSmall() throws Exception {
        var request = new MockHttpServletRequest();
        String body = ResourceInput.JSON.writeValueAsString(Map.of("content", "\"\\\n".repeat(1048576)));
        request.setContent(body.getBytes(StandardCharsets.UTF_8));
        assertThrows(ApiException.class, () -> ResourceInput.read(request, "content"));
        request.setContent(body.getBytes(StandardCharsets.UTF_8));
        var parsed = ResourceInput.read(request, KnowledgeLimits.MAX_REQUEST_BYTES, "content");
        KnowledgeLimits.validateContent((String)parsed.get("content"));
    }
}
