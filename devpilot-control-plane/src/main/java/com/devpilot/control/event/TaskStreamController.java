package com.devpilot.control.event;

import java.io.IOException;
import java.util.concurrent.*;
import com.devpilot.control.security.*;
import com.devpilot.control.task.TaskApplicationService;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.http.*;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

@RestController
public class TaskStreamController {
    private final TaskApplicationService tasks;
    private final CredentialService credentials;
    private final JdbcTemplate db;
    private final Semaphore connections=new Semaphore(64);
    private final ExecutorService workers=Executors.newVirtualThreadPerTaskExecutor();
    public TaskStreamController(TaskApplicationService tasks,CredentialService credentials,JdbcTemplate db) { this.tasks=tasks; this.credentials=credentials; this.db=db; }
    @GetMapping(value="/api/v1/tasks/{taskId}/stream",produces=MediaType.TEXT_EVENT_STREAM_VALUE)
    ResponseEntity<SseEmitter> stream(@AuthenticationPrincipal Actor actor,@PathVariable String taskId,
            @RequestHeader(value="Last-Event-ID",required=false) String cursor) {
        credentials.requireActive(actor); tasks.get(actor,taskId);
        long after=0;
        if (cursor!=null) {
            var rows=db.queryForList("SELECT task_sequence FROM task_event WHERE event_id=? AND task_id=? AND tenant_id=?",cursor,taskId,actor.tenantId());
            if (rows.isEmpty()) throw new ApiException(400,"INVALID_EVENT_CURSOR");
            after=((Number)rows.getFirst().get("task_sequence")).longValue();
        }
        if (!connections.tryAcquire()) throw new ApiException(429,"STREAM_LIMIT");
        SseEmitter emitter=new SseEmitter(30000L);
        java.util.concurrent.atomic.AtomicBoolean open=new java.util.concurrent.atomic.AtomicBoolean(true);
        emitter.onCompletion(()->open.set(false)); emitter.onTimeout(()->open.set(false)); emitter.onError(e->open.set(false));
        long first=after;
        workers.submit(()->{
            long position=first,deadline=System.nanoTime()+TimeUnit.SECONDS.toNanos(25);
            try {
                while (open.get() && System.nanoTime()<deadline) {
                    credentials.requireActive(actor); tasks.get(actor,taskId);
                    var events=db.queryForList("SELECT event_id,task_sequence,payload FROM task_event WHERE task_id=? AND tenant_id=? AND task_sequence>? ORDER BY task_sequence LIMIT 20",taskId,actor.tenantId(),position);
                    for (var event:events) {
                        credentials.requireActive(actor); tasks.get(actor,taskId);
                        emitter.send(SseEmitter.event().id(event.get("event_id").toString()).name("task.event").data(event.get("payload").toString(),MediaType.APPLICATION_JSON));
                        position=((Number)event.get("task_sequence")).longValue();
                    }
                    emitter.send(SseEmitter.event().comment("heartbeat"));
                    Thread.sleep(500);
                }
                emitter.complete();
            } catch (ApiException e) { emitter.complete(); }
            catch (IOException e) { emitter.complete(); }
            catch (Exception e) { emitter.completeWithError(e); }
            finally { connections.release(); }
        });
        return ResponseEntity.ok().header("Cache-Control","no-cache").header("X-Accel-Buffering","no").body(emitter);
    }
    @jakarta.annotation.PreDestroy void close() { workers.shutdownNow(); }
}
