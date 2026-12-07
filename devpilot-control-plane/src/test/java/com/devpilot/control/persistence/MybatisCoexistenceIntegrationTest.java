package com.devpilot.control.persistence;

import com.devpilot.contracts.ContractValidator;
import com.devpilot.control.persistence.mapper.*;
import com.devpilot.control.persistence.row.ProductRows.*;
import com.devpilot.control.persistence.row.ResourceRows.*;
import com.devpilot.control.project.AuthorizationService;
import com.devpilot.control.resource.*;
import com.devpilot.control.security.*;
import com.devpilot.control.task.*;
import com.devpilot.control.execution.*;
import com.devpilot.control.quota.QuotaService;
import com.devpilot.control.integration.github.webhook.WebhookService;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.RedisScript;
import org.springframework.mock.env.MockEnvironment;
import java.util.*;
import java.util.concurrent.*;
import javax.sql.DataSource;
import org.apache.ibatis.session.SqlSessionFactory;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.autoconfigure.EnableAutoConfiguration;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.ApplicationContext;
import org.springframework.context.annotation.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.json.JsonMapper;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

/** Run with a real, V11-migrated MySQL. Only isolated fixture rows are mutated; no worker is started. */
@SpringBootTest(classes=MybatisCoexistenceIntegrationTest.Config.class, webEnvironment=SpringBootTest.WebEnvironment.NONE,
    properties={"DEVPILOT_GITHUB_WEBHOOK_ENABLED=true","DEVPILOT_GITHUB_WEBHOOK_SECRET=phase2-fixture"})
class MybatisCoexistenceIntegrationTest {
    @Configuration(proxyBeanMethods=false)
    @EnableAutoConfiguration
    @Import({MybatisConfiguration.class, AuthorizationService.class, ConversationService.class, TaskApplicationService.class,
        ExecutionAuthorizationController.class, QuotaService.class, WebhookService.class})
    static class Config {
        @Bean ContractValidator contracts() throws Exception { return new ContractValidator(); }
        @Bean EngineClient engine() { return mock(EngineClient.class); }
        @Bean StringRedisTemplate stringRedisTemplate() { return mock(StringRedisTemplate.class); }
    }
    @Autowired JdbcTemplate db;
    @Autowired TransactionTemplate tx;
    @Autowired ProductQueryMapper products;
    @Autowired KnowledgeQueryMapper knowledge;
    @Autowired McpCheckMapper checks;
    @Autowired ConversationMapper conversations;
    @Autowired ConversationService deletion;
    @Autowired TaskApplicationService admission;
    @Autowired SqlSessionFactory sessions;
    @Autowired ApplicationContext context;
    @Autowired QuotaService quota;
    @Autowired WebhookService webhook;
    @Autowired WebhookMapper webhookMapper;
    @Autowired TaskMapper taskMapper;
    @Autowired GovernanceMapper governanceMapper;
    @Autowired EngineClient engine;
    @Autowired StringRedisTemplate redis;
    final JsonMapper json=JsonMapper.builder().build();
    String tenant, session, credential;
    Actor actor;

    @BeforeAll static void requireIsolatedDatabase() {
        assertTrue(System.getenv().getOrDefault("DEVPILOT_DB_URL", "").contains("/devpilot_mybatis_phase1"),
            "Use the isolated devpilot_mybatis_phase1 schema; shared workers must not consume test outbox rows");
    }

