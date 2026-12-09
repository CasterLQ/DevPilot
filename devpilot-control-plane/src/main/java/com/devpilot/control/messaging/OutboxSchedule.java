package com.devpilot.control.messaging;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

@Component
@ConditionalOnProperty(name="devpilot.publisher.enabled",havingValue="true",matchIfMissing=true)
public class OutboxSchedule {
    private final OutboxPublisher publisher;
    public OutboxSchedule(OutboxPublisher publisher) { this.publisher=publisher; }
    @Scheduled(fixedDelayString="${devpilot.publisher.delay-ms:1000}")
    public void publish() { publisher.publishBatch(10); }
}
