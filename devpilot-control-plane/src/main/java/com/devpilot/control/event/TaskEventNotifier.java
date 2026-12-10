package com.devpilot.control.event;

import java.nio.charset.StandardCharsets;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.TimeUnit;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.data.redis.connection.Message;
import org.springframework.data.redis.connection.MessageListener;
import org.springframework.data.redis.connection.RedisConnectionFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.listener.ChannelTopic;
import org.springframework.data.redis.listener.RedisMessageListenerContainer;
import org.springframework.stereotype.Component;

/**
 * Event-driven SSE wake-up bus backed by Redis Pub/Sub with local in-JVM fast path.
 * MySQL remains the authoritative durable event log (supporting Last-Event-ID replay);
 * this notifier eliminates 500ms idle DB polling by waking SSE emitters immediately on commit.
 */
@Component
public class TaskEventNotifier implements MessageListener {
    public static final String CHANNEL = "devpilot:task-events:v1";

    private final StringRedisTemplate redis;
    private final ConcurrentHashMap<String, CopyOnWriteArrayList<ArrayBlockingQueue<Long>>> subscribers =
            new ConcurrentHashMap<>();

    public TaskEventNotifier(ObjectProvider<StringRedisTemplate> redisProvider) {
        this.redis = redisProvider != null ? redisProvider.getIfAvailable() : null;
    }

    /** Package-private constructor for isolated unit tests without Spring/Redis. */
    TaskEventNotifier() {
        this.redis = null;
    }

    public Subscription subscribe(String tenantId, String taskId) {
        String key = keyOf(tenantId, taskId);
        ArrayBlockingQueue<Long> queue = new ArrayBlockingQueue<>(1);
        subscribers.computeIfAbsent(key, ignored -> new CopyOnWriteArrayList<>()).add(queue);
        return new Subscription(key, queue);
    }

    /**
     * Notify local and cross-replica SSE streams after a task_event commit succeeds.
     * Best-effort on Redis so a transient Redis outage never fails event projection.
     */
    public void publish(String tenantId, String taskId, long sequence) {
        dispatchLocal(tenantId, taskId, sequence);
        if (redis != null) {
            try {
                redis.convertAndSend(CHANNEL, encode(tenantId, taskId, sequence));
            } catch (RuntimeException ignored) {
                // Local subscribers already woke; remote replicas reconcile on heartbeat tick.
            }
        }
    }

    @Override
    public void onMessage(Message message, byte[] pattern) {
        if (message == null || message.getBody() == null) {
            return;
        }
        String raw = new String(message.getBody(), StandardCharsets.UTF_8);
        String[] parts = raw.split("\t", 3);
        if (parts.length != 3) {
            return;
        }
        try {
            long seq = Long.parseLong(parts[2]);
            dispatchLocal(parts[0], parts[1], seq);
        } catch (NumberFormatException ignored) {
            // Ignore malformed external messages.
        }
    }

    int activeSubscriberCount(String tenantId, String taskId) {
        var list = subscribers.get(keyOf(tenantId, taskId));
        return list == null ? 0 : list.size();
    }

    private void dispatchLocal(String tenantId, String taskId, long sequence) {
        var list = subscribers.get(keyOf(tenantId, taskId));
        if (list == null || list.isEmpty()) {
            return;
        }
        for (ArrayBlockingQueue<Long> queue : list) {
            // Coalesce burst signals into a single pending wakeup token.
            queue.offer(sequence);
        }
    }

    private static String keyOf(String tenantId, String taskId) {
        return tenantId + "\0" + taskId;
    }

    private static String encode(String tenantId, String taskId, long sequence) {
        return tenantId + "\t" + taskId + "\t" + sequence;
    }

    public final class Subscription implements AutoCloseable {
        private final String key;
        private final ArrayBlockingQueue<Long> queue;

        private Subscription(String key, ArrayBlockingQueue<Long> queue) {
            this.key = key;
            this.queue = queue;
        }

        public boolean awaitSignal(long timeoutMs) throws InterruptedException {
            if (timeoutMs <= 0) {
                return queue.poll() != null;
            }
            Long signal = queue.poll(timeoutMs, TimeUnit.MILLISECONDS);
            if (signal != null) {
                queue.clear();
                return true;
            }
            return false;
        }

        /** Immediately unblock a waiting stream worker (e.g., on client disconnect or timeout). */
        public void wake() {
            queue.offer(-1L);
        }

        @Override
        public void close() {
            subscribers.computeIfPresent(key, (k, list) -> {
                list.remove(queue);
                return list.isEmpty() ? null : list;
            });
        }
    }

    @Configuration
    static class RedisPubSubConfig {
        @Bean
        RedisMessageListenerContainer taskEventListenerContainer(
                RedisConnectionFactory connectionFactory, TaskEventNotifier notifier) {
            RedisMessageListenerContainer container = new RedisMessageListenerContainer();
            container.setConnectionFactory(connectionFactory);
            container.addMessageListener(notifier, new ChannelTopic(CHANNEL));
            return container;
        }
    }
}
