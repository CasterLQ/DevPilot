package com.devpilot.control.quota;

import java.util.*;
import java.sql.Date;
import com.devpilot.control.execution.*;
import com.devpilot.control.governance.ActionSnapshot;
import com.devpilot.control.resource.ResourceInput;
import com.devpilot.control.security.*;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

@Service
public class QuotaService {
    private final JdbcTemplate db;private final TransactionTemplate tx;private final StringRedisTemplate redis;
    private final ExecutionAuthorizationController authority;private final EngineClient engine;
    public QuotaService(JdbcTemplate db,TransactionTemplate tx,StringRedisTemplate redis,ExecutionAuthorizationController authority,EngineClient engine){this.db=db;this.tx=tx;this.redis=redis;this.authority=authority;this.engine=engine;}
    static final DefaultRedisScript<Long> MIRROR=new DefaultRedisScript<>("if tonumber(ARGV[1])+tonumber(ARGV[2])>tonumber(ARGV[3]) then return 0 end redis.call('SET',KEYS[1],ARGV[1]+ARGV[2],'EX',172800) return 1",Long.class);
    record Bucket(String type,String project,long used,long limit){}
    private List<Bucket> buckets(String tenant,String project,Date day,boolean lock){
        List<Bucket> result=new ArrayList<>();
        for(String kind:List.of("TENANT","PROJECT")){
            String id=kind.equals("TENANT")?"":project;
            if(lock)db.update("INSERT IGNORE INTO quota_bucket(tenant_id,scope_type,project_id,quota_day) VALUES (?,?,?,?)",tenant,kind,id,day);
            var policies=db.queryForList("SELECT token_limit FROM quota_policy WHERE tenant_id=? AND scope_type=? AND project_id=?",tenant,kind,id);
            long limit=policies.isEmpty()?(kind.equals("TENANT")?10000000L:1000000L):((Number)policies.getFirst().get("token_limit")).longValue();
            var rows=db.queryForList("SELECT used_tokens FROM quota_bucket WHERE tenant_id=? AND scope_type=? AND project_id=? AND quota_day=?"+(lock?" FOR UPDATE":""),tenant,kind,id,day);
            result.add(new Bucket(kind,id,rows.isEmpty()?0:((Number)rows.getFirst().get("used_tokens")).longValue(),limit));
        }return result;
    }
    private String key(String tenant,Bucket b,Date day){return "devpilot:m6:quota:"+CredentialService.hash(tenant+"\n"+b.type()+"\n"+b.project())+":"+day;}
    @SuppressWarnings("unchecked") public Map<String,Object> reserve(Map<String,Object> body){
        if(!body.keySet().equals(Set.of("schema_version","call_id","command","worker_id","lease_epoch","role","provider"))||!"1.0".equals(body.get("schema_version")))throw new ApiException(422,"INVALID_QUOTA_REQUEST");
        String call=ResourceInput.text(body,"call_id",128),worker=ResourceInput.text(body,"worker_id",128);long epoch=ResourceInput.number(body,"lease_epoch",1,Long.MAX_VALUE);
        ResourceInput.text(body,"role",64);ResourceInput.text(body,"provider",32);
        if(!call.matches("call-[a-f0-9-]{36}")||!(body.get("command") instanceof Map<?,?>))throw new ApiException(422,"INVALID_QUOTA_REQUEST");
        var command=(Map<String,Object>)body.get("command");byte[] wire=ResourceInput.JSON.writeValueAsBytes(command);authority.authorizeCommand(wire);
        var node=ResourceInput.JSON.readTree(wire);var lease=engine.lease(node);
        if(!lease.path("active").asBoolean()||lease.path("lease_epoch").asLong()!=epoch||!worker.equals(lease.path("worker_id").asString()))throw new ApiException(403,"STALE_EXECUTION_LEASE");
        String tenant=node.path("tenant_id").asString(),project=node.path("project_id").asString();
        long amount=node.path("payload").path("context_budget").asLong()+node.path("payload").path("output_budget").asLong();
        String fingerprint=ActionSnapshot.hash(body);
        return tx.execute(s->{
            Date day=db.queryForObject("SELECT UTC_DATE()",Date.class);var buckets=buckets(tenant,project,day,true);
            var existing=db.queryForList("SELECT * FROM quota_reservation WHERE call_id=? FOR UPDATE",call);
            if(!existing.isEmpty()){
                if(!fingerprint.equals(existing.getFirst().get("request_hash")))throw new ApiException(409,"QUOTA_CALL_CONFLICT");return view(existing.getFirst());
            }
            // Recheck control authority after acquiring quota locks; the engine also rechecks its lease before invoking.
            authority.authorizeCommand(wire);
            for(var b:buckets){
                if(amount<=0||amount>b.limit()-b.used())throw new ApiException(429,"TOKEN_QUOTA_EXCEEDED");
                try{if(!Long.valueOf(1).equals(redis.execute(MIRROR,List.of(key(tenant,b,day)),Long.toString(b.used()),Long.toString(amount),Long.toString(b.limit()))))throw new ApiException(429,"TOKEN_QUOTA_EXCEEDED");}
                catch(org.springframework.dao.DataAccessException error){throw new ApiException(503,"QUOTA_REDIS_UNAVAILABLE");}
                db.update("UPDATE quota_bucket SET used_tokens=used_tokens+? WHERE tenant_id=? AND scope_type=? AND project_id=? AND quota_day=?",amount,tenant,b.type(),b.project(),day);
            }
            db.update("INSERT INTO quota_reservation(call_id,tenant_id,project_id,execution_id,generation,lease_epoch,worker_id,request_hash,quota_day,reserved_tokens) VALUES (?,?,?,?,?,?,?,?,?,?)",call,tenant,project,node.path("execution_id").asString(),node.path("generation").asLong(),epoch,worker,fingerprint,day,amount);
            return view(db.queryForMap("SELECT * FROM quota_reservation WHERE call_id=?",call));
        });
    }
    public Map<String,Object> settle(Map<String,Object> body){
        if(!body.keySet().equals(Set.of("schema_version","call_id","execution_id","generation","lease_epoch","worker_id","usage_status","input_tokens","output_tokens"))||!"1.0".equals(body.get("schema_version")))throw new ApiException(422,"INVALID_SETTLEMENT");
        String call=ResourceInput.text(body,"call_id",128),execution=ResourceInput.text(body,"execution_id",128),worker=ResourceInput.text(body,"worker_id",128),status=ResourceInput.text(body,"usage_status",16);
        long generation=ResourceInput.number(body,"generation",1,Long.MAX_VALUE),epoch=ResourceInput.number(body,"lease_epoch",1,Long.MAX_VALUE);
        boolean reported=status.equals("reported");if(!reported&&!status.equals("unavailable"))throw new ApiException(422,"INVALID_USAGE_STATUS");
        long actual=reported?ResourceInput.number(body,"input_tokens",0,1000000000000L)+ResourceInput.number(body,"output_tokens",0,1000000000000L):0;
        if(!reported&&(body.get("input_tokens")!=null||body.get("output_tokens")!=null))throw new ApiException(422,"INVALID_USAGE_STATUS");
        String hash=ActionSnapshot.hash(body);
        return tx.execute(s->{
            var rows=db.queryForList("SELECT * FROM quota_reservation WHERE call_id=?",call);if(rows.isEmpty())throw new ApiException(404,"RESERVATION_NOT_FOUND");var first=rows.getFirst();
            String tenant=first.get("tenant_id").toString(),project=first.get("project_id").toString();Date day=(Date)first.get("quota_day");var buckets=buckets(tenant,project,day,true);
            var row=db.queryForMap("SELECT * FROM quota_reservation WHERE call_id=? FOR UPDATE",call);
            if(!execution.equals(row.get("execution_id"))||!worker.equals(row.get("worker_id"))||generation!=((Number)row.get("generation")).longValue()||epoch!=((Number)row.get("lease_epoch")).longValue())throw new ApiException(409,"QUOTA_CALL_SCOPE_CONFLICT");
            if(hash.equals(row.get("settlement_hash")))return view(row);
            if("SETTLED".equals(row.get("state")))throw new ApiException(409,"QUOTA_SETTLEMENT_CONFLICT");
            if(reported){
                long delta=actual-((Number)row.get("reserved_tokens")).longValue();
                for(var b:buckets)db.update("UPDATE quota_bucket SET used_tokens=used_tokens+? WHERE tenant_id=? AND scope_type=? AND project_id=? AND quota_day=?",delta,tenant,b.type(),b.project(),day);
            }
            db.update("UPDATE quota_reservation SET state=?,actual_tokens=?,settlement_hash=? WHERE call_id=?",reported?"SETTLED":"UNKNOWN",reported?actual:null,hash,call);
            // The durable settlement commits even when Redis is offline; the next admission rebuilds its mirror.
            return view(db.queryForMap("SELECT * FROM quota_reservation WHERE call_id=?",call));
        });
    }
    Map<String,Object> view(Map<String,Object> row){Map<String,Object> v=new LinkedHashMap<>();for(String k:List.of("call_id","state","reserved_tokens","actual_tokens","quota_day"))v.put(k,row.get(k));return v;}
    public Map<String,Object> summary(String tenant,String project){
        return tx.execute(s->{Date day=db.queryForObject("SELECT UTC_DATE()",Date.class);return Map.of("window","UTC_calendar_day","quota_day",day.toString(),"buckets",buckets(tenant,project,day,false).stream().map(b->Map.of("scope",b.type(),"token_limit",b.limit(),"charged_or_held_tokens",b.used(),"remaining_tokens",Math.max(0,b.limit()-b.used()))).toList(),"reservations",db.queryForList("SELECT state,COUNT(*) AS count FROM quota_reservation WHERE tenant_id=? AND project_id=? AND quota_day=? GROUP BY state",tenant,project,day),"unknown_policy","retain_reservation_no_automatic_refund");});
    }
}
