package com.devpilot.control.security;

import java.io.Serializable;

public record Actor(String tenantId, String userId, String credentialId) implements Serializable {}
