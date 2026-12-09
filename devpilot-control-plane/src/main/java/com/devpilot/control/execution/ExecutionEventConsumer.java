package com.devpilot.control.execution;

import java.util.HashMap;
import java.util.concurrent.TimeUnit;
import com.devpilot.contracts.ContractException;
import com.devpilot.control.security.ApiException;
import com.rabbitmq.client.Channel;
import org.springframework.amqp.core.*;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.amqp.rabbit.connection.CorrelationData;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.stereotype.Component;

@Component
public class ExecutionEventConsumer {
    private final TaskProjectionService projection;
    private final RabbitTemplate rabbit;
    public ExecutionEventConsumer(TaskProjectionService projection,RabbitTemplate rabbit) { this.projection=projection; this.rabbit=rabbit; }
    @RabbitListener(queues="devpilot.execution-events.v1",ackMode="MANUAL",concurrency="1")
    public void receive(Message message,Channel channel) throws Exception {
        long tag=message.getMessageProperties().getDeliveryTag();
        try {
            projection.apply(message.getBody());
            if (Boolean.getBoolean("devpilot.test.haltAfterProjection")) Runtime.getRuntime().halt(75);
            channel.basicAck(tag,false);
        } catch (ContractException e) { channel.basicNack(tag,false,false); }
        catch (ApiException e) {
            if (e.status()<500) channel.basicNack(tag,false,false); else retry(message,channel,tag);
        } catch (Exception e) { retry(message,channel,tag); }
    }
    private void retry(Message message,Channel channel,long tag) throws Exception {
        var headers=message.getMessageProperties().getHeaders();
        int count=((Number)headers.getOrDefault("x-devpilot-retry",0)).intValue();
        if (count>=3) { channel.basicNack(tag,false,false); return; }
        var properties=new MessageProperties();
        properties.setHeaders(new HashMap<>(headers)); properties.setHeader("x-devpilot-retry",count+1);
        properties.setMessageId(message.getMessageProperties().getMessageId()); properties.setContentType("application/json");
        properties.setDeliveryMode(MessageDeliveryMode.PERSISTENT);
        var correlation=new CorrelationData();
        try {
            rabbit.send("devpilot.result-retry",message.getMessageProperties().getReceivedRoutingKey(),new Message(message.getBody(),properties),correlation);
            if (correlation.getFuture().get(5,TimeUnit.SECONDS).ack() && correlation.getReturned()==null) channel.basicAck(tag,false);
            else channel.basicNack(tag,false,true);
        } catch (Exception e) { channel.basicNack(tag,false,true); }
    }
}
