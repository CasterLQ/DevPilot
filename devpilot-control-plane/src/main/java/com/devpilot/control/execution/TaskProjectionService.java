package com.devpilot.control.execution;

import java.nio.charset.StandardCharsets;
import java.util.*;
import com.devpilot.contracts.ContractValidator;
import com.devpilot.control.security.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

@Service
public class TaskProjectionService {
    private final JdbcTemplate db;
    private final TransactionTemplate transactions;
    private final ContractValidator contracts;
    private final EngineClient engine;
    private final JsonMapper json=JsonMapper.builder().build();
    private static final Set<String> TERMINAL=Set.of("SUCCEEDED","FAILED","CANCELLED");
    public TaskProjectionService(JdbcTemplate db,TransactionTemplate transactions,ContractValidator contracts,EngineClient engine) {
        this.db=db; this.transactions=transactions; this.contracts=contracts; this.engine=engine;
    }
    public String apply(byte[] wire) {
        JsonNode event=contracts.validate("execution-event",wire,null);
        String execution=event.path("execution_id").asString();
        var current=db.queryForList("SELECT tenant_id,project_id,task_id,execution_id,attempt_no,generation FROM analysis_task WHERE execution_id=?",execution);
        if (current.isEmpty()) return "STALE";
        contracts.validate("execution-event",wire,json.valueToTree(current.getFirst()));
        var coverage=db.queryForMap("SELECT COUNT(*) AS received,COALESCE(MAX(sequence),0) AS highest FROM execution_event WHERE execution_id=?",execution);
        long count=((Number)coverage.get("received")).longValue(), highest=((Number)coverage.get("highest")).longValue();
        // Backfill outside the projection transaction. Missing source history remains visible as a gap.
        if (highest>count || event.path("sequence").asLong()>highest+1) {
            try {
                long first=db.queryForObject("SELECT COALESCE(MIN(sequence),0) FROM execution_event WHERE execution_id=?",Long.class,execution);
                long after=first==1?db.queryForObject("""
                    SELECT MIN(e.sequence) FROM execution_event e LEFT JOIN execution_event n
                    ON n.execution_id=e.execution_id AND n.sequence=e.sequence+1
                    WHERE e.execution_id=? AND n.sequence IS NULL
                    """,Long.class,execution):0;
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
        var known=db.queryForList("SELECT payload_hash FROM inbox_message WHERE consumer_name='execution' AND message_id=?",event.path("message_id").asString());
        if (!known.isEmpty()) {
            if (!CredentialService.hash(content).equals(known.getFirst().get("payload_hash"))) throw new ApiException(422,"MESSAGE_CONFLICT");
            return "DUPLICATE";
        }
        String type=event.path("message_type").asString();
        boolean terminal=Set.of("execution.finished.v1","execution.failed.v1","execution.cancelled.v1","execution.lost.v1").contains(type);
        byte[] report=type.equals("execution.finished.v1")?engine.artifact(event):null;
        return transactions.execute(status -> {
            String taskId=event.path("task_id").asString(),execution=event.path("execution_id").asString();
            var tasks=db.queryForList("SELECT * FROM analysis_task WHERE task_id=? AND tenant_id=? AND project_id=? FOR UPDATE",
                taskId,event.path("tenant_id").asString(),event.path("project_id").asString());
            if (tasks.isEmpty()) return "STALE";
            var task=tasks.getFirst();
            if (!execution.equals(task.get("execution_id")) || event.path("generation").asLong()!=((Number)task.get("generation")).longValue()) return "STALE";
            var inbox=db.queryForList("SELECT payload_hash FROM inbox_message WHERE consumer_name='execution' AND message_id=?",event.path("message_id").asString());
            String digest=CredentialService.hash(content);
            if (!inbox.isEmpty()) {
                if (!digest.equals(inbox.getFirst().get("payload_hash"))) throw new ApiException(422,"MESSAGE_CONFLICT");
                return "DUPLICATE";
            }
            var prior=db.queryForList("SELECT payload FROM execution_event WHERE execution_id=? AND sequence=?",execution,event.path("sequence").asLong());
            if (!prior.isEmpty()) {
                ObjectNode original=(ObjectNode)json.readTree(prior.getFirst().get("payload").toString()); original.remove("message_id");
                ObjectNode supplied=(ObjectNode)event.deepCopy(); supplied.remove("message_id");
                if (!original.equals(supplied)) throw new ApiException(422,"SEQUENCE_CONFLICT");
                db.update("INSERT INTO inbox_message(consumer_name,message_id,payload_hash) VALUES ('execution',?,?)",event.path("message_id").asString(),digest);
                return "DUPLICATE";
            }
            var attempt=db.queryForMap("SELECT lease_epoch FROM task_attempt WHERE execution_id=? FOR UPDATE",execution);
            long epoch=event.path("lease_epoch").asLong();
            if (epoch>0 && epoch<((Number)attempt.get("lease_epoch")).longValue()) return "STALE";
            db.update("INSERT INTO inbox_message(consumer_name,message_id,payload_hash) VALUES ('execution',?,?)",event.path("message_id").asString(),digest);
            db.update("INSERT INTO execution_event(execution_id,sequence,payload) VALUES (?,?,?)",execution,event.path("sequence").asLong(),content);
            db.update("UPDATE task_attempt SET lease_epoch=GREATEST(lease_epoch,?) WHERE execution_id=?",epoch,execution);
            String lifecycle=task.get("lifecycle").toString();
            JsonNode visibleEvent=event;
            if (TERMINAL.contains(lifecycle) && terminal) return "DUPLICATE";
            if (!TERMINAL.contains(lifecycle)) {
                if (type.equals("execution.accepted.v1") && lifecycle.equals("QUEUED")) {
                    db.update("UPDATE analysis_task SET lifecycle='DISPATCHED' WHERE task_id=?",taskId);
                    db.update("UPDATE task_attempt SET state='ACCEPTED' WHERE execution_id=?",execution);
                } else if (type.equals("execution.started.v1") && !lifecycle.equals("CANCEL_REQUESTED")) {
                    db.update("UPDATE analysis_task SET lifecycle='RUNNING' WHERE task_id=?",taskId);
                    db.update("UPDATE task_attempt SET state='RUNNING' WHERE execution_id=?",execution);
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
                    if (report!=null && state.equals("SUCCEEDED")) db.update("INSERT INTO analysis_report VALUES (?,?,?)",execution,json.writeValueAsString(event.path("payload").path("report_ref")),report);
                    db.update("UPDATE analysis_task SET lifecycle=?,outcome=?,task_completed=? WHERE task_id=?",state,outcome,completed,taskId);
                    db.update("UPDATE task_attempt SET state=? WHERE execution_id=?",type.equals("execution.lost.v1")?"LOST":state,execution);
                }
            }
            long sequence=((Number)task.get("event_sequence")).longValue()+1;
            String eventId="task-event-"+UUID.randomUUID();
            var visible=json.createObjectNode().put("event_id",eventId).put("task_id",taskId).put("task_sequence",sequence);
            visible.set("event",visibleEvent);
            db.update("INSERT INTO task_event(event_id,tenant_id,project_id,task_id,task_sequence,event_type,payload) VALUES (?,?,?,?,?,?,?)",
                eventId,event.path("tenant_id").asString(),event.path("project_id").asString(),taskId,sequence,visibleEvent.path("message_type").asString(),json.writeValueAsString(visible));
            db.update("UPDATE analysis_task SET event_sequence=? WHERE task_id=?",sequence,taskId);
            return "APPLIED";
        });
    }

    @org.springframework.scheduling.annotation.Scheduled(fixedDelay=5000)
    public void repairGaps() {
        var gaps=db.queryForList("""
            SELECT e.payload FROM execution_event e JOIN
              (SELECT execution_id,MAX(sequence) AS last_sequence FROM execution_event GROUP BY execution_id HAVING MAX(sequence)>COUNT(*)) g
              ON e.execution_id=g.execution_id AND e.sequence=g.last_sequence LIMIT 10
            """);
        for (var gap:gaps) {
            try { apply(gap.get("payload").toString().getBytes(StandardCharsets.UTF_8)); }
            catch (RuntimeException e) { /* Coverage stays gap until source history is available. */ }
        }
    }
}
