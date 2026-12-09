package com.devpilot.control.resource;

import com.devpilot.control.security.Actor;
import java.util.Map;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/conversations")
public class ConversationController {
    private final ConversationService conversations;
    public ConversationController(ConversationService conversations) { this.conversations = conversations; }
    @DeleteMapping("/{sessionId}")
    public Map<String, Object> delete(@AuthenticationPrincipal Actor actor,
            @PathVariable String sessionId, @RequestParam("project_id") String projectId) {
        return conversations.delete(actor, sessionId, projectId);
    }
}