    @BeforeEach void seed() {
        String suffix=UUID.randomUUID().toString(); tenant="mp-"+suffix;
        session="session-"+suffix;credential="credential-"+suffix;actor=new Actor(tenant,"owner",credential);
        db.update("INSERT INTO tenant(tenant_id) VALUES (?)",tenant);
        db.update("INSERT INTO app_user(tenant_id,user_id) VALUES (?,'owner')",tenant);
        db.update("INSERT INTO access_credential(credential_id,tenant_id,user_id,token_hash) VALUES (?,?,'owner',?)",credential,tenant,suffix.replace("-","")+"0".repeat(32));
        db.update("INSERT INTO project(tenant_id,project_id,resources_initialized) VALUES (?,'project',true)",tenant);
        db.update("INSERT INTO project_membership(tenant_id,project_id,user_id,role) VALUES (?,'project','owner','ADMIN')",tenant);
        db.update("INSERT INTO analysis_session(tenant_id,session_id,project_id,user_id,created_at) VALUES (?,?,'project','owner','2026-11-17 01:02:03.123456')",tenant,session);
    }
    @AfterEach void cleanup() {
        // FK order is explicit; no shared project data or queues are touched.
        for (String table:List.of("quota_reservation","quota_policy","quota_bucket","github_webhook_binding","github_webhook_delivery"))
            db.update("DELETE FROM "+table+" WHERE tenant_id=?",tenant);
        db.update("DELETE FROM outbox_event WHERE tenant_id=?",tenant);
        db.update("DELETE FROM audit_event WHERE tenant_id=?",tenant);
        db.update("DELETE FROM execution_event WHERE execution_id IN (SELECT execution_id FROM analysis_task WHERE tenant_id=?)",tenant);
        db.update("DELETE FROM execution_grant WHERE tenant_id=?",tenant);
        db.update("DELETE FROM task_attempt WHERE tenant_id=?",tenant);
        db.update("DELETE FROM analysis_task WHERE tenant_id=?",tenant);
        for (String table:List.of("analysis_session","resource_check","knowledge_document","project_membership","project","access_credential","app_user","tenant"))
            db.update("DELETE FROM "+table+" WHERE tenant_id=?",tenant);
    }
    ResourceCheck check(String id) { return new ResourceCheck(id,tenant,"project","owner","{\"ok\":true,\"text\":\"中文😀\\r\\n\"}"); }
    ConversationQuery conversationQuery() { return new ConversationQuery(tenant,"project","owner",20,0); }
    String deletedAt() { return db.queryForObject("SELECT CAST(deleted_at AS CHAR) FROM analysis_session WHERE tenant_id=? AND session_id=?",String.class,tenant,session); }

    @Test void sameDataSourceRollbackAndReadYourWritesInBothDirections() {
        assertEquals(1,context.getBeansOfType(DataSource.class).size());
        assertEquals(1,context.getBeansOfType(PlatformTransactionManager.class).size());
        assertSame(context.getBean(DataSource.class),sessions.getConfiguration().getEnvironment().getDataSource());
        assertEquals(org.apache.ibatis.session.LocalCacheScope.STATEMENT,sessions.getConfiguration().getLocalCacheScope());
        assertFalse(sessions.getConfiguration().isCacheEnabled());
        assertThrows(IllegalStateException.class,()->tx.executeWithoutResult(status->{
            checks.insertCheck(check("check-"+tenant));
            db.update("UPDATE analysis_session SET deleted_at=CURRENT_TIMESTAMP(6) WHERE tenant_id=?",tenant);
            assertEquals(0,products.countConversations(conversationQuery()));
            throw new IllegalStateException("rollback");
        }));
        assertNull(checks.latestCheck(tenant,"project","owner")); assertNull(deletedAt());
        assertThrows(IllegalStateException.class,()->tx.executeWithoutResult(status->{
            assertEquals(1,products.countConversations(conversationQuery()));
            db.update("UPDATE analysis_session SET deleted_at=CURRENT_TIMESTAMP(6) WHERE tenant_id=?",tenant);
            assertEquals(0,products.countConversations(conversationQuery()));
            db.update("UPDATE analysis_session SET deleted_at=NULL WHERE tenant_id=?",tenant);
            conversations.markDeleted(tenant,"project","owner",session);
            assertNotNull(deletedAt());
            throw new IllegalStateException("reverse rollback");
        }));
        assertNull(deletedAt());
    }

    @Test void mapperLockBlocksIndependentJdbcConnectionUntilTransactionEnds() throws Exception {
        try(var executor=Executors.newVirtualThreadPerTaskExecutor()) {
            var started=new CountDownLatch(1);
            var pending=new java.util.concurrent.atomic.AtomicReference<Future<Integer>>();
            tx.executeWithoutResult(status->{
                assertEquals(session,conversations.lockOwnedSession(tenant,"project","owner",session));
                pending.set(executor.submit(()->{
                    try(var connection=context.getBean(DataSource.class).getConnection();
                        var statement=connection.prepareStatement("UPDATE analysis_session SET deleted_at=CURRENT_TIMESTAMP(6) WHERE tenant_id=? AND session_id=?")) {
                        statement.setString(1,tenant);statement.setString(2,session);started.countDown();return statement.executeUpdate();
                    }
                }));
                try { assertTrue(started.await(3,TimeUnit.SECONDS));assertThrows(TimeoutException.class,()->pending.get().get(200,TimeUnit.MILLISECONDS)); }
                catch(InterruptedException e) { throw new RuntimeException(e); }
                status.setRollbackOnly();
            });
            assertEquals(1,pending.get().get(3,TimeUnit.SECONDS));
        }
    }

