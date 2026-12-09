package com.devpilot.control;

import java.net.URI;
import java.net.http.*;
import java.sql.DriverManager;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.UUID;
import java.util.concurrent.*;

import com.devpilot.control.messaging.OutboxPublisher;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.amqp.rabbit.connection.CachingConnectionFactory;
import tools.jackson.databind.json.JsonMapper;

import static org.junit.jupiter.api.Assertions.*;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT,
    properties = "devpilot.publisher.enabled=false")
class M1IntegrationTest {
    @LocalServerPort int port;
    @Autowired JdbcTemplate db;
    @Autowired OutboxPublisher publisher;
    @Autowired RabbitTemplate rabbit;
    final HttpClient http = HttpClient.newHttpClient();
    final JsonMapper json = JsonMapper.builder().build();
    String tenant, token, user;

    @BeforeEach void seed() throws Exception {
        tenant = "t-" + UUID.randomUUID(); user = "same-user"; token = UUID.randomUUID()+"-"+UUID.randomUUID();
        db.update("INSERT INTO tenant(tenant_id) VALUES (?)", tenant);
        db.update("INSERT INTO app_user(tenant_id,user_id) VALUES (?,?)", tenant,user);
        db.update("INSERT INTO access_credential(credential_id,tenant_id,user_id,token_hash) VALUES (?,?,?,?)",
            "c-"+UUID.randomUUID(),tenant,user,HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(token.getBytes(StandardCharsets.UTF_8))));
        db.update("INSERT INTO project(tenant_id,project_id) VALUES (?, 'same-project')",tenant);
        db.update("INSERT INTO project_membership(tenant_id,project_id,user_id,role) VALUES (?, 'same-project',?, 'ANALYST')",tenant,user);
    }

    HttpResponse<String> request(String method, String path, String body, String key, String bearer) throws Exception {
        var builder = HttpRequest.newBuilder(URI.create("http://localhost:"+port+path))
            .header("Authorization","Bearer "+bearer).header("Content-Type","application/json");
        if (key != null) builder.header("Idempotency-Key",key);
        return http.send(builder.method(method,HttpRequest.BodyPublishers.ofString(body)).build(),HttpResponse.BodyHandlers.ofString());
    }
    HttpResponse<String> submit(String key, String message) throws Exception {
        return request("POST","/api/v1/tasks","{\"project_id\":\"same-project\",\"message\":\""+message+"\"}",key,token);
    }

    @Test void atomicAdmissionAndConcurrentIdempotency() throws Exception {
        String key = UUID.randomUUID().toString();
        try (var executor = Executors.newVirtualThreadPerTaskExecutor()) {
            var first = executor.submit(() -> submit(key,"分析"));
            var second = executor.submit(() -> submit(key,"分析"));
            var a=first.get(20,TimeUnit.SECONDS); var b=second.get(20,TimeUnit.SECONDS);
            assertEquals(202,a.statusCode(),a.body()); assertEquals(a.body(),b.body());
            assertEquals(202,b.statusCode(),b.body());
            assertEquals(409,submit(key,"different").statusCode());
            assertEquals(1,db.queryForObject("SELECT COUNT(*) FROM analysis_task WHERE tenant_id=?",Integer.class,tenant));
            assertEquals(1,db.queryForObject("SELECT COUNT(*) FROM task_attempt WHERE tenant_id=?",Integer.class,tenant));
            assertEquals(1,db.queryForObject("SELECT COUNT(*) FROM outbox_event WHERE tenant_id=?",Integer.class,tenant));
        }
    }

    @Test void tenantIsolationRevocationAndImpersonation() throws Exception {
        var admitted=submit("one","hello"); assertEquals(202,admitted.statusCode(),admitted.body());
        String task=json.readTree(admitted.body()).path("task_id").asString();
        String session=json.readTree(admitted.body()).path("session_id").asString();
        String originalToken=token, originalTenant=tenant;
        seed(); // identical project/user IDs, independent tenant
        assertEquals(404,request("GET","/api/v1/tasks/"+task,"",null,token).statusCode());
        assertEquals(404,request("POST","/api/v1/tasks","{\"project_id\":\"same-project\",\"message\":\"x\",\"session_id\":\""+session+"\"}","foreign-session",token).statusCode());
        db.update("UPDATE project_membership SET role='READER' WHERE tenant_id=?",tenant);
        assertEquals(403,submit("reader-submit","x").statusCode());
        assertEquals(422,request("POST","/api/v1/tasks","{\"project_id\":\"same-project\",\"message\":\"x\",\"user_id\":\"victim\"}","forged",originalToken).statusCode());
        db.update("UPDATE project_membership SET enabled=false WHERE tenant_id=?",originalTenant);
        assertEquals(404,request("GET","/api/v1/tasks/"+task,"",null,originalToken).statusCode());
        assertEquals(404,request("POST","/api/v1/tasks","{\"project_id\":\"same-project\",\"message\":\"x\"}","one",originalToken).statusCode());
    }

    @Test void outboxConfirmsAndUnroutableRetention() throws Exception {
        var admitted=submit("publisher","hello"); assertEquals(202,admitted.statusCode(),admitted.body());
        publisher.publishBatch(100);
        assertEquals("SENT",db.queryForObject("SELECT status FROM outbox_event WHERE tenant_id=?",String.class,tenant));
        var factory=new CachingConnectionFactory("127.0.0.1",36672);
        factory.setVirtualHost("devpilot"); factory.setUsername("devpilot_engine");
        factory.setPassword(System.getenv("DEVPILOT_TEST_RABBIT_ENGINE_PASSWORD"));
        try {
            var consumer=new RabbitTemplate(factory);
            String target=db.queryForObject("SELECT message_id FROM outbox_event WHERE tenant_id=?",String.class,tenant);
            var message=consumer.receive("devpilot.analysis.v1",3000);
            while (message!=null && !target.equals(message.getMessageProperties().getMessageId())) message=consumer.receive("devpilot.analysis.v1",3000);
            assertNotNull(message);
            byte[] bytes=message.getBody();
            assertEquals("analysis.requested.v1",json.readTree(bytes).path("message_type").asString());
            // A confirmed send can be followed by a crash before the database mark. Reclaim the same immutable message.
            db.update("UPDATE outbox_event SET status='CLAIMED',claim_token='old-worker',claim_until=TIMESTAMPADD(SECOND,-1,CURRENT_TIMESTAMP(6)) WHERE tenant_id=?",tenant);
            publisher.publishBatch(100);
            var replay=consumer.receive("devpilot.analysis.v1",3000);
            while (replay!=null && !target.equals(replay.getMessageProperties().getMessageId())) replay=consumer.receive("devpilot.analysis.v1",3000);
            assertNotNull(replay); assertEquals(target,replay.getMessageProperties().getMessageId());
            assertArrayEquals(bytes,replay.getBody());
        } finally { factory.destroy(); }
        db.update("UPDATE outbox_event SET status='PENDING', routing_key='unknown.route', available_at=CURRENT_TIMESTAMP(6) WHERE tenant_id=?",tenant);
        publisher.publishBatch(100);
        assertEquals("PENDING",db.queryForObject("SELECT status FROM outbox_event WHERE tenant_id=?",String.class,tenant));
    }

    @Test void rollbackRemovesTaskAttemptGrantAndSession() throws Exception {
        db.update("UPDATE project SET repository_ref='https://invalid.example' WHERE tenant_id=?",tenant);
        assertEquals(422,submit("rollback","hello").statusCode());
        for (String table: new String[]{"analysis_task","task_attempt","execution_grant","analysis_session","outbox_event"})
            assertEquals(0,db.queryForObject("SELECT COUNT(*) FROM "+table+" WHERE tenant_id=?",Integer.class,tenant));
    }

    @Test void redisSessionCsrfAndCredentialRevocation() throws Exception {
        var login=request("POST","/api/v1/auth/session","",null,token);
        assertEquals(200,login.statusCode(),login.body());
        String cookie=login.headers().firstValue("set-cookie").orElseThrow().split(";",2)[0];
        var csrf=http.send(HttpRequest.newBuilder(URI.create("http://localhost:"+port+"/api/v1/auth/csrf")).header("Cookie",cookie).GET().build(),HttpResponse.BodyHandlers.ofString());
        assertEquals(200,csrf.statusCode());
        var csrfValue=json.readTree(csrf.body());
        var denied=http.send(HttpRequest.newBuilder(URI.create("http://localhost:"+port+"/api/v1/tasks")).header("Cookie",cookie)
            .header("Content-Type","application/json").header("Idempotency-Key","csrf").POST(HttpRequest.BodyPublishers.ofString("{\"project_id\":\"same-project\",\"message\":\"hi\"}")).build(),HttpResponse.BodyHandlers.ofString());
        assertEquals(403,denied.statusCode());
        var allowed=http.send(HttpRequest.newBuilder(URI.create("http://localhost:"+port+"/api/v1/tasks")).header("Cookie",cookie)
            .header(csrfValue.path("header_name").asString(),csrfValue.path("token").asString())
            .header("Content-Type","application/json").header("Idempotency-Key","csrf").POST(HttpRequest.BodyPublishers.ofString("{\"project_id\":\"same-project\",\"message\":\"hi\"}")).build(),HttpResponse.BodyHandlers.ofString());
        assertEquals(202,allowed.statusCode(),allowed.body());
        db.update("UPDATE access_credential SET enabled=false WHERE tenant_id=?",tenant);
        var revoked=http.send(HttpRequest.newBuilder(URI.create("http://localhost:"+port+"/api/v1/tasks/missing")).header("Cookie",cookie).GET().build(),HttpResponse.BodyHandlers.ofString());
        assertEquals(401,revoked.statusCode());
    }

    @Test void databaseAccountsCannotCrossBoundariesOrPerformControlDdl() throws Exception {
        assertThrows(org.springframework.dao.DataAccessException.class,()->db.execute("CREATE TABLE forbidden_ddl(id INT)"));
        assertThrows(org.springframework.dao.DataAccessException.class,()->db.queryForObject("SELECT COUNT(*) FROM devpilot_engine.engine_schema_version",Integer.class));
        try (var connection=DriverManager.getConnection(System.getenv("DEVPILOT_DB_URL").replace("/devpilot_control?","/devpilot_engine?"),"devpilot_engine",System.getenv("DEVPILOT_TEST_ENGINE_DB_PASSWORD"));
             var statement=connection.createStatement()) {
            assertThrows(java.sql.SQLException.class,()->statement.executeQuery("SELECT * FROM devpilot_control.analysis_task"));
        }
    }

    @Test void jsonProfileAndReadiness() throws Exception {
        assertEquals(401,request("GET","/api/v1/tasks/missing","",null,"invalid").statusCode());
        assertEquals(400,request("POST","/api/v1/tasks","{\"n\":"+"1".repeat(1001)+"}","bad",token).statusCode());
        assertEquals(200,request("GET","/actuator/health/readiness","",null,token).statusCode());
    }

    @Test void largestSupplementaryUnicodeMessageIsAccepted() throws Exception {
        var response=submit("max-unicode","🔍".repeat(16384));
        assertEquals(202,response.statusCode(),response.body());
        assertEquals(65536,db.queryForObject("SELECT OCTET_LENGTH(goal) FROM analysis_task WHERE tenant_id=?",Integer.class,tenant));
    }
}
