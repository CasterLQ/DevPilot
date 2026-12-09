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
    private final KnowledgeQueryService queries;
    public KnowledgeController(IndexJobService jobs, KnowledgeQueryService queries) { this.jobs=jobs;this.queries=queries; }
    @GetMapping("/documents") Map<String,Object> documents(@AuthenticationPrincipal Actor actor,@RequestParam("project_id") String project,
            @RequestParam(defaultValue="20") int limit,@RequestParam(defaultValue="0") int offset) {
        return queries.documents(actor,project,limit,offset);
    }
    @GetMapping("/documents/{filename}") Map<String,Object> document(@AuthenticationPrincipal Actor actor,@RequestParam("project_id") String project,@PathVariable String filename) {
        return queries.document(actor,project,filename);
    }
    @PostMapping("/documents") ResponseEntity<?> upload(@AuthenticationPrincipal Actor actor,@RequestHeader(value="Idempotency-Key",required=false) String key,HttpServletRequest request) throws java.io.IOException {
        var body=ResourceInput.read(request,KnowledgeLimits.MAX_REQUEST_BYTES,"project_id","filename","content");String project=ResourceInput.text(body,"project_id",128);body.remove("project_id");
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
        return queries.index(actor,project);
    }
    @PostMapping("/search") Map<String,Object> search(@AuthenticationPrincipal Actor actor,HttpServletRequest request) throws java.io.IOException {
        var body=ResourceInput.read(request,"project_id","query","limit");String project=ResourceInput.text(body,"project_id",128);
        var p=jobs.auth.project(actor,actor.tenantId(),project,"resource:read",false);
        if(Boolean.TRUE.equals(p.knowledgeBlocked())) throw new ApiException(409,"RESOURCE_CHANGE_PENDING");
        ResourceInput.text(body,"query",500);if(body.containsKey("limit")) ResourceInput.number(body,"limit",1,5);body.remove("project_id");
        return jobs.call(actor,project,"resource:read","search",body);
    }
}
