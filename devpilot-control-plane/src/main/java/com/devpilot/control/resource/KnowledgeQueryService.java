package com.devpilot.control.resource;

import com.devpilot.control.persistence.mapper.KnowledgeQueryMapper;
import com.devpilot.control.persistence.row.ResourceRows.*;
import com.devpilot.control.security.*;
import java.util.*;
import org.springframework.stereotype.Service;

@Service
public class KnowledgeQueryService {
    private final IndexJobService jobs;
    private final KnowledgeQueryMapper mapper;
    public KnowledgeQueryService(IndexJobService jobs, KnowledgeQueryMapper mapper) { this.jobs = jobs; this.mapper = mapper; }
    public Map<String, Object> documents(Actor actor, String project, int limit, int offset) {
        ResourceInput.page(limit, offset); jobs.scope(actor, project, "resource:read"); jobs.initialize(actor, project);
        var query = new DocumentQuery(actor.tenantId(), project, limit, offset);
        var documents = mapper.listDocuments(query).stream().map(DocumentRow::view).toList();
        return Map.of("documents", documents, "total", mapper.countDocuments(query), "limit", limit, "offset", offset);
    }
    public Map<String, Object> document(Actor actor, String project, String filename) {
        ResourceInput.filename(filename); jobs.scope(actor, project, "resource:read"); jobs.initialize(actor, project);
        if (!mapper.documentExists(actor.tenantId(), project, filename)) throw new ApiException(404, "NOT_FOUND");
        return jobs.call(actor, project, "resource:read", "document", Map.of("filename", filename));
    }
    public Map<String, Object> index(Actor actor, String project) {
        var p = jobs.auth.project(actor, actor.tenantId(), project, "resource:read", false);
        return Map.of("config_version", p.configVersion(), "knowledge_version", Objects.toString(p.knowledgeVersion(), ""),
            "blocked", p.knowledgeBlocked(), "jobs", mapper.recentJobs(actor.tenantId(), project).stream().map(JobRow::view).toList());
    }
}
