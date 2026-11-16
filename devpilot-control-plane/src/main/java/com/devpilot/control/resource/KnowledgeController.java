package com.devpilot.control.resource;

import java.util.*;
import jakarta.servlet.http.HttpServletRequest;
import com.devpilot.control.security.*;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/knowledge")
public class KnowledgeController {
    private final IndexJobService jobs;
    public KnowledgeController(IndexJobService jobs) { this.jobs=jobs; }
    @GetMapping("/documents") Map<String,Object> documents(@AuthenticationPrincipal Actor actor,@RequestParam("project_id") String project,
            @RequestParam(defaultValue="20") int limit,@RequestParam(defaultValue="0") int offset) {
        ResourceInput.page(limit,offset);jobs.scope(actor,project,"resource:read");jobs.initialize(actor,project);
        var items=jobs.db.queryForList("SELECT filename,content_hash,size_bytes FROM knowledge_document WHERE tenant_id=? AND project_id=? AND enabled ORDER BY filename LIMIT ? OFFSET ?",actor.tenantId(),project,limit,offset);
        int total=jobs.db.queryForObject("SELECT COUNT(*) FROM knowledge_document WHERE tenant_id=? AND project_id=? AND enabled",Integer.class,actor.tenantId(),project);
        return Map.of("documents",items,"total",total,"limit",limit,"offset",offset);
    }
    @GetMapping("/documents/{filename}") Map<String,Object> document(@AuthenticationPrincipal Actor actor,@RequestParam("project_id") String project,@PathVariable String filename) {
        ResourceInput.filename(filename);jobs.scope(actor,project,"resource:read");jobs.initialize(actor,project);
        if(jobs.db.queryForObject("SELECT COUNT(*) FROM knowledge_document WHERE tenant_id=? AND project_id=? AND filename=? AND enabled",Integer.class,actor.tenantId(),project,filename)!=1) throw new ApiException(404,"NOT_FOUND");
        return jobs.call(actor,project,"resource:read","document",Map.of("filename",filename));
    }
    @PostMapping("/documents") ResponseEntity<?> upload(@AuthenticationPrincipal Actor actor,@RequestHeader(value="Idempotency-Key",required=false) String key,HttpServletRequest request) throws java.io.IOException {
        var body=ResourceInput.read(request,"project_id","filename","content");String project=ResourceInput.text(body,"project_id",128);body.remove("project_id");
        return ResponseEntity.accepted().body(jobs.submit(actor,project,"UPLOAD",body,key));
    }
    @DeleteMapping("/documents/{filename}") ResponseEntity<?> delete(@AuthenticationPrincipal Actor actor,@RequestParam("project_id") String project,
            @PathVariable String filename,@RequestHeader(value="Idempotency-Key",required=false) String key) {
        return ResponseEntity.accepted().body(jobs.submit(actor,project,"DELETE",Map.of("filename",filename),key));
    }
    @PostMapping("/reindex") ResponseEntity<?> reindex(@AuthenticationPrincipal Actor actor,@RequestHeader(value="Idempotency-Key",required=false) String key,HttpServletRequest request) throws java.io.IOException {
        var body=ResourceInput.read(request,"project_id");String project=ResourceInput.text(body,"project_id",128);
        return ResponseEntity.accepted().body(jobs.submit(actor,project,"REINDEX",Map.of(),key));
    }
    @GetMapping("/jobs/{job}") Map<String,Object> job(@AuthenticationPrincipal Actor actor,@PathVariable String job) { return jobs.job(actor,job); }
    @GetMapping("/index") Map<String,Object> index(@AuthenticationPrincipal Actor actor,@RequestParam("project_id") String project) {
        var p=jobs.auth.project(actor,actor.tenantId(),project,"resource:read",false);
        return Map.of("config_version",p.get("config_version"),"knowledge_version",Objects.toString(p.get("knowledge_version"),""),"blocked",p.get("knowledge_blocked"),
            "jobs",jobs.db.queryForList("SELECT job_id,status,action,error_code FROM resource_job WHERE tenant_id=? AND project_id=? ORDER BY created_at DESC LIMIT 10",actor.tenantId(),project));
    }
    @PostMapping("/search") Map<String,Object> search(@AuthenticationPrincipal Actor actor,HttpServletRequest request) throws java.io.IOException {
        var body=ResourceInput.read(request,"project_id","query","limit");String project=ResourceInput.text(body,"project_id",128);
        var p=jobs.auth.project(actor,actor.tenantId(),project,"resource:read",false);
        if(Boolean.TRUE.equals(p.get("knowledge_blocked"))) throw new ApiException(409,"RESOURCE_CHANGE_PENDING");
        ResourceInput.text(body,"query",500);if(body.containsKey("limit")) ResourceInput.number(body,"limit",1,5);body.remove("project_id");
        return jobs.call(actor,project,"resource:read","search",body);
    }
}
