package com.devpilot.control.security;

import java.util.Map;
import com.devpilot.contracts.ContractException;
import org.springframework.dao.DataAccessException;
import org.springframework.data.redis.RedisConnectionFailureException;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestControllerAdvice
public class ApiErrors {
    @ExceptionHandler(ApiException.class) ResponseEntity<?> api(ApiException e) { return response(e.status(),e.getMessage()); }
    @ExceptionHandler(ContractException.class) ResponseEntity<?> contract(ContractException e) {
        int status=switch(e.code()) { case "INVALID_JSON" -> 400; case "TOO_LARGE" -> 413; default -> 422; };
        return response(status,e.code());
    }
    @ExceptionHandler({DataAccessException.class,RedisConnectionFailureException.class})
    ResponseEntity<?> dependency(Exception e) { return response(503,"DEPENDENCY_UNAVAILABLE"); }
    private ResponseEntity<?> response(int status,String code) {
        return ResponseEntity.status(status).contentType(MediaType.APPLICATION_JSON).body(Map.of("code",code));
    }
}
