package com.devpilot.control.ops;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.util.HexFormat;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Lightweight W3C Trace Context ({@code traceparent}) propagation helper for Java Control Plane.
 * Format: {@code 00-<32-hex-trace-id>-<16-hex-span-id>-<2-hex-flags>}.
 */
public final class TraceContext {
    public static final String HEADER_NAME = "traceparent";
    private static final Pattern TRACEPARENT_RE = Pattern.compile(
        "^00-([0-9a-fA-F]{32})-([0-9a-fA-F]{16})-([0-9a-fA-F]{2})$"
    );
    private static final Pattern APP_TRACE_W3C_RE = Pattern.compile("^trace-([0-9a-fA-F]{32})$");
    private static final String ZERO_TRACE_ID = "0".repeat(32);
    private static final String ZERO_SPAN_ID = "0".repeat(16);
    private static final SecureRandom RANDOM = new SecureRandom();
    private static final HexFormat HEX = HexFormat.of();
    private static final ThreadLocal<ParsedTrace> CURRENT = new ThreadLocal<>();

    public record ParsedTrace(String traceId, String spanId, String flags) {
        public String toHeader() {
            return "00-" + traceId + "-" + spanId + "-" + flags;
        }
    }

    private TraceContext() {}

    public static ParsedTrace parse(String header) {
        if (header == null || header.isBlank()) {
            return null;
        }
        Matcher matcher = TRACEPARENT_RE.matcher(header.trim());
        if (!matcher.matches()) {
            return null;
        }
        String traceId = matcher.group(1).toLowerCase(Locale.ROOT);
        String spanId = matcher.group(2).toLowerCase(Locale.ROOT);
        String flags = matcher.group(3).toLowerCase(Locale.ROOT);
        if (ZERO_TRACE_ID.equals(traceId) || ZERO_SPAN_ID.equals(spanId)) {
            return null;
        }
        return new ParsedTrace(traceId, spanId, flags);
    }

    public static String bindInbound(String inboundHeader) {
        ParsedTrace parsed = parse(inboundHeader);
        ParsedTrace active = parsed != null
            ? parsed
            : new ParsedTrace(randomHex(16), randomHex(8), "01");
        CURRENT.set(active);
        return active.toHeader();
    }

    public static ParsedTrace current() {
        return CURRENT.get();
    }

    public static void clear() {
        CURRENT.remove();
    }

    /**
     * Application envelope {@code trace_id} compatible with contracts/v1 id pattern,
     * preserving the active 32-hex W3C trace_id across async MySQL outbox boundaries.
     */
    public static String appTraceId() {
        ParsedTrace active = CURRENT.get();
        String traceId = active != null ? active.traceId() : randomHex(16);
        return "trace-" + traceId;
    }

    /**
     * Derive a valid 32-hex W3C trace_id from an app-level trace_id or message_id.
     */
    public static String traceIdFromAppTrace(String appTraceId) {
        if (appTraceId == null || appTraceId.isBlank()) {
            return null;
        }
        String trimmed = appTraceId.trim();
        ParsedTrace direct = parse(trimmed);
        if (direct != null) {
            return direct.traceId();
        }
        Matcher matcher = APP_TRACE_W3C_RE.matcher(trimmed);
        if (matcher.matches()) {
            String candidate = matcher.group(1).toLowerCase(Locale.ROOT);
            if (!ZERO_TRACE_ID.equals(candidate)) {
                return candidate;
            }
        }
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256")
                .digest(trimmed.getBytes(StandardCharsets.UTF_8));
            String hex = HEX.formatHex(digest, 0, 16);
            return ZERO_TRACE_ID.equals(hex) ? randomHex(16) : hex;
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    /**
     * Mint a child outbound {@code traceparent} header preserving the active/derived W3C trace_id
     * and generating a fresh 16-hex span_id for the outbound hop.
     */
    public static String outboundTraceparent(String fallbackAppTraceId) {
        ParsedTrace active = CURRENT.get();
        String traceId;
        String flags = "01";
        if (active != null) {
            traceId = active.traceId();
            flags = active.flags();
        } else {
            String derived = traceIdFromAppTrace(fallbackAppTraceId);
            traceId = derived != null ? derived : randomHex(16);
        }
        return "00-" + traceId + "-" + randomHex(8) + "-" + flags;
    }

    public static String randomHex(int byteLength) {
        byte[] bytes = new byte[byteLength];
        while (true) {
            RANDOM.nextBytes(bytes);
            String hex = HEX.formatHex(bytes);
            if (!hex.chars().allMatch(ch -> ch == '0')) {
                return hex;
            }
        }
    }
}
