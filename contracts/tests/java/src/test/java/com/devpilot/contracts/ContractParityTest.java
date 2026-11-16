package com.devpilot.contracts;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.HexFormat;
import java.util.stream.Stream;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.MethodSource;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

import static org.junit.jupiter.api.Assertions.*;

class ContractParityTest {
    static final Path ROOT = Path.of(System.getProperty("contract.root"));
    static final JsonMapper JSON = JsonMapper.builder().build();

    static Stream<JsonNode> cases() throws Exception {
        return JSON.readTree(Files.readString(ROOT.resolve("cases.json"))).valueStream();
    }

    static byte[] wire(JsonNode test) throws Exception {
        byte[] data;
        if (test.has("wire")) data = test.path("wire").asString().getBytes(StandardCharsets.UTF_8);
        else if (test.has("wire_hex")) data = HexFormat.of().parseHex(test.path("wire_hex").asString());
        else {
            data = Files.readAllBytes(ROOT.resolve(test.path("file").asString()));
            if (test.has("changes") || test.has("remove")) {
                ObjectNode value = (ObjectNode) JSON.readTree(data);
                if (test.has("changes")) {
                    for (var entry : test.path("changes").properties()) {
                        String[] parts = entry.getKey().split("\\.");
                        ObjectNode parent = value;
                        for (int i = 0; i < parts.length - 1; i++) parent = (ObjectNode) parent.path(parts[i]);
                        parent.set(parts[parts.length - 1], entry.getValue());
                    }
                }
                if (test.has("remove")) for (JsonNode name : test.path("remove")) {
                    String[] parts = name.asString().split("\\.");
                    ObjectNode parent = value;
                    for (int i = 0; i < parts.length - 1; i++) parent = (ObjectNode) parent.path(parts[i]);
                    parent.remove(parts[parts.length - 1]);
                }
                data = JSON.writeValueAsBytes(value);
            }
        }
        if (test.has("pad_to_bytes")) {
            int original = data.length, target = test.path("pad_to_bytes").asInt();
            assertTrue(original <= target);
            data = Arrays.copyOf(data, target);
            Arrays.fill(data, original, target, (byte) ' ');
        }
        return data;
    }

    @ParameterizedTest(name = "{index}: {0}")
    @MethodSource("cases")
    void sharedWireCase(JsonNode test) throws Exception {
        ContractValidator validator = new ContractValidator(ROOT);
        if (test.path("valid").asBoolean()) {
            assertNotNull(validator.validate(test.path("schema").asString(), wire(test), test.get("binding")));
        } else {
            ContractException error = assertThrows(ContractException.class,
                () -> validator.validate(test.path("schema").asString(), wire(test), test.get("binding")));
            assertEquals(test.path("error").asString(), error.code(), test.path("id").asString());
        }
    }

    @Test
    void jdbcLongBindingMatchesWireIntegerValues() throws Exception {
        byte[] raw = Files.readAllBytes(ROOT.resolve("examples/analysis-requested.json"));
        JsonNode command = JSON.readTree(raw);
        ObjectNode binding = JSON.createObjectNode();
        for (String field : new String[]{"tenant_id", "project_id", "task_id", "execution_id"})
            binding.set(field, command.path(field));
        binding.put("attempt_no", 1L);
        binding.put("generation", 1L);
        assertDoesNotThrow(() -> new ContractValidator(ROOT).validate("analysis-requested", raw, binding));
    }

    @Test
    void fingerprintUsesRawUtf8ForSupplementaryUnicode() throws Exception {
        byte[] raw = "{\"project_id\":\"project-demo\",\"message\":\"中文🔍\"}".getBytes(StandardCharsets.UTF_8);
        byte[] canonical = "{\"message\":\"中文🔍\",\"project_id\":\"project-demo\",\"session_id\":null}".getBytes(StandardCharsets.UTF_8);
        String expected = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(canonical));
        assertEquals(expected, new ContractValidator(ROOT).requestFingerprint(raw));
    }

    @Test
    void missingSchemaBundleFailsBeforeAcceptingTraffic(@TempDir Path directory) {
        var failure = assertThrows(IllegalArgumentException.class, () -> new ContractValidator(directory));
        assertTrue(failure.getMessage().contains("bundle"));
    }

    @Test
    void schemasAreBundledForServiceStartup() throws Exception {
        byte[] data = Files.readAllBytes(ROOT.resolve("examples/analysis-requested.json"));
        assertEquals("analysis.requested.v1", new ContractValidator().validate("analysis-requested", data, null)
            .path("message_type").asString());
    }

    @Test
    void requestFingerprintHasTheSameCanonicalUtf8Bytes() throws Exception {
        ContractValidator validator = new ContractValidator(ROOT);
        byte[] original = "{\"project_id\":\"project-demo\",\"message\":\"\\u4e2d\\u6587\"}".getBytes(StandardCharsets.UTF_8);
        byte[] reordered = "{\"session_id\":null,\"message\":\"中文\",\"project_id\":\"project-demo\"}\r\n".getBytes(StandardCharsets.UTF_8);
        String canonical = "{\"message\":\"中文\",\"project_id\":\"project-demo\",\"session_id\":null}";
        String expected = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(canonical.getBytes(StandardCharsets.UTF_8)));
        assertEquals(expected, validator.requestFingerprint(original));
        assertEquals(expected, validator.requestFingerprint(reordered));
        byte[] lf = "{\"message\":\"第一行\\n第二行\",\"project_id\":\"project-demo\"}".getBytes(StandardCharsets.UTF_8);
        byte[] crlf = "{\"message\":\"第一行\\r\\n第二行\",\"project_id\":\"project-demo\"}".getBytes(StandardCharsets.UTF_8);
        assertNotEquals(validator.requestFingerprint(lf), validator.requestFingerprint(crlf));
    }
}
