package com.devpilot.control.persistence;

import org.mybatis.spring.annotation.MapperScan;
import org.springframework.context.annotation.Configuration;

/** Mappers share Boot's DataSource and Spring transaction manager with legacy JDBC. */
@Configuration(proxyBeanMethods = false)
@MapperScan("com.devpilot.control.persistence.mapper")
public class MybatisConfiguration {}
