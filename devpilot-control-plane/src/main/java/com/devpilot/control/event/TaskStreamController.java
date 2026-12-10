package com.devpilot.control.event;

import java.io.IOException;
import java.util.concurrent.*;
import com.devpilot.control.security.*;
import com.devpilot.control.task.TaskApplicationService;
import com.devpilot.control.persistence.mapper.ExecutionMapper;
import com.devpilot.control.persistence.row.PersistenceRows.*;
import org.springframework.http.*;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

@RestController
public class TaskStreamController {
    private final TaskApplicationService tasks;
    private final CredentialService credentials;
    private final ExecutionMapper mapper;
    private final TaskEventNotifier notifier;
    private final Semaphore connections=new Semaphore(64);
    private final ExecutorService workers=Executors.newVirtualThreadPerTaskExecutor();
    private static final long HEARTBEAT_INTERVAL_MS = 5000L;
    public TaskStreamController(TaskApplicationService tasks,CredentialService credentials,ExecutionMapper mapper,TaskEventNotifier notifier) {
        this.tasks=tasks; this.credentials=credentials; this.mapper=mapper; this.notifier=notifier;
    }
    @GetMapping(value="/api/v1/tasks/{taskId}/stream",produces=MediaType.TEXT_EVENT_STREAM_VALUE)
    ResponseEntity<SseEmitter> stream(@AuthenticationPrincipal Actor actor,@PathVariable String taskId,
            @RequestHeader(value="Last-Event-ID",required=false) String cursor) {
        credentials.requireActive(actor); tasks.get(actor,taskId);
        long after=0;
        if (cursor!=null) {
            var rows=mapper.findStreamCursor(cursor,taskId,actor.tenantId());
            if (rows.isEmpty()) throw new ApiException(400,"INVALID_EVENT_CURSOR");
            after=((Number)rows.getFirst().taskSequence()).longValue();
        }
        if (!connections.tryAcquire()) throw new ApiException(429,"STREAM_LIMIT");
        SseEmitter emitter=new SseEmitter(30000L);
        java.util.concurrent.atomic.AtomicBoolean open=new java.util.concurrent.atomic.AtomicBoolean(true);
        TaskEventNotifier.Subscription subscription=notifier.subscribe(actor.tenantId(), taskId);
        Runnable closeStream=()->{ open.set(false); subscription.wake(); };
        emitter.onCompletion(closeStream); emitter.onTimeout(closeStream); emitter.onError(e->closeStream.run());
        long first=after;
        try {
            workers.submit(()->{
                long position=first,deadline=System.nanoTime()+TimeUnit.SECONDS.toNanos(25);
                try (subscription) {
                    while (open.get() && System.nanoTime()<deadline) {
                        credentials.requireActive(actor); tasks.get(actor,taskId);
                        var events=mapper.listStreamEvents(taskId,actor.tenantId(),position);
                        for (var event:events) {
                            credentials.requireActive(actor); tasks.get(actor,taskId);
                            emitter.send(SseEmitter.event().id(event.eventId().toString()).name("task.event").data(event.payload().toString(),MediaType.APPLICATION_JSON));
                            position=((Number)event.taskSequence()).longValue();
                        }
                        long remainingMs = TimeUnit.NANOSECONDS.toMillis(deadline - System.nanoTime());
                        if (!open.get() || remainingMs <= 0) {
                            break;
                        }
                        boolean woke = subscription.awaitSignal(Math.min(HEARTBEAT_INTERVAL_MS, remainingMs));
                        if (!woke && open.get() && System.nanoTime() < deadline) {
                            emitter.send(SseEmitter.event().comment("heartbeat"));
                        }
                    }
                    emitter.complete();
                } catch (ApiException e) { emitter.complete(); }
                catch (IOException e) { emitter.complete(); }
                catch (InterruptedException e) { Thread.currentThread().interrupt(); emitter.complete(); }
                catch (Exception e) { emitter.completeWithError(e); }
                finally { connections.release(); }
            });
        } catch (RuntimeException e) {
            subscription.close();
            connections.release();
            throw e;
        }
        return ResponseEntity.ok().header("Cache-Control","no-cache").header("X-Accel-Buffering","no").body(emitter);
    }
    @jakarta.annotation.PreDestroy void close() { workers.shutdownNow(); }
}