    @Test void typedRowsPreserveLegacyJsonScopePaginationTimestampsAndNulls() {
        var jobs=mock(IndexJobService.class);
        var service=new ProductQueryService(jobs,products);
        assertEquals(0,service.tasks(actor,"project",20,0,null,null).get("total"));
        assertTrue(json.valueToTree(service.insights(actor,"project")).path("usage").path("input_tokens").isNull());
        assertTrue(json.valueToTree(service.insights(actor,"project")).path("duration").path("average_task_wall_ms").isNull());
        var command=new SubmitTaskCommand(json.writeValueAsBytes(Map.of("project_id","project","session_id",session,"message","中文😀\r\nanalysis")));
        var receipt=json.readTree(admission.submit(actor,command,"mapping").json());
        String task=receipt.path("task_id").asString(), execution=receipt.path("execution_id").asString();
        db.update("UPDATE analysis_task SET created_at='2026-11-17 01:02:03.123456',updated_at='2026-11-17 01:02:05.654321' WHERE task_id=?",task);
        var legacy=db.queryForList("SELECT task_id,execution_id,session_id,goal,lifecycle,outcome,task_completed,attempt_no,generation,created_at,updated_at FROM analysis_task WHERE task_id=?",task);
        assertEquals(json.valueToTree(legacy),json.valueToTree(service.tasks(actor,"project",20,0,"QUEUED",session).get("items")));
        assertEquals(List.of(),service.tasks(actor,"project",1,1,null,null).get("items"));
        assertEquals(1,service.tasks(actor,"project",1,1,null,null).get("total"));
        var oldSessions=db.queryForList("SELECT s.session_id,s.created_at,COUNT(t.task_id) AS task_count,MAX(t.created_at) AS last_task_at FROM analysis_session s LEFT JOIN analysis_task t ON t.tenant_id=s.tenant_id AND t.session_id=s.session_id AND t.project_id=s.project_id AND t.requester_id=s.user_id WHERE s.tenant_id=? AND s.project_id='project' AND s.user_id='owner' AND s.deleted_at IS NULL GROUP BY s.session_id,s.created_at",tenant);
        assertEquals(json.valueToTree(oldSessions),json.valueToTree(service.conversations(actor,"project",20,0).get("items")));
        assertEquals(List.of(),products.findTasks(new TaskQuery("other-tenant","project","owner",null,null,20,0)));
        assertEquals(List.of(),products.findTasks(new TaskQuery(tenant,"project","other-user",null,null,20,0)));
        assertEquals(List.of(),products.findTasks(new TaskQuery(tenant,"other-project","owner",null,null,20,0)));
        assertEquals(json.valueToTree(db.queryForList("SELECT p.project_id,m.role FROM project p JOIN project_membership m ON p.tenant_id=m.tenant_id AND p.project_id=m.project_id WHERE m.tenant_id=? AND m.user_id='owner' AND m.enabled AND p.enabled ORDER BY p.project_id",tenant)),json.valueToTree(service.me(actor).get("projects")));
        db.update("INSERT INTO knowledge_document VALUES (?,'project','test.md',?,3145728,true)",tenant,"a".repeat(64));
        assertEquals(json.valueToTree(db.queryForList("SELECT filename,content_hash,size_bytes FROM knowledge_document WHERE tenant_id=?",tenant)),json.valueToTree(knowledge.listDocuments(new DocumentQuery(tenant,"project",20,0)).stream().map(DocumentRow::view).toList()));
        assertTrue(knowledge.documentExists(tenant,"project","test.md"));
        assertFalse(knowledge.documentExists(tenant,"other-project","test.md"));
        checks.insertCheck(check("check-"+tenant));
        assertEquals(json.readTree(check("unused").resultJson()),json.readTree(checks.latestCheck(tenant,"project","owner")));
        assertNull(checks.latestCheck(tenant,"project","other-user"));
        db.update("INSERT INTO execution_event(execution_id,sequence,payload) VALUES (?,1,?)",execution,"{\"message_type\":\"execution.usage_reported.v1\",\"payload\":{\"usage_status\":\"reported\",\"input_tokens\":0,\"output_tokens\":0}}");
        var usage=json.valueToTree(service.insights(actor,"project")).path("usage");
        assertEquals(0,usage.path("input_tokens").asInt()); assertEquals("reported",usage.path("status").asString());
        db.update("INSERT INTO execution_event(execution_id,sequence,payload) VALUES (?,2,?)",execution,"{\"message_type\":\"execution.usage_reported.v1\",\"payload\":{\"usage_status\":\"missing\"}}");
        assertEquals("partial",json.valueToTree(service.insights(actor,"project")).path("usage").path("status").asString());
        db.update("UPDATE analysis_task SET lifecycle='FAILED',outcome='execution_error' WHERE task_id=?",task);
        var result=json.valueToTree(service.insights(actor,"project"));
        assertEquals(json.valueToTree(db.queryForMap("SELECT COUNT(*) AS tasks,COALESCE(SUM(task_completed),0) AS completed,COALESCE(SUM(lifecycle='FAILED'),0) AS failed FROM analysis_task WHERE tenant_id=?",tenant)),result.path("totals"));
        assertEquals(json.valueToTree(db.queryForMap("SELECT COUNT(*) AS measured_tasks,AVG(TIMESTAMPDIFF(MICROSECOND,created_at,updated_at)/1000) AS average_task_wall_ms FROM analysis_task WHERE tenant_id=? AND lifecycle IN ('SUCCEEDED','FAILED','CANCELLED')",tenant)),result.path("duration"));
        deletion.delete(actor,session,"project");
        assertEquals(404,assertThrows(ApiException.class,()->service.tasks(actor,"project",20,0,null,session)).status());
    }

