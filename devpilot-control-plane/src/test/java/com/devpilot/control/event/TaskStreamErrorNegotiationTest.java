package com.devpilot.control.event;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import com.devpilot.control.security.ApiErrors;
import com.devpilot.control.security.ApiException;
import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

/**
 * Verifies that JSON error responses from ApiErrors bypass text/event-stream content negotiation
 * when an SSE endpoint rejects a request (e.g. 429 STREAM_LIMIT or 400 INVALID_EVENT_CURSOR).
 */
class TaskStreamErrorNegotiationTest {

    @RestController
    static class SaturatedStreamStubController {
        @GetMapping(value = "/api/v1/tasks/{taskId}/stream", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
        SseEmitter stream() {
            throw new ApiException(429, "STREAM_LIMIT");
        }
    }

    @Test
    void sseEndpointReturnsJson429EvenWhenClientAcceptsEventStream() throws Exception {
        MockMvc mockMvc = MockMvcBuilders.standaloneSetup(new SaturatedStreamStubController())
                .setControllerAdvice(new ApiErrors())
                .build();

        mockMvc.perform(get("/api/v1/tasks/task-1/stream").accept(MediaType.TEXT_EVENT_STREAM))
                .andExpect(status().isTooManyRequests())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andExpect(jsonPath("$.code").value("STREAM_LIMIT"));
    }
}
