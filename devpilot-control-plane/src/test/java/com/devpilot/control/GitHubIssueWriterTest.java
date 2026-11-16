package com.devpilot.control;

import com.devpilot.control.integration.github.GitHubIssueWriter;
import com.devpilot.control.resource.ResourceInput;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.util.*;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;
import org.springframework.mock.env.MockEnvironment;
import static org.junit.jupiter.api.Assertions.*;

class GitHubIssueWriterTest {
    MockEnvironment env(int port){return new MockEnvironment().withProperty("DEVPILOT_GITHUB_FIXTURE","true").withProperty("DEVPILOT_GITHUB_API_BASE","http://127.0.0.1:"+port).withProperty("DEVPILOT_GITHUB_WRITER_ENABLED","true").withProperty("DEVPILOT_GITHUB_WRITER_UNLOCKED","true").withProperty("DEVPILOT_GITHUB_WRITE_TOKEN","fixture-token").withProperty("DEVPILOT_GITHUB_WRITE_REPOSITORIES","suite/test");}
    final Map<String,Object> payload=Map.of("repository","suite/test","title","标题","body","证据\n\n<!-- devpilot-operation:one -->");
    Map<String,Object> issue(){return new HashMap<>(Map.of("title",payload.get("title"),"body",payload.get("body"),"number",1,"html_url","https://github.com/suite/test/issues/1"));}
    @Test void exactWholeBodyRepositoryUrlAndIssueTypeRequired(){
        assertTrue(GitHubIssueWriter.match(payload,issue()));
        for(String key:List.of("body","title","html_url")){var wrong=issue();wrong.put(key,"changed");assertFalse(GitHubIssueWriter.match(payload,wrong));}
        var pr=issue();pr.put("pull_request",Map.of());assertFalse(GitHubIssueWriter.match(payload,pr));
        var number=issue();number.put("number",1.5);assertFalse(GitHubIssueWriter.match(payload,number));
    }
    @Test void droppedPostResponseIsUnknownAndIsNeverAutomaticallyReplayed()throws Exception{
        var calls=new AtomicInteger();var server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        server.createContext("/repos/suite/test/issues",exchange->{exchange.getRequestBody().readAllBytes();calls.incrementAndGet();exchange.close();});server.start();
        try{var writer=new GitHubIssueWriter(env(server.getAddress().getPort()));assertEquals("UNKNOWN",writer.post(payload).state());assertEquals(1,calls.get());}
        finally{server.stop(0);}
    }
    @Test void successRequiresGetReadbackAndDisabledWriterFailsClosed()throws Exception{
        var posts=new AtomicInteger();var gets=new AtomicInteger();var server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        server.createContext("/repos/suite/test/issues",exchange->{exchange.getRequestBody().readAllBytes();boolean post=exchange.getRequestMethod().equals("POST");if(post)posts.incrementAndGet();else gets.incrementAndGet();byte[] response=ResourceInput.JSON.writeValueAsBytes(issue());exchange.sendResponseHeaders(post?201:200,response.length);exchange.getResponseBody().write(response);exchange.close();});server.start();
        try{var writer=new GitHubIssueWriter(env(server.getAddress().getPort()));assertEquals("SUCCEEDED",writer.post(payload).state());assertEquals(1,posts.get());assertEquals(1,gets.get());
            var disabled=new GitHubIssueWriter(new MockEnvironment());assertFalse(disabled.enabled());assertThrows(com.devpilot.control.security.ApiException.class,()->disabled.require("suite/test"));}
        finally{server.stop(0);}
    }
}
