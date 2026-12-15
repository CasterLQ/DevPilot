package com.devpilot.control.governance;

import java.util.*;
import com.devpilot.control.resource.ResourceInput;
import com.devpilot.control.security.*;

/** The server derives a complete immutable Issue from already validated report evidence. */
public final class ActionSnapshot {
    private ActionSnapshot() {}
    public static boolean expired(Object value) {return Boolean.TRUE.equals(value)||(value instanceof Number n&&n.longValue()!=0);}
    public static String hash(Object value) { return CredentialService.hash(ResourceInput.JSON.writeValueAsString(canonical(value))); }
    private static Object canonical(Object value) {
        if(value instanceof Map<?,?> m) { var result=new TreeMap<String,Object>();m.forEach((k,v)->result.put(k.toString(),canonical(v)));return result; }
        if(value instanceof List<?> list) return list.stream().map(ActionSnapshot::canonical).toList();
        return value;
    }
    public static void repository(String repo) {
        if(repo==null||!repo.matches("[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}")||Set.of(".","..").contains(repo.split("/")[1]))
            throw new ApiException(409,"INVALID_TARGET_REPOSITORY");
    }
    static String text(Object value,int max) {
        if(!(value instanceof String s)) throw new ApiException(409,"INVALID_ACTION_SOURCE");
        String normalized=s.replace("\r\n","\n").replace('\r','\n');
        if(normalized.isBlank()||normalized.length()>max||normalized.indexOf('\0')>=0||normalized.contains("<!-- devpilot-operation:")||
            normalized.matches("(?s).*(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{20,}|(?:AKIA|ASIA)[0-9A-Z]{16}|eyJ[A-Za-z0-9_\\-]{10,}\\.[A-Za-z0-9_\\-]{10,}\\.[A-Za-z0-9_\\-]{10,}|(?:mysql|postgres(?:ql)?|redis|rediss|mongodb(?:\\+srv)?|amqp|amqps)(?:\\+[a-z0-9_]+)?://[^/\\s:@]*:[^@\\s]+@[^\\s\"'<>]+|-----BEGIN .*PRIVATE KEY-----).*")||
            java.util.regex.Pattern.compile("(?i)(password|密码|密钥|token)[\\s\"']*(?:[:=：]|是|为)").matcher(normalized).find()||
            normalized.codePoints().anyMatch(c->c>=0xD800&&c<=0xDFFF)) throw new ApiException(409,"UNSAFE_ACTION_CONTENT");
        return normalized;
    }
    @SuppressWarnings("unchecked")
    public static Map<String,Object> from(Map<String,Object> report,String repo,String operation) {
        return from(report,repo,operation,List.of());
    }
    public static Map<String,Object> from(Map<String,Object> report,String repo,String operation,Collection<String> toolSources) {
        repository(repo);
        if(!repo.equals(report.get("repository"))||!"github".equals(report.get("repository_mode"))||!"completed".equals(report.get("outcome")))
            throw new ApiException(409,"SOURCE_REPOSITORY_MISMATCH");
        if(!(report.get("issues") instanceof List<?> issues)||issues.isEmpty()||!(issues.getFirst() instanceof Map<?,?> issue))
            throw new ApiException(409,"SOURCE_ISSUE_REQUIRED");
        Set<String> allowed=new HashSet<>(toolSources);
        if(report.get("evidence_catalog") instanceof Map<?,?> catalog) catalog.keySet().forEach(k->allowed.add(k.toString()));
        for(String group:List.of("documents","commits","repository_issues","pull_requests","pr_files","code_evidence"))
            if(report.get(group) instanceof List<?> items)
                for(Object item:items) if(item instanceof Map<?,?> m)
                    for(String k:List.of("source","evidence_id","url"))
                        if(m.get(k) instanceof String s && !s.isBlank()) allowed.add(s);
        if(report.get("file_evidence") instanceof Map<?,?> fileEvidence && fileEvidence.get("code_evidence") instanceof List<?> nestedCode)
            for(Object item:nestedCode) if(item instanceof Map<?,?> m)
                for(String k:List.of("evidence_id","source"))
                    if(m.get(k) instanceof String s && !s.isBlank()) allowed.add(s);
        if(report.get("memory_refs") instanceof List<?> memoryRefs)
            for(Object item:memoryRefs) if(item instanceof String s && !s.isBlank()) allowed.add(s);
        if(!(issue.get("evidence") instanceof List<?> evidence)||evidence.isEmpty()||evidence.size()>25) throw new ApiException(409,"SOURCE_EVIDENCE_REQUIRED");
        List<String> refs=new ArrayList<>();
        for(Object value:evidence) {String ref=text(value,2000);if(!allowed.contains(ref))throw new ApiException(409,"UNSUPPORTED_EVIDENCE");refs.add(ref);}
        String body=text(issue.get("recommendation"),16000)+"\n\nEvidence:\n"+String.join("\n",refs.stream().map(r->"- "+r).toList());
        if(body.length()>20000) throw new ApiException(409,"ACTION_TOO_LARGE");
        return new TreeMap<>(Map.of("repository",repo,"title",text(issue.get("title"),250),"body",body+"\n\n<!-- devpilot-operation:"+operation+" -->",
            "evidence",refs,"risk","Creates one GitHub Issue and may notify repository subscribers; no code changes."));
    }
}
