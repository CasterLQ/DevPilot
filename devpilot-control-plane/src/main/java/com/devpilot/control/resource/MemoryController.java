package com.devpilot.control.resource;

import java.util.*;
import jakarta.servlet.http.HttpServletRequest;
import com.devpilot.control.security.*;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/memory")
public class MemoryController {
    private final IndexJobService jobs;
    public MemoryController(IndexJobService jobs) { this.jobs=jobs; }
    @GetMapping Map<String,Object> list(@AuthenticationPrincipal Actor actor,@RequestParam("project_id") String project,
        @RequestParam(defaultValue="20") int limit,@RequestParam(defaultValue="0") int offset) {
        ResourceInput.page(limit,offset);return jobs.call(actor,project,"resource:read","memory_list",Map.of("limit",limit,"offset",offset));
    }
    @PostMapping Map<String,Object> create(@AuthenticationPrincipal Actor actor,HttpServletRequest request) throws java.io.IOException {
        return mutate(actor,request,"memory_upsert",null);
    }
    @PutMapping("/{memoryId}") Map<String,Object> update(@AuthenticationPrincipal Actor actor,@PathVariable String memoryId,HttpServletRequest request) throws java.io.IOException {
        return mutate(actor,request,"memory_upsert",memoryId);
    }
    @DeleteMapping("/{memoryId}") Map<String,Object> delete(@AuthenticationPrincipal Actor actor,@PathVariable String memoryId,HttpServletRequest request) throws java.io.IOException {
        return mutate(actor,request,"memory_delete",memoryId);
    }
    Map<String,Object> mutate(Actor actor,HttpServletRequest request,String operation,String memoryId) throws java.io.IOException {
        var body=ResourceInput.read(request,"project_id","request_id","kind","key","value","scope","source_quote","expected_version");
        String project=ResourceInput.text(body,"project_id",128);String id=ResourceInput.text(body,"request_id",128);
        if(!id.matches("[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")) throw new ApiException(422,"INVALID_REQUEST_ID");
        if(memoryId!=null) { body.put("memory_id",memoryId);ResourceInput.number(body,"expected_version",1,Long.MAX_VALUE); }
        body.remove("project_id");return jobs.call(actor,project,"resource:write",operation,body);
    }
}
