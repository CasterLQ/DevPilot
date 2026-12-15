package com.devpilot.control.messaging;

import java.util.*;
import java.util.concurrent.TimeUnit;
import org.springframework.amqp.core.*;
import org.springframework.amqp.rabbit.connection.CorrelationData;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import com.devpilot.control.ops.TraceContext;
import com.devpilot.control.persistence.mapper.OutboxMapper;
import com.devpilot.control.persistence.row.PersistenceRows.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.json.JsonMapper;

@Service
public class OutboxPublisher {
    private final OutboxMapper mapper;
    private final TransactionTemplate transactions;
    private final RabbitTemplate rabbit;
    private static final JsonMapper JSON = JsonMapper.builder().build();
    public OutboxPublisher(OutboxMapper mapper,TransactionTemplate transactions,RabbitTemplate rabbit) {
        this.mapper=mapper; this.transactions=transactions; this.rabbit=rabbit;
    }
    public record PublishBatchResult(int sent,int retained) {}
    public PublishBatchResult publishBatch(int limit) {
        if (limit<1 || limit>100) throw new IllegalArgumentException("limit must be 1..100");
        // Claim a single message at a time so the lease cannot expire behind earlier network waits.
        int sent=0,retained=0;
        for (int index=0;index<limit;index++) {
            String token=UUID.randomUUID().toString();
            var row=transactions.execute(status -> {
                var rows=mapper.claimableMessages();
                if (rows.isEmpty()) return null;
                var claimed=rows.getFirst();
                mapper.claimMessage(token,claimed.messageId());
                return claimed;
            });
            if (row==null) break;
            boolean confirmed=false;
            try {
                MessageProperties properties=new MessageProperties();
                properties.setContentType("application/json"); properties.setContentEncoding("UTF-8");
                properties.setMessageId(row.messageId().toString()); properties.setDeliveryMode(MessageDeliveryMode.PERSISTENT);
                properties.setHeader(TraceContext.HEADER_NAME, TraceContext.outboundTraceparent(extractTraceId((byte[])row.payload(), row.messageId().toString())));
                CorrelationData correlation=new CorrelationData(row.messageId().toString());
                rabbit.send(row.exchangeName().toString(),row.routingKey().toString(),
                    new Message((byte[])row.payload(),properties),correlation);
                var confirm=correlation.getFuture().get(5,TimeUnit.SECONDS);
                confirmed=confirm.ack() && correlation.getReturned()==null;
            } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
            catch (Exception e) { /* Lease/Outbox retains unknown delivery for the same message ID. */ }
            if (confirmed) {
                int changed=mapper.markMessageSent(row.messageId(),token);
                sent+=changed;
            } else {
                mapper.releaseMessage(row.messageId(),token);
                retained++;
            }
            if (Thread.currentThread().isInterrupted()) break;
        }
        return new PublishBatchResult(sent,retained);
    }

    static String extractTraceId(byte[] payload, String fallback) {
        try {
            String value = JSON.readTree(payload).path("trace_id").asString("");
            return value != null && !value.isBlank() ? value : fallback;
        } catch (Exception e) {
            return fallback;
        }
    }
}
