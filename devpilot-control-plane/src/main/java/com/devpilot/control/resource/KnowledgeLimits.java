package com.devpilot.control.resource;

import com.devpilot.control.security.ApiException;
import java.nio.charset.StandardCharsets;
import java.util.Map;

public final class KnowledgeLimits {
    public static final int MAX_DOCUMENT_BYTES = 3 * 1024 * 1024;
    // Worst-case JSON escaping, plus filename, scope and catalog metadata.
    public static final int MAX_REQUEST_BYTES = 6 * MAX_DOCUMENT_BYTES + 128 * 1024;
    private KnowledgeLimits() {}
    public static void validateContent(String content) {
        if (content.length() > MAX_DOCUMENT_BYTES || content.getBytes(StandardCharsets.UTF_8).length > MAX_DOCUMENT_BYTES)
            throw new ApiException(413, "DOCUMENT_TOO_LARGE");
        ResourceInput.text(Map.of("content", content), "content", MAX_DOCUMENT_BYTES);
    }
}
