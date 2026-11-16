package com.devpilot.control.governance;

import java.util.*;
import jakarta.servlet.http.HttpServletRequest;
import com.devpilot.control.resource.ResourceInput;
import com.devpilot.control.security.*;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/governance")
public class GovernanceController {
    private final ProposalService proposals;private final ApprovalService approvals;private final OperationService operations;
    public GovernanceController(ProposalService proposals,ApprovalService approvals,OperationService operations){this.proposals=proposals;this.approvals=approvals;this.operations=operations;}
    @PostMapping("/actions") ResponseEntity<?> propose(@AuthenticationPrincipal Actor actor,@RequestHeader(value="Idempotency-Key",required=false) String key,HttpServletRequest request)throws java.io.IOException{
        var b=ResourceInput.read(request,"source_task_id");return ResponseEntity.accepted().body(proposals.propose(actor,ResourceInput.text(b,"source_task_id",128),key));
    }
    @GetMapping({"/actions","/approvals"}) Map<String,Object> list(@AuthenticationPrincipal Actor actor,@RequestParam("project_id") String project,@RequestParam(defaultValue="20")int limit,@RequestParam(defaultValue="0")int offset,@RequestParam(value="source_task_id",required=false)String source,@RequestParam(required=false)String state,HttpServletRequest request){return proposals.page(actor,project,limit,offset,source,state,request.getRequestURI().endsWith("/approvals"));}
    @GetMapping("/actions/{id}") Map<String,Object> get(@AuthenticationPrincipal Actor actor,@PathVariable String id){return proposals.get(actor,id);}
    @GetMapping("/actions/{id}/audit") Map<String,Object> audit(@AuthenticationPrincipal Actor actor,@PathVariable String id,@RequestParam(defaultValue="20")int limit,@RequestParam(defaultValue="0")int offset){return proposals.audit(actor,id,limit,offset);}
    @PostMapping("/approvals/{id}/decision") Map<String,Object> decide(@AuthenticationPrincipal Actor actor,@PathVariable String id,HttpServletRequest request)throws java.io.IOException{
        var b=ResourceInput.read(request,"expected_version","expected_hash","decision");return approvals.decide(actor,id,ResourceInput.number(b,"expected_version",1,Long.MAX_VALUE),ResourceInput.text(b,"expected_hash",64),ResourceInput.text(b,"decision",16));
    }
    @PostMapping("/approvals/{id}/revoke") Map<String,Object> revoke(@AuthenticationPrincipal Actor actor,@PathVariable String id,HttpServletRequest request)throws java.io.IOException{
        var b=ResourceInput.read(request,"expected_version","expected_hash");return approvals.revoke(actor,id,ResourceInput.number(b,"expected_version",1,Long.MAX_VALUE),ResourceInput.text(b,"expected_hash",64));
    }
    @PostMapping("/actions/{id}/resume") Map<String,Object> resume(@AuthenticationPrincipal Actor actor,@PathVariable String id){return operations.advance(actor,id,false,null);}
    @PostMapping("/actions/{id}/cancel") Map<String,Object> cancel(@AuthenticationPrincipal Actor actor,@PathVariable String id){return operations.cancel(actor,id);}
    @PostMapping("/actions/{id}/reconcile") Map<String,Object> reconcile(@AuthenticationPrincipal Actor actor,@PathVariable String id,HttpServletRequest request)throws java.io.IOException{
        var b=ResourceInput.read(request,"issue_number");Long number=b.containsKey("issue_number")?ResourceInput.number(b,"issue_number",1,Long.MAX_VALUE):null;return operations.advance(actor,id,true,number);
    }
}
