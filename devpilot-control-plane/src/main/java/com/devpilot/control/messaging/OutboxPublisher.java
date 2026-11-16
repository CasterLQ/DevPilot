package com.devpilot.control.messaging;

import java.util.*;
import java.util.concurrent.TimeUnit;
import org.springframework.amqp.core.*;
import org.springframework.amqp.rabbit.connection.CorrelationData;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

@Service
public class OutboxPublisher {
    private final JdbcTemplate db;
    private final TransactionTemplate transactions;
    private final RabbitTemplate rabbit;
    public OutboxPublisher(JdbcTemplate db,TransactionTemplate transactions,RabbitTemplate rabbit) {
        this.db=db; this.transactions=transactions; this.rabbit=rabbit;
    }
    public record PublishBatchResult(int sent,int retained) {}
    public PublishBatchResult publishBatch(int limit) {
        if (limit<1 || limit>100) throw new IllegalArgumentException("limit must be 1..100");
        // Claim a single message at a time so the lease cannot expire behind earlier network waits.
        int sent=0,retained=0;
        for (int index=0;index<limit;index++) {
            String token=UUID.randomUUID().toString();
            var row=transactions.execute(status -> {
                var rows=db.queryForList("""
                    SELECT message_id,exchange_name,routing_key,payload FROM outbox_event
                    WHERE (status='PENDING' AND available_at<=CURRENT_TIMESTAMP(6))
                       OR (status='CLAIMED' AND claim_until<CURRENT_TIMESTAMP(6))
                    ORDER BY created_at,message_id LIMIT 1 FOR UPDATE SKIP LOCKED
                    """);
                if (rows.isEmpty()) return null;
                var claimed=rows.getFirst();
                db.update("UPDATE outbox_event SET status='CLAIMED',claim_token=?,claim_until=TIMESTAMPADD(SECOND,30,CURRENT_TIMESTAMP(6)),attempts=attempts+1 WHERE message_id=?",
                    token,claimed.get("message_id"));
                return claimed;
            });
            if (row==null) break;
            boolean confirmed=false;
            try {
                MessageProperties properties=new MessageProperties();
                properties.setContentType("application/json"); properties.setContentEncoding("UTF-8");
                properties.setMessageId(row.get("message_id").toString()); properties.setDeliveryMode(MessageDeliveryMode.PERSISTENT);
                CorrelationData correlation=new CorrelationData(row.get("message_id").toString());
                rabbit.send(row.get("exchange_name").toString(),row.get("routing_key").toString(),
                    new Message((byte[])row.get("payload"),properties),correlation);
                var confirm=correlation.getFuture().get(5,TimeUnit.SECONDS);
                confirmed=confirm.ack() && correlation.getReturned()==null;
            } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
            catch (Exception e) { /* Lease/Outbox retains unknown delivery for the same message ID. */ }
            if (confirmed) {
                int changed=db.update("""
                    UPDATE outbox_event SET status='SENT',sent_at=CURRENT_TIMESTAMP(6),claim_token=NULL,claim_until=NULL
                      WHERE message_id=? AND status='CLAIMED' AND claim_token=?
                    """,row.get("message_id"),token);
                sent+=changed;
            } else {
                db.update("""
                    UPDATE outbox_event SET status='PENDING',available_at=TIMESTAMPADD(SECOND,10,CURRENT_TIMESTAMP(6)),claim_token=NULL,claim_until=NULL
                      WHERE message_id=? AND status='CLAIMED' AND claim_token=?
                    """,row.get("message_id"),token);
                retained++;
            }
            if (Thread.currentThread().isInterrupted()) break;
        }
        return new PublishBatchResult(sent,retained);
    }
}
