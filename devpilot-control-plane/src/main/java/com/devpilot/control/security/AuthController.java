package com.devpilot.control.security;

import java.util.Map;
import jakarta.servlet.http.*;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.web.context.HttpSessionSecurityContextRepository;
import org.springframework.security.web.csrf.CsrfToken;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/auth")
public class AuthController {
    private final HttpSessionSecurityContextRepository contexts;
    private final StringRedisTemplate redis;
    public AuthController(HttpSessionSecurityContextRepository contexts,StringRedisTemplate redis) {
        this.contexts=contexts; this.redis=redis;
    }
    @GetMapping("/csrf") Map<String,String> csrf(CsrfToken token) { return Map.of("token",token.getToken(),"header_name",token.getHeaderName()); }
    @PostMapping("/session") Map<String,String> login(Authentication authentication,HttpServletRequest request,HttpServletResponse response) {
        try (var connection=redis.getConnectionFactory().getConnection()) { connection.ping(); }
        if (request.getSession(false)!=null) request.changeSessionId();
        contexts.saveContext(SecurityContextHolder.getContext(),request,response);
        Actor actor=(Actor)authentication.getPrincipal();
        return Map.of("tenant_id",actor.tenantId(),"user_id",actor.userId());
    }
    @DeleteMapping("/session") void logout(HttpServletRequest request) {
        if (request.getSession(false)!=null) request.getSession(false).invalidate();
        SecurityContextHolder.clearContext();
    }
}
