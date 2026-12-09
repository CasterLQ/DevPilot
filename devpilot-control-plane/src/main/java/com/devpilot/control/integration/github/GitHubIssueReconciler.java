package com.devpilot.control.integration.github;

import java.util.Map;
import org.springframework.stereotype.Component;

@Component
public class GitHubIssueReconciler {
    private final GitHubIssueWriter writer;
    public GitHubIssueReconciler(GitHubIssueWriter writer){this.writer=writer;}
    public GitHubIssueWriter.Result reconcile(Map<String,Object> payload,Long number){return writer.reconcile(payload,number);}
}
