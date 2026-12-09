package com.devpilot.control.security;

public class ApiException extends RuntimeException {
    private final int status;
    public ApiException(int status, String code) { super(code); this.status=status; }
    public int status() { return status; }
}
