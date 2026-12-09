package com.devpilot.control;

import java.io.IOException;
import com.devpilot.contracts.ContractValidator;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.context.annotation.Bean;
import org.springframework.scheduling.annotation.EnableScheduling;

@SpringBootApplication(exclude=org.springframework.boot.security.autoconfigure.UserDetailsServiceAutoConfiguration.class)
@EnableScheduling
public class ControlPlaneApplication {
    public static void main(String[] args) { SpringApplication.run(ControlPlaneApplication.class,args); }
    @Bean ContractValidator contracts() throws IOException { return new ContractValidator(); }
}