    @Test void deletionAndAdmissionShareLockOrderAndDeletedSessionCannotBeContinued() throws Exception {
        var command=new SubmitTaskCommand(json.writeValueAsBytes(Map.of("project_id","project","session_id",session,"message","test")));
        try(var executor=Executors.newVirtualThreadPerTaskExecutor()) {
            var entered=new CountDownLatch(1);
            var held=executor.submit(()->tx.executeWithoutResult(status->{
                deletion.delete(actor,session,"project"); entered.countDown();
                try { Thread.sleep(300); } catch(InterruptedException e) { throw new RuntimeException(e); }
            }));
            assertTrue(entered.await(3,TimeUnit.SECONDS));
            var continuation=executor.submit(()->admission.submit(actor,command,"after-delete"));
            held.get(4,TimeUnit.SECONDS);
            var failure=assertThrows(ExecutionException.class,()->continuation.get(4,TimeUnit.SECONDS));
            assertInstanceOf(ApiException.class,failure.getCause());
            assertEquals(404,((ApiException)failure.getCause()).status());
        }
        assertEquals(0,db.queryForObject("SELECT COUNT(*) FROM analysis_task WHERE tenant_id=?",Integer.class,tenant));
        assertEquals(true,deletion.delete(actor,session,"project").get("deleted"));
    }

