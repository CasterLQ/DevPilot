package com.devpilot.control.task;

import java.io.IOException;
import jakarta.servlet.http.HttpServletRequest;
import com.devpilot.control.security.*;
import org.springframework.http.*;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/tasks")
public class TaskController {
    private final TaskApplicationService tasks;
    public TaskController(TaskApplicationService tasks) { this.tasks=tasks; }
    @PostMapping(produces=MediaType.APPLICATION_JSON_VALUE)
    ResponseEntity<String> submit(@AuthenticationPrincipal Actor actor,
            @RequestHeader(value="Idempotency-Key",required=false) String key,HttpServletRequest request) throws IOException {
        byte[] raw=request.getInputStream().readNBytes(262145);
        if (raw.length>262144) throw new ApiException(413,"TOO_LARGE");
        return ResponseEntity.status(202).contentType(MediaType.APPLICATION_JSON).body(tasks.submit(actor,new SubmitTaskCommand(raw),key).json());
    }
    @GetMapping(value="/{taskId}",produces=MediaType.APPLICATION_JSON_VALUE)
    String get(@AuthenticationPrincipal Actor actor,@PathVariable String taskId) { return tasks.get(actor,taskId); }
    @PostMapping(value="/{taskId}/cancel",produces=MediaType.APPLICATION_JSON_VALUE)
    String cancel(@AuthenticationPrincipal Actor actor,@PathVariable String taskId) { return tasks.cancel(actor,taskId); }
    @GetMapping(value="/{taskId}/report",produces=MediaType.APPLICATION_JSON_VALUE)
    byte[] report(@AuthenticationPrincipal Actor actor,@PathVariable String taskId) { return tasks.report(actor,taskId); }
}
