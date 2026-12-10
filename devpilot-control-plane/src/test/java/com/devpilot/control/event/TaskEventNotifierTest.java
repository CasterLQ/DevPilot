package com.devpilot.control.event;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.charset.StandardCharsets;
import org.junit.jupiter.api.Test;
import org.springframework.data.redis.connection.DefaultMessage;

class TaskEventNotifierTest {

    @Test
    void publishWakesMatchingSubscriberImmediatelyAndIsolatesOtherScopes() throws Exception {
        TaskEventNotifier notifier = new TaskEventNotifier();
        try (var target = notifier.subscribe("tenant-a", "task-1");
             var otherTask = notifier.subscribe("tenant-a", "task-2");
             var otherTenant = notifier.subscribe("tenant-b", "task-1")) {

            assertEquals(1, notifier.activeSubscriberCount("tenant-a", "task-1"));
            notifier.publish("tenant-a", "task-1", 4L);

            assertTrue(target.awaitSignal(100));
            assertFalse(otherTask.awaitSignal(20));
            assertFalse(otherTenant.awaitSignal(20));
        }
        assertEquals(0, notifier.activeSubscriberCount("tenant-a", "task-1"));
    }

    @Test
    void redisMessageDecodesAndWakesRemoteReplicaSubscribers() throws Exception {
        TaskEventNotifier notifier = new TaskEventNotifier();
        try (var sub = notifier.subscribe("local", "task-remote-9")) {
            byte[] channel = TaskEventNotifier.CHANNEL.getBytes(StandardCharsets.UTF_8);
            byte[] payload = "local\ttask-remote-9\t12".getBytes(StandardCharsets.UTF_8);
            notifier.onMessage(new DefaultMessage(channel, payload), null);

            assertTrue(sub.awaitSignal(100));

            // Malformed payload is safely ignored without throwing.
            notifier.onMessage(
                    new DefaultMessage(channel, "bad-payload".getBytes(StandardCharsets.UTF_8)), null);
            assertFalse(sub.awaitSignal(10));
        }
    }

    @Test
    void wakeImmediatelyUnblocksWaitingSubscriberOnDisconnect() throws Exception {
        TaskEventNotifier notifier = new TaskEventNotifier();
        try (var sub = notifier.subscribe("local", "task-close")) {
            Thread waker = new Thread(() -> {
                try {
                    Thread.sleep(25);
                } catch (InterruptedException ignored) {
                    Thread.currentThread().interrupt();
                }
                sub.wake();
            });
            long started = System.nanoTime();
            waker.start();
            assertTrue(sub.awaitSignal(5000));
            long elapsedMs = (System.nanoTime() - started) / 1_000_000L;
            waker.join(1000);
            assertTrue(elapsedMs < 1000, "Expected wake() to unblock immediately, took " + elapsedMs + "ms");
        }
    }
}
