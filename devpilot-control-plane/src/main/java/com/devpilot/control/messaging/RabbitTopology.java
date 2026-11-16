package com.devpilot.control.messaging;

import org.springframework.amqp.core.*;
import org.springframework.context.annotation.*;

@Configuration
public class RabbitTopology {
    @Bean Declarables topology() {
        var commands=new TopicExchange("devpilot.commands",true,false);
        var events=new TopicExchange("devpilot.events",true,false);
        var dead=new TopicExchange("devpilot.dead",true,false);
        var analysis=QueueBuilder.durable("devpilot.analysis.v1").deadLetterExchange("devpilot.dead").build();
        var control=QueueBuilder.durable("devpilot.execution-control.v1").deadLetterExchange("devpilot.dead").build();
        var results=QueueBuilder.durable("devpilot.execution-events.v1").deadLetterExchange("devpilot.dead").build();
        var dlq=QueueBuilder.durable("devpilot.dlq.v1").build();
        var retry=QueueBuilder.durable("devpilot.analysis.retry.v1").ttl(10000)
            .deadLetterExchange("devpilot.commands").deadLetterRoutingKey("analysis.requested.v1").build();
        return new Declarables(commands,events,dead,analysis,control,results,dlq,retry,
            BindingBuilder.bind(analysis).to(commands).with("analysis.requested.v1"),
            BindingBuilder.bind(control).to(commands).with("execution.cancel.requested.v1"),
            BindingBuilder.bind(results).to(events).with("execution.#"),
            BindingBuilder.bind(dlq).to(dead).with("#"));
    }
}
