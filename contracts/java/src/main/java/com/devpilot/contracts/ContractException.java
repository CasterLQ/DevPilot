package com.devpilot.contracts;

/** Stable error code only; never includes untrusted payload or parser excerpts. */
public final class ContractException extends IllegalArgumentException {
    private final String code;

    public ContractException(String code) {
        super(code);
        this.code = code;
    }

    public String code() { return code; }
}
