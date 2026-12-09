package com.devpilot.probes;

import java.util.Map;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

import org.flywaydb.core.Flyway;
import org.junit.jupiter.api.Test;
import org.springframework.amqp.core.Queue;
import org.springframework.amqp.rabbit.connection.CorrelationData;
import org.springframework.amqp.rabbit.core.RabbitAdmin;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.SpringBootConfiguration;
import org.springframework.boot.autoconfigure.EnableAutoConfiguration;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.ApplicationContext;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.web.FilterChainProxy;
import org.springframework.session.Session;
import org.springframework.session.SessionRepository;
import org.springframework.session.data.redis.config.annotation.web.http.EnableRedisHttpSession;
import org.testcontainers.containers.GenericContainer;
import org.testcontainers.utility.DockerImageName;

import static org.assertj.core.api.Assertions.assertThat;

@SpringBootTest(classes = RuntimeCompatibilityTest.ProbeApplication.class)
class RuntimeCompatibilityTest {
    @SpringBootConfiguration
    @EnableAutoConfiguration
    @EnableRedisHttpSession(redisNamespace = "devpilot:m0:session")
    static class ProbeApplication {}

    @Autowired ApplicationContext context;
    @Autowired JdbcTemplate jdbc;
    @Autowired Flyway flyway;
    @Autowired RabbitTemplate rabbit;
    @Autowired @SuppressWarnings("rawtypes") SessionRepository sessions;

    @Test
    void jdbcFlywayAndSecurityLoadWithUtf8Data() {
        assertThat(context.getBean(FilterChainProxy.class)).isNotNull();
        assertThat(flyway.info().current().getVersion().getVersion()).isEqualTo("1");
        String id = UUID.randomUUID().toString();
        try {
            jdbc.update("INSERT INTO m0_java_probe VALUES (?, ?)", id, "审批报告\n中文来源");
            assertThat(jdbc.queryForObject("SELECT body FROM m0_java_probe WHERE id=?", String.class, id))
                .isEqualTo("审批报告\n中文来源");
        } finally {
            jdbc.update("DELETE FROM m0_java_probe WHERE id=?", id);
        }
    }

    @Test
    @SuppressWarnings("unchecked")
    void springSessionPersistsAndRevokesRedisSession() {
        Session session = sessions.createSession();
        session.setAttribute("tenant_id", "m0-tenant");
        try {
            sessions.save(session);
            Session restored = sessions.findById(session.getId());
            assertThat(restored.<String>getAttribute("tenant_id"))
                .isEqualTo("m0-tenant");
        } finally {
            sessions.deleteById(session.getId());
        }
        assertThat(sessions.findById(session.getId())).isNull();
    }

    @Test
    void rabbitPublisherConfirmationAndConsumerRoundTrip() throws Exception {
        String queue = "devpilot.m0." + UUID.randomUUID();
        RabbitAdmin admin = new RabbitAdmin(rabbit.getConnectionFactory());
        admin.declareQueue(new Queue(queue, true, false, false));
        try {
            CorrelationData correlation = new CorrelationData(UUID.randomUUID().toString());
            rabbit.convertAndSend("", queue, "分析请求\n中文", correlation);
            assertThat(correlation.getFuture().get(15, TimeUnit.SECONDS).ack()).isTrue();
            assertThat(rabbit.receiveAndConvert(queue, 10000)).isEqualTo("分析请求\n中文");
        } finally {
            admin.deleteQueue(queue);
        }
    }

    @Test
    void testcontainersCanCreateExecAndRemoveProbeContainer() throws Exception {
        var image = DockerImageName.parse(
            "redis@sha256:7958cfbb9d152f87dadfbc89f1b0b15938f0b81ff8982feb327476f4911935c3");
        try (var container = new GenericContainer<>(image)
                .withLabels(Map.of("devpilot.stage", "M0"))
                .withCommand("redis-server", "--save", "", "--appendonly", "no")) {
            container.start();
            var result = container.execInContainer("redis-cli", "PING");
            assertThat(result.getExitCode()).isZero();
            assertThat(result.getStdout().trim()).isEqualTo("PONG");
        }
    }
}
