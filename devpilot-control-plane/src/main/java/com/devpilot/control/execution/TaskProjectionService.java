package com.devpilot.control.execution;

import java.nio.charset.StandardCharsets;
import java.util.*;
import com.devpilot.contracts.ContractValidator;
import com.devpilot.control.event.TaskEventNotifier;
import com.devpilot.control.security.*;
import com.devpilot.control.persistence.mapper.ExecutionMapper;
import com.devpilot.control.persistence.row.PersistenceRows.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

@Service
public class TaskProjectionService {
    private final ExecutionMapper mapper;
    private final TransactionTemplate transactions;
    private final ContractValidator contracts;
    private final EngineClient engine;
    private final TaskEventNotifier notifier;
    private final JsonMapper json=JsonMapper.builder().build();
    private static final Set<String> TERMINAL=Set.of("SUCCEEDED","FAILED","CANCELLED");
    public TaskProjectionService(ExecutionMapper mapper,TransactionTemplate transactions,ContractValidator contracts,EngineClient engine,TaskEventNotifier notifier) {
        this.mapper=mapper; this.transactions=transactions; this.contracts=contracts; this.engine=engine; this.notifier=notifier;
    }
    public String apply(byte[] wire) {
        JsonNode event=contracts.validate("execution-event",wire,null);
        String execution=event.path("execution_id").asString();
        var current=mapper.findTaskBinding(execution);
        if (current.isEmpty()) return "STALE";
        contracts.validate("execution-event",wire,json.valueToTree(current.getFirst()));
        var coverage=mapper.eventCoverage(execution);
        long count=((Number)coverage.received()).longValue(), highest=((Number)coverage.highest()).longValue();
        // Backfill outside the projection transaction. Missing source history remains visible as a gap.
        if (highest>count || event.path("sequence").asLong()>highest+1) {
            try {
                long first=mapper.firstSequence(execution);
                long after=first==1?mapper.lastContiguousSequence(execution):0;
                for (int page=0;page<4;page++) {
                    JsonNode history=engine.events(event,after);
                    if (!history.isArray() || history.isEmpty()) break;
                    long next=after;
                    for (JsonNode previous:history) {
                        if (previous.path("sequence").asLong()<event.path("sequence").asLong()) applyOne(contracts.validate("execution-event",json.writeValueAsBytes(previous),json.valueToTree(current.getFirst())));
                        next=Math.max(next,previous.path("sequence").asLong());
                    }
                    if (next<=after) break;
                    after=next;
                    if (history.size()<100) break;
                }
            } catch (ApiException e) { if (e.status()!=503) throw e; }
        }
        return applyOne(event);
    }
    private String applyOne(JsonNode event) {
        String content=json.writeValueAsString(event);
        var known=mapper.findInbox(event.path("message_id").asString());
        if (!known.isEmpty()) {
            if (!CredentialService.hash(content).equals(known.getFirst().payloadHash())) throw new ApiException(422,"MESSAGE_CONFLICT");
            return "DUPLICATE";
        }
        String type=event.path("message_type").asString();
        boolean terminal=Set.of("execution.finished.v1","execution.failed.v1","execution.cancelled.v1","execution.lost.v1").contains(type);
        byte[] report=type.equals("execution.finished.v1")?engine.artifact(event):null;
        long[] publishedSequence = new long[]{-1L};
        String outcomeResult = transactions.execute(status -> {
            String taskId=event.path("task_id").asString(),execution=event.path("execution_id").asString();
            var tasks=mapper.lockProjectionTask(taskId,event.path("tenant_id").asString(),event.path("project_id").asString());
            if (tasks.isEmpty()) return "STALE";
            var task=tasks.getFirst();
            if (!execution.equals(task.executionId()) || event.path("generation").asLong()!=((Number)task.generation()).longValue()) return "STALE";
            var inbox=mapper.findInbox(event.path("message_id").asString());
            String digest=CredentialService.hash(content);
            if (!inbox.isEmpty()) {
                if (!digest.equals(inbox.getFirst().payloadHash())) throw new ApiException(422,"MESSAGE_CONFLICT");
                return "DUPLICATE";
            }
            var prior=mapper.findExecutionEvent(execution,event.path("sequence").asLong());
            if (!prior.isEmpty()) {
                ObjectNode original=(ObjectNode)json.readTree(prior.getFirst().payload().toString()); original.remove("message_id");
                ObjectNode supplied=(ObjectNode)event.deepCopy(); supplied.remove("message_id");
                if (!original.equals(supplied)) throw new ApiException(422,"SEQUENCE_CONFLICT");
                mapper.insertInbox(event.path("message_id").asString(),digest);
                return "DUPLICATE";
            }
            var attempt=mapper.lockAttempt(execution);
            long epoch=event.path("lease_epoch").asLong();
            if (epoch>0 && epoch<((Number)attempt.leaseEpoch()).longValue()) return "STALE";
            mapper.insertInbox(event.path("message_id").asString(),digest);
            mapper.insertExecutionEvent(execution,event.path("sequence").asLong(),content);
            mapper.advanceLease(epoch,execution);
            String lifecycle=task.lifecycle().toString();
            JsonNode visibleEvent=event;
            if (TERMINAL.contains(lifecycle) && terminal) return "DUPLICATE";
            if (!TERMINAL.contains(lifecycle)) {
                if (type.equals("execution.accepted.v1") && lifecycle.equals("QUEUED")) {
                    mapper.markDispatched(taskId);
                    mapper.markAttemptAccepted(execution);
                } else if (type.equals("execution.started.v1") && !lifecycle.equals("CANCEL_REQUESTED")) {
                    mapper.markRunning(taskId);
                    mapper.markAttemptRunning(execution);
                } else if (terminal) {
                    String outcome=type.equals("execution.finished.v1")?event.path("payload").path("outcome").asString():"execution_error";
                    String state=type.equals("execution.finished.v1")?"SUCCEEDED":type.equals("execution.cancelled.v1")?"CANCELLED":"FAILED";
                    if (lifecycle.equals("CANCEL_REQUESTED") && state.equals("SUCCEEDED")) {
                        state="CANCELLED"; outcome="execution_error";
                        ObjectNode cancelled=(ObjectNode)event.deepCopy();
                        cancelled.put("message_type","execution.cancelled.v1");
                        cancelled.set("payload",json.valueToTree(Map.of("reason","user_requested","task_completed",false)));
                        visibleEvent=cancelled;
                    }
                    boolean completed=state.equals("SUCCEEDED") && outcome.equals("completed");
                    if (report!=null && state.equals("SUCCEEDED")) mapper.insertReport(execution,json.writeValueAsString(event.path("payload").path("report_ref")),report);
                    mapper.finishTask(state,outcome,completed,taskId);
                    mapper.finishAttempt(type.equals("execution.lost.v1")?"LOST":state,execution);
                }
            }
            long sequence=((Number)task.eventSequence()).longValue()+1;
            String eventId="task-event-"+UUID.randomUUID();
            var visible=json.createObjectNode().put("event_id",eventId).put("task_id",taskId).put("task_sequence",sequence);
            visible.set("event",visibleEvent);
            mapper.insertTaskEvent(eventId,event.path("tenant_id").asString(),event.path("project_id").asString(),taskId,sequence,visibleEvent.path("message_type").asString(),json.writeValueAsString(visible));
            mapper.advanceTaskSequence(sequence,taskId);
            publishedSequence[0]=sequence;
            return "APPLIED";
        });
        if ("APPLIED".equals(outcomeResult) && publishedSequence[0] > 0 && notifier != null) {
            notifier.publish(event.path("tenant_id").asString(), event.path("task_id").asString(), publishedSequence[0]);
        }
        return outcomeResult;
    }

    @org.springframework.scheduling.annotation.Scheduled(fixedDelay=5000)
    public void repairGaps() {
        var gaps=mapper.findGapEvents();
        for (var gap:gaps) {
            try { apply(gap.payload().toString().getBytes(StandardCharsets.UTF_8)); }
            catch (RuntimeException e) { /* Coverage stays gap until source history is available. */ }
        }
    }
}
