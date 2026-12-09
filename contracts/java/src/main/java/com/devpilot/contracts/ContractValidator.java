package com.devpilot.contracts;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.time.OffsetDateTime;
import java.util.HashMap;
import java.util.HashSet;
import java.util.HexFormat;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;

import com.networknt.schema.Schema;
import com.networknt.schema.SchemaLocation;
import com.networknt.schema.SchemaRegistry;
import com.networknt.schema.SchemaRegistryConfig;
import com.networknt.schema.SpecificationVersion;
import tools.jackson.core.json.JsonFactory;
import tools.jackson.core.StreamReadConstraints;
import tools.jackson.core.StreamReadFeature;
import tools.jackson.databind.DeserializationFeature;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** Offline schema/profile/binding validation. Authentication and database state remain service duties. */
public final class ContractValidator {
    private static final String BASE = "https://contracts.devpilot.invalid/v1/";
    private static final Set<String> KINDS = Set.of("analysis-requested", "cancel-requested",
        "execution-event", "task-request", "task-receipt", "task-view", "task-event");
    private static final Set<String> BINDING_FIELDS = Set.of("tenant_id", "project_id", "task_id",
        "execution_id", "attempt_no", "generation");
    private static final JsonMapper JSON = JsonMapper.builder(JsonFactory.builder()
            .streamReadConstraints(StreamReadConstraints.builder().maxNestingDepth(32).maxNumberLength(1000).build())
            .enable(StreamReadFeature.STRICT_DUPLICATE_DETECTION).build())
        .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS).build();
    private final Map<String, Schema> schemas = new HashMap<>();

    public ContractValidator(Path directory) throws IOException {
        this(loadFiles(directory));
    }

    public ContractValidator() throws IOException {
        this(loadClasspath());
    }

    private ContractValidator(Map<String, String> documents) {
        Set<String> required = new HashSet<>(KINDS);
        required.add("envelope");
        if (required.stream().anyMatch(name -> !documents.containsKey(BASE + name + ".schema.json")))
            throw new IllegalArgumentException("Contract bundle incomplete");
        SchemaRegistry registry = SchemaRegistry.withDefaultDialect(SpecificationVersion.DRAFT_2020_12,
            builder -> builder.schemas(documents)
                .schemaRegistryConfig(SchemaRegistryConfig.builder().formatAssertionsEnabled(true).build())
                .schemaLoader(loader -> loader.allow(iri -> documents.containsKey(iri.toString())
                    || iri.toString().startsWith("https://json-schema.org/"))));
        for (String kind : KINDS) {
            schemas.put(kind, registry.getSchema(SchemaLocation.of(BASE + kind + ".schema.json")));
        }
    }

    private static Map<String, String> loadFiles(Path directory) throws IOException {
        Map<String, String> documents = new HashMap<>();
        try (var paths = Files.list(directory)) {
            for (Path file : paths.filter(p -> p.getFileName().toString().endsWith(".schema.json")).toList()) {
                String data = Files.readString(file, StandardCharsets.UTF_8);
                documents.put(JSON.readTree(data).path("$id").asString(), data);
            }
        }
        return documents;
    }

    private static Map<String, String> loadClasspath() throws IOException {
        Map<String, String> documents = new HashMap<>();
        Set<String> names = new HashSet<>(KINDS);
        names.add("envelope");
        for (String name : names) {
            try (var stream = ContractValidator.class.getClassLoader()
                    .getResourceAsStream("devpilot-contracts/v1/" + name + ".schema.json")) {
                if (stream == null) throw new IOException("Contract schemas not packaged");
                String data = new String(stream.readAllBytes(), StandardCharsets.UTF_8);
                documents.put(BASE + name + ".schema.json", data);
            }
        }
        return documents;
    }

    public JsonNode validate(String kind, byte[] raw, JsonNode binding) {
        if (!KINDS.contains(kind)) throw new ContractException("SCHEMA_INVALID");
        int limit = kind.equals("execution-event") ? 65536 : 262144;
        if (raw.length > limit) throw new ContractException("TOO_LARGE");
        JsonNode value;
        try {
            if (raw.length >= 3 && raw[0] == (byte) 0xef && raw[1] == (byte) 0xbb && raw[2] == (byte) 0xbf)
                throw new ContractException("INVALID_JSON");
            String data = StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(raw)).toString();
            value = JSON.readTree(data);
            if (value == null || value.isMissingNode()) throw new ContractException("INVALID_JSON");
            checkProfile(value);
        } catch (ContractException exception) {
            throw exception;
        } catch (Exception exception) {
            throw new ContractException("INVALID_JSON");
        }
        if (!schemas.get(kind).validate(value).isEmpty()) throw new ContractException("SCHEMA_INVALID");
        if (binding != null) {
            if (!binding.isObject() || !binding.propertyNames().equals(BINDING_FIELDS))
                throw new ContractException("SCOPE_MISMATCH");
            for (String field : BINDING_FIELDS) {
                JsonNode expected = binding.path(field), actual = value.path(field);
                boolean numeric = field.equals("attempt_no") || field.equals("generation");
                boolean matches = numeric
                    ? expected.isIntegralNumber() && actual.isIntegralNumber()
                        && expected.bigIntegerValue().equals(actual.bigIntegerValue())
                    : expected.isString() && actual.isString() && expected.asString().equals(actual.asString());
                if (!matches) throw new ContractException("SCOPE_MISMATCH");
            }
        }
        semantics(value);
        return value;
    }

    private static void checkProfile(JsonNode node) {
        if (node.isFloatingPointNumber()) throw new ContractException("INVALID_JSON");
        if (node.isString()) checkString(node.asString());
        if (node.isObject()) for (var property : node.properties()) {
            checkString(property.getKey());
            checkProfile(property.getValue());
        }
        else if (node.isArray()) for (JsonNode child : node) checkProfile(child);
    }

    private static void checkString(String value) {
        for (int i = 0; i < value.length(); i++) {
            char ch = value.charAt(i);
            if (Character.isHighSurrogate(ch)) {
                if (++i >= value.length() || !Character.isLowSurrogate(value.charAt(i)))
                    throw new ContractException("INVALID_JSON");
            } else if (Character.isLowSurrogate(ch)) throw new ContractException("INVALID_JSON");
        }
    }

    private static void semantics(JsonNode value) {
        JsonNode payload = value.path("payload");
        String type = value.path("message_type").asString("");
        String expiry = type.equals("analysis.requested.v1") ? "deadline_at"
            : type.equals("execution.heartbeat.v1") ? "lease_expires_at" : null;
        if (expiry != null && !OffsetDateTime.parse(payload.path(expiry).asString())
                .isAfter(OffsetDateTime.parse(value.path("occurred_at").asString())))
            throw new ContractException("SEMANTIC_INVALID");
        if (type.equals("execution.usage_reported.v1") && payload.path("usage_status").asString().equals("reported")) {
            long sum = payload.path("input_tokens").asLong() + payload.path("output_tokens").asLong();
            if (sum != payload.path("total_tokens").asLong()) throw new ContractException("SEMANTIC_INVALID");
        }
    }

    public String requestFingerprint(byte[] raw) {
        JsonNode value = validate("task-request", raw, null);
        Map<String, Object> normalized = new TreeMap<>();
        normalized.put("message", value.path("message").asString());
        normalized.put("project_id", value.path("project_id").asString());
        normalized.put("session_id", value.hasNonNull("session_id") ? value.path("session_id").asString() : null);
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(JSON.writeValueAsBytes(normalized)));
        } catch (Exception exception) {
            throw new IllegalStateException("Fingerprint unavailable", exception);
        }
    }
}
