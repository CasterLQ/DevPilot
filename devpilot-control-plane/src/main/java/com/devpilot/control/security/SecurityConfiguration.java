package com.devpilot.control.security;

import java.io.IOException;
import java.util.List;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import com.devpilot.control.ops.TraceContext;
import org.springframework.core.env.Environment;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import jakarta.servlet.*;
import jakarta.servlet.http.*;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.dao.DataAccessException;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.context.HttpSessionSecurityContextRepository;
import org.springframework.security.web.csrf.CsrfFilter;
import org.springframework.web.filter.OncePerRequestFilter;

@Configuration
public class SecurityConfiguration {
    @Bean HttpSessionSecurityContextRepository contextRepository() { return new HttpSessionSecurityContextRepository(); }
    @Bean SecurityFilterChain security(HttpSecurity http, CredentialService credentials,
                                      HttpSessionSecurityContextRepository repository,Environment environment) throws Exception {
        http.securityContext(context -> context.securityContextRepository(repository));
        http.csrf(csrf -> csrf.ignoringRequestMatchers(request -> request.getHeader("Authorization")!=null||request.getRequestURI().equals("/api/v1/integrations/github/webhook")));
        http.authorizeHttpRequests(auth -> auth.requestMatchers("/actuator/health/**","/api/v1/auth/csrf").permitAll()
            .requestMatchers("/api/v1/integrations/github/webhook").permitAll()
            .requestMatchers("/internal/v1/**").hasRole("ENGINE")
            .anyRequest().authenticated());
        http.exceptionHandling(errors -> errors.authenticationEntryPoint((req,res,e)->error(res,401,"UNAUTHENTICATED"))
            .accessDeniedHandler((req,res,e)->error(res,403,"FORBIDDEN")));
        http.addFilterBefore(new OncePerRequestFilter() {
            @Override protected void doFilterInternal(HttpServletRequest req, HttpServletResponse res, FilterChain chain)
                    throws ServletException, IOException {
                String activeTraceparent = TraceContext.bindInbound(req.getHeader(TraceContext.HEADER_NAME));
                res.setHeader(TraceContext.HEADER_NAME, activeTraceparent);
                try {
                    try {
                        String header=req.getHeader("Authorization");
                        if(req.getRequestURI().equals("/api/v1/integrations/github/webhook")) {
                            SecurityContextHolder.clearContext();
                        } else if (req.getRequestURI().startsWith("/internal/v1/")) {
                            String expected=environment.getProperty("DEVPILOT_ENGINE_SERVICE_TOKEN_SHA256","");
                            String token=header!=null && header.startsWith("Bearer ")?header.substring(7):"";
                            if (expected.length()!=64 || !MessageDigest.isEqual(expected.getBytes(StandardCharsets.US_ASCII),
                                    CredentialService.hash(token).getBytes(StandardCharsets.US_ASCII))) throw new ApiException(401,"UNAUTHENTICATED");
                            var context=SecurityContextHolder.createEmptyContext();
                            context.setAuthentication(UsernamePasswordAuthenticationToken.authenticated("agent-engine",null,List.of(new SimpleGrantedAuthority("ROLE_ENGINE"))));
                            SecurityContextHolder.setContext(context);
                        } else if (header!=null) {
                            if (!header.startsWith("Bearer ")) throw new ApiException(401,"UNAUTHENTICATED");
                            Actor actor=credentials.authenticate(header.substring(7));
                            var context=SecurityContextHolder.createEmptyContext();
                            context.setAuthentication(UsernamePasswordAuthenticationToken.authenticated(actor,null,List.of()));
                            SecurityContextHolder.setContext(context);
                        } else {
                            var auth=SecurityContextHolder.getContext().getAuthentication();
                            if (auth!=null && auth.getPrincipal() instanceof Actor actor) credentials.requireActive(actor);
                        }
                    } catch (ApiException e) { SecurityContextHolder.clearContext(); error(res,e.status(),e.getMessage()); return; }
                    catch (DataAccessException e) { error(res,503,"DEPENDENCY_UNAVAILABLE"); return; }
                    chain.doFilter(req,res);
                } finally { TraceContext.clear(); }
            }
        },CsrfFilter.class);
        return http.build();
    }
    static void error(HttpServletResponse response,int status,String code) throws IOException {
        response.setStatus(status); response.setContentType("application/json");
        response.getWriter().write("{\"code\":\""+code+"\"}");
    }
}