    @Test void quotaCompositeLocksUnknownNullZeroAndRedisFailurePreserveDurableState() throws Exception {
        reset(redis,engine);
        when(engine.lease(any())).thenReturn(json.readTree("{\"active\":true,\"lease_epoch\":1,\"worker_id\":\"fixture-worker\"}"));
        when(redis.execute(org.mockito.ArgumentMatchers.<RedisScript<Long>>any(),anyList(),anyString(),anyString(),anyString())).thenReturn(1L);
        var command=new SubmitTaskCommand(json.writeValueAsBytes(Map.of("project_id","project","message","quota fixture")));
        var receipt=json.readTree(admission.submit(actor,command,"quota").json());
        byte[] raw=db.queryForObject("SELECT payload FROM outbox_event WHERE task_id=?",byte[].class,receipt.path("task_id").asString());
        assertArrayEquals(raw,taskMapper.originalCommand(receipt.path("task_id").asString()).payload());
        assertArrayEquals(raw,governanceMapper.originalCommand(receipt.path("task_id").asString()).payload());
        var envelope=json.readValue(raw,Map.class);
        db.update("INSERT INTO quota_policy VALUES (?,'PROJECT','project',14048)",tenant);
        var first=Map.<String,Object>of("schema_version","1.0","call_id","call-"+UUID.randomUUID(),"command",envelope,
            "worker_id","fixture-worker","lease_epoch",1,"role","Planner","provider","fixture");
        var second=new LinkedHashMap<>(first);second.put("call_id","call-"+UUID.randomUUID());
        List<Map<String,Object>> admitted=new ArrayList<>();
        int rejected=0;
        try(var executor=Executors.newVirtualThreadPerTaskExecutor()) {
            var a=executor.submit(()->quota.reserve(first));var b=executor.submit(()->quota.reserve(second));
            for(var future:List.of(a,b)) {
                try { admitted.add(future.get(5,TimeUnit.SECONDS)); }
                catch(ExecutionException e) { assertEquals(429,((ApiException)e.getCause()).status());rejected++; }
            }
        }
        assertEquals(1,admitted.size());assertEquals(1,rejected);
        String call=admitted.getFirst().get("call_id").toString();
        var unknown=new LinkedHashMap<String,Object>(Map.of("schema_version","1.0","call_id",call,
            "execution_id",receipt.path("execution_id").asString(),"generation",1,"lease_epoch",1,
            "worker_id","fixture-worker","usage_status","unavailable"));
        unknown.put("input_tokens",null);unknown.put("output_tokens",null);
        var held=quota.settle(unknown);
        assertEquals("UNKNOWN",held.get("state"));assertNull(held.get("actual_tokens"));
        assertEquals(json.valueToTree(held),json.valueToTree(quota.settle(unknown)));
        assertEquals(14048,db.queryForObject("SELECT used_tokens FROM quota_bucket WHERE tenant_id=? AND scope_type='PROJECT'",Integer.class,tenant));
        var reported=new LinkedHashMap<>(unknown);reported.put("usage_status","reported");reported.put("input_tokens",0);reported.put("output_tokens",0);
        assertEquals(0L,quota.settle(reported).get("actual_tokens"));
        assertEquals(0,db.queryForObject("SELECT used_tokens FROM quota_bucket WHERE tenant_id=? AND scope_type='PROJECT'",Integer.class,tenant));
        assertEquals(2,json.valueToTree(quota.summary(tenant,"project")).path("buckets").size());
        when(redis.execute(org.mockito.ArgumentMatchers.<RedisScript<Long>>any(),anyList(),anyString(),anyString(),anyString()))
            .thenThrow(new org.springframework.dao.DataAccessResourceFailureException("fixture offline"));
        var retry=new LinkedHashMap<>(first);retry.put("call_id","call-"+UUID.randomUUID());
        assertEquals(503,assertThrows(ApiException.class,()->quota.reserve(retry)).status());
        assertEquals(1,db.queryForObject("SELECT COUNT(*) FROM quota_reservation WHERE tenant_id=?",Integer.class,tenant));
    }

    @Test void webhookDeliveryTaskAndOutboxCommitTogetherAndRevocationRollsBack() throws Exception {
        db.update("UPDATE project SET repository_ref='suite/test' WHERE tenant_id=?",tenant);
        db.update("INSERT INTO github_webhook_binding VALUES (1,2,'suite/test',?,'project','owner',?,true)",tenant,credential);
        byte[] raw=json.writeValueAsBytes(Map.of("action","opened","installation",Map.of("id",1),
            "repository",Map.of("id",2,"full_name","suite/test"),"issue",Map.of("number",7),"sender",Map.of("type","User")));
        var mac=javax.crypto.Mac.getInstance("HmacSHA256");
        mac.init(new javax.crypto.spec.SecretKeySpec("phase2-fixture".getBytes(java.nio.charset.StandardCharsets.UTF_8),"HmacSHA256"));
        String signature="sha256="+HexFormat.of().formatHex(mac.doFinal(raw));
        String delivery="delivery-"+UUID.randomUUID();
        var received=webhook.receive(delivery,"issues",signature,raw);
        assertEquals("ACCEPTED",received.get("status"));
        assertEquals(received,webhook.receive(delivery,"issues",signature,raw));
        assertEquals(1,db.queryForObject("SELECT COUNT(*) FROM analysis_task WHERE tenant_id=?",Integer.class,tenant));
        assertEquals(1,db.queryForObject("SELECT COUNT(*) FROM outbox_event WHERE tenant_id=?",Integer.class,tenant));
        assertEquals(409,assertThrows(ApiException.class,()->webhook.receive(delivery,"other_event",signature,raw)).status());
        db.update("UPDATE access_credential SET enabled=false WHERE credential_id=?",credential);
        String revoked="delivery-"+UUID.randomUUID();
        assertEquals(401,assertThrows(ApiException.class,()->webhook.receive(revoked,"issues",signature,raw)).status());
        assertEquals(0,db.queryForObject("SELECT COUNT(*) FROM github_webhook_delivery WHERE delivery_id=?",Integer.class,revoked));
        assertEquals(503,assertThrows(ApiException.class,()->new WebhookService(webhookMapper,admission,new MockEnvironment())
            .receive("disabled","issues",signature,raw)).status());
    }
}
