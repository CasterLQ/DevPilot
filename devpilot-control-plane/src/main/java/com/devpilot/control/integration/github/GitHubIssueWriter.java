package com.devpilot.control.integration.github;

import java.net.*;
import java.nio.charset.StandardCharsets;
import java.io.*;
import java.util.*;
import com.devpilot.control.resource.ResourceInput;
import com.devpilot.control.security.ApiException;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;

/** Fixed-length streaming prevents HttpURLConnection from replaying a failed POST. */
@Component
public class GitHubIssueWriter {
    private final String base,token; private final Set<String> repositories; private final boolean enabled,unlocked;
    public record Result(String state,Long number,String url,String error) {
        public static Result unknown(){return new Result("UNKNOWN",null,null,"remote_result_unknown");}
    }
    public GitHubIssueWriter(Environment env) {
        enabled=env.getProperty("DEVPILOT_GITHUB_WRITER_ENABLED",Boolean.class,false);
        unlocked=env.getProperty("DEVPILOT_GITHUB_WRITER_UNLOCKED",Boolean.class,false);
        base=env.getProperty("DEVPILOT_GITHUB_API_BASE","https://api.github.com");token=env.getProperty("DEVPILOT_GITHUB_WRITE_TOKEN","");
        repositories=new HashSet<>(Arrays.stream(env.getProperty("DEVPILOT_GITHUB_WRITE_REPOSITORIES","").split(",")).map(String::trim).filter(s->!s.isEmpty()).toList());
        boolean fixture=env.getProperty("DEVPILOT_GITHUB_FIXTURE",Boolean.class,false);
        URI uri=URI.create(base);
        if(!base.equals("https://api.github.com")&&!(fixture&&"http".equals(uri.getScheme())&&"127.0.0.1".equals(uri.getHost())&&uri.getRawPath().isEmpty()&&uri.getUserInfo()==null&&uri.getQuery()==null&&uri.getFragment()==null))throw new IllegalArgumentException("Writer requires official GitHub endpoint or explicit loopback fixture");
    }
    public boolean enabled(){return enabled&&unlocked&&!token.isBlank();}
    public Set<String> repositories(){return Set.copyOf(repositories);}
    public void require(String repository){if(!enabled()||!repositories.contains(repository))throw new ApiException(503,"WRITER_DISABLED_OR_REPOSITORY_NOT_ALLOWED");}
    private Object request(String method,String repo,String suffix,Map<String,Object> body) throws IOException {
        var c=(HttpURLConnection)URI.create(base+"/repos/"+repo+"/issues"+suffix).toURL().openConnection();
        c.setConnectTimeout(3000);c.setReadTimeout(5000);c.setInstanceFollowRedirects(false);c.setRequestMethod(method);
        c.setRequestProperty("Authorization","Bearer "+token);c.setRequestProperty("Accept","application/vnd.github+json");
        c.setRequestProperty("X-GitHub-Api-Version","2022-11-28");c.setRequestProperty("User-Agent","DevPilot-Java-governed-writer");
        try {
            if(body!=null){byte[] wire=ResourceInput.JSON.writeValueAsBytes(body);c.setDoOutput(true);c.setFixedLengthStreamingMode(wire.length);c.setRequestProperty("Content-Type","application/json");try(var out=c.getOutputStream()){out.write(wire);}}
            int status=c.getResponseCode();
            if(method.equals("POST")&&Set.of(400,401,403,404,422).contains(status))return new Result("FAILED",null,null,"github_rejected");
            if(status!=(method.equals("POST")?201:200))return null;
            byte[] bytes=c.getInputStream().readNBytes(2097153);if(bytes.length>2097152)return null;
            return ResourceInput.JSON.readValue(bytes,Object.class);
        } finally{c.disconnect();}
    }
    public static boolean match(Map<String,Object> payload,Object candidate) {
        if(!(candidate instanceof Map<?,?> issue)||issue.containsKey("pull_request")||!(issue.get("number") instanceof Number number)||number.longValue()<=0||!number.toString().matches("[1-9][0-9]*"))return false;
        return payload.get("title").equals(issue.get("title"))&&payload.get("body").equals(issue.get("body"))&&("https://github.com/"+payload.get("repository")+"/issues/"+number.longValue()).equals(issue.get("html_url"));
    }
    static Result success(Map<?,?> issue){return new Result("SUCCEEDED",((Number)issue.get("number")).longValue(),issue.get("html_url").toString(),null);}
    public Result post(Map<String,Object> payload) {
        try {
            String repo=payload.get("repository").toString();require(repo);
            Object result=request("POST",repo,"",Map.of("title",payload.get("title"),"body",payload.get("body")));
            if(result instanceof Result r)return r;
            if(result instanceof Map<?,?> candidate&&match(payload,candidate)){
                Object verified=request("GET",repo,"/"+candidate.get("number"),null);
                if(match(payload,verified))return success((Map<?,?>)verified);
            }
        } catch(IOException|IllegalArgumentException e){return Result.unknown();}
        return Result.unknown();
    }
    public Result reconcile(Map<String,Object> payload,Long number) {
        require(payload.get("repository").toString());
        try {
            Object found=request("GET",payload.get("repository").toString(),number==null?"?state=all&per_page=100":"/"+number,null);
            var candidates=number==null?(found instanceof List<?> list?list:List.of()):(found==null?List.of():List.of(found));
            var matches=candidates.stream().filter(i->match(payload,i)).toList();
            if(matches.size()==1)return success((Map<?,?>)matches.getFirst());
        } catch(IOException|IllegalArgumentException e){return Result.unknown();}
        return Result.unknown();
    }
}
