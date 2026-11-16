package com.devpilot.control.security;

import java.io.IOException;
import java.util.List;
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
                                      HttpSessionSecurityContextRepository repository) throws Exception {
        http.securityContext(context -> context.securityContextRepository(repository));
        http.csrf(csrf -> csrf.ignoringRequestMatchers(request -> request.getHeader("Authorization")!=null));
        http.authorizeHttpRequests(auth -> auth.requestMatchers("/actuator/health/**","/api/v1/auth/csrf").permitAll()
            .anyRequest().authenticated());
        http.exceptionHandling(errors -> errors.authenticationEntryPoint((req,res,e)->error(res,401,"UNAUTHENTICATED"))
            .accessDeniedHandler((req,res,e)->error(res,403,"FORBIDDEN")));
        http.addFilterBefore(new OncePerRequestFilter() {
            @Override protected void doFilterInternal(HttpServletRequest req, HttpServletResponse res, FilterChain chain)
                    throws ServletException, IOException {
                try {
                    String header=req.getHeader("Authorization");
                    if (header!=null) {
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
            }
        },CsrfFilter.class);
        return http.build();
    }
    static void error(HttpServletResponse response,int status,String code) throws IOException {
        response.setStatus(status); response.setContentType("application/json");
        response.getWriter().write("{\"code\":\""+code+"\"}");
    }
}
