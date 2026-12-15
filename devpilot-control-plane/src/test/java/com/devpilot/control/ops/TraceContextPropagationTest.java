package com.devpilot.control.ops;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.*;

import com.devpilot.control.execution.EngineClient;
import com.devpilot.control.messaging.OutboxPublisher;
import com.devpilot.control.persistence.mapper.OutboxMapper;
import com.devpilot.control.persistence.row.PersistenceRows.OutboxMessageRow;
import com.devpilot.control.resource.ResourceEngineClient;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.amqp.core.Message;
import org.springframework.amqp.rabbit.connection.CorrelationData;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.transaction.support.TransactionCallback;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.json.JsonMapper;

class TraceContextPropagationTest {
    @AfterEach
    void cleanup() {
        TraceContext.clear();
    }

    @Test
    void parsesValidTraceparentAndRejectsInvalidOrZeroIds() {
        String inbound = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01";
        var parsed = TraceContext.parse(inbound);
        assertNotNull(parsed);
        assertEquals("4bf92f3577b34da6a3ce929d0e0e4736", parsed.traceId());
        assertEquals("00f067aa0ba902b7", parsed.spanId());
        assertEquals("01", parsed.flags());

        assertNull(TraceContext.parse("00-00000000000000000000000000000000-00f067aa0ba902b7-01"));
        assertNull(TraceContext.parse("00-4bf92f3577b34da6a3ce929d0e0e4736-0000000000000000-01"));
        assertNull(TraceContext.parse("malformed"));

        TraceContext.bindInbound(inbound);
        String outbound = TraceContext.outboundTraceparent(null);
        var child = TraceContext.parse(outbound);
        assertNotNull(child);
        assertEquals("4bf92f3577b34da6a3ce929d0e0e4736", child.traceId());
        assertNotEquals("00f067aa0ba902b7", child.spanId());
        assertEquals("trace-4bf92f3577b34da6a3ce929d0e0e4736", TraceContext.appTraceId());
    }

    @Test
    void outboxPublisherInjectsW3cTraceparentHeaderMatchingEnvelopeTraceId() {
        String w3cTraceId = "a1b2c3d4e5f60718293a4b5c6d7e8f90";
        byte[] payload = ("{\"trace_id\":\"trace-" + w3cTraceId + "\"}").getBytes(StandardCharsets.UTF_8);

        OutboxMapper mapper = mock(OutboxMapper.class);
        OutboxMessageRow row = new OutboxMessageRow("msg-1", "devpilot.commands", "analysis.requested.v1", payload);
        when(mapper.claimableMessages()).thenReturn(List.of(row), List.of());
        when(mapper.markMessageSent(eq("msg-1"), any())).thenReturn(1);

        TransactionTemplate tx = mock(TransactionTemplate.class);
        when(tx.execute(any())).thenAnswer(invocation -> {
            TransactionCallback<?> cb = invocation.getArgument(0);
            return cb.doInTransaction(null);
        });

        RabbitTemplate rabbit = mock(RabbitTemplate.class);
        doAnswer(invocation -> {
            CorrelationData corr = invocation.getArgument(3);
            corr.getFuture().complete(new CorrelationData.Confirm(true, null));
            return null;
        }).when(rabbit).send(eq("devpilot.commands"), eq("analysis.requested.v1"), any(Message.class), any(CorrelationData.class));

        OutboxPublisher publisher = new OutboxPublisher(mapper, tx, rabbit);
        var result = publisher.publishBatch(5);
        assertEquals(1, result.sent());

        ArgumentCaptor<Message> msgCaptor = ArgumentCaptor.forClass(Message.class);
        verify(rabbit).send(eq("devpilot.commands"), eq("analysis.requested.v1"), msgCaptor.capture(), any(CorrelationData.class));
        Object header = msgCaptor.getValue().getMessageProperties().getHeader(TraceContext.HEADER_NAME);
        assertInstanceOf(String.class, header);
        var parsed = TraceContext.parse((String) header);
        assertNotNull(parsed);
        assertEquals(w3cTraceId, parsed.traceId());
    }

    @Test
    void httpClientsInjectW3cTraceparentPreservingInboundTraceId() throws Exception {
        String traceId = "4bf92f3577b34da6a3ce929d0e0e4736";
        String inbound = "00-" + traceId + "-00f067aa0ba902b7-01";
        AtomicReference<String> seenResourceHeader = new AtomicReference<>();
        AtomicReference<String> seenLeaseHeader = new AtomicReference<>();

        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/internal/v1/resources/search", exchange -> {
            seenResourceHeader.set(exchange.getRequestHeaders().getFirst(TraceContext.HEADER_NAME));
            byte[] resp = "{\"hits\":[]}".getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(200, resp.length);
            exchange.getResponseBody().write(resp);
            exchange.close();
        });
        server.createContext("/internal/v1/executions/exec-1/lease", exchange -> {
            seenLeaseHeader.set(exchange.getRequestHeaders().getFirst(TraceContext.HEADER_NAME));
            byte[] resp = "{\"active\":true}".getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(200, resp.length);
            exchange.getResponseBody().write(resp);
            exchange.close();
        });
        server.start();
        try {
            String baseUrl = "http://127.0.0.1:" + server.getAddress().getPort();
            MockEnvironment env = new MockEnvironment()
                .withProperty("DEVPILOT_ENGINE_URL", baseUrl)
                .withProperty("DEVPILOT_ENGINE_TOKEN", "test-token");

            TraceContext.bindInbound(inbound);
            ResourceEngineClient resourceClient = new ResourceEngineClient(env);
            Map<String, Object> searchRes = resourceClient.call("search", Map.of("tenant_id", "t1"), Map.of("query", "q"));
            assertNotNull(searchRes);
            var parsedRes = TraceContext.parse(seenResourceHeader.get());
            assertNotNull(parsedRes);
            assertEquals(traceId, parsedRes.traceId());
            assertNotEquals("00f067aa0ba902b7", parsedRes.spanId());

            EngineClient engineClient = new EngineClient(env);
            var commandNode = JsonMapper.builder().build().readTree(
                "{\"tenant_id\":\"t1\",\"project_id\":\"p1\",\"task_id\":\"task-1\",\"execution_id\":\"exec-1\",\"generation\":1,\"trace_id\":\"trace-" + traceId + "\"}"
            );
            var leaseRes = engineClient.lease(commandNode);
            assertTrue(leaseRes.path("active").asBoolean());
            var parsedLease = TraceContext.parse(seenLeaseHeader.get());
            assertNotNull(parsedLease);
            assertEquals(traceId, parsedLease.traceId());
        } finally {
            server.stop(0);
        }
    }
}
