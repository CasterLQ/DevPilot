package com.devpilot.control;

import com.devpilot.control.governance.ActionSnapshot;
import com.devpilot.control.security.ApiException;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class GovernanceSnapshotTest {
    @Test @SuppressWarnings("unchecked") void crossLanguageChineseNewlineAndEmojiVectors()throws Exception{
        var file=java.nio.file.Path.of("..","contracts","governance","v1","snapshot-vectors.json");
        var vectors=com.devpilot.control.resource.ResourceInput.JSON.readValue(java.nio.file.Files.readAllBytes(file),List.class);
        for(Object raw:vectors){var vector=(Map<String,Object>)raw;assertEquals(vector.get("sha256"),ActionSnapshot.hash(vector.get("input")));}
    }
    @Test void mysqlBooleanExpressionMayBeNumeric(){assertTrue(ActionSnapshot.expired(1L));assertTrue(ActionSnapshot.expired(true));assertFalse(ActionSnapshot.expired(0L));assertFalse(ActionSnapshot.expired(null));}
    Map<String,Object> report() {
        return new HashMap<>(Map.of("repository","suite/test","repository_mode","github","outcome","completed",
            "evidence_catalog",Map.of("knowledge:中文",Map.of("content_hash","a".repeat(64))),
            "issues",List.of(Map.of("title","中文建议","recommendation","第一行\r\n第二行","evidence",List.of("knowledge:中文")))));
    }
    @Test void frozenPayloadAndCanonicalHash() {
        var p=ActionSnapshot.from(report(),"suite/test","op-one");
        assertEquals("第一行\n第二行\n\nEvidence:\n- knowledge:中文\n\n<!-- devpilot-operation:op-one -->",p.get("body"));
        assertEquals(ActionSnapshot.hash(p),ActionSnapshot.hash(new TreeMap<>(p)));
        var changed=new HashMap<>(p);changed.put("title","changed");assertNotEquals(ActionSnapshot.hash(p),ActionSnapshot.hash(changed));
    }
    @Test void refusesUnsupportedOrForeignSourcesAndSensitivePayload() {
        var p=report();assertThrows(ApiException.class,()->ActionSnapshot.from(p,"elsewhere/repo","op"));
        p.put("repository_mode","mock");assertThrows(ApiException.class,()->ActionSnapshot.from(p,"suite/test","op"));
        var unsupported=report();unsupported.put("issues",List.of(Map.of("title","unsupported","recommendation","x","evidence",List.of("unknown"))));
        var bad=unsupported;assertThrows(ApiException.class,()->ActionSnapshot.from(bad,"suite/test","op"));
        var sensitive=report();sensitive.put("issues",List.of(Map.of("title","Token","recommendation","ghp_"+"a".repeat(36),"evidence",List.of("knowledge:中文"))));
        assertThrows(ApiException.class,()->ActionSnapshot.from(sensitive,"suite/test","op"));
    }
    @Test void acceptsAlignedCodePrAndMemoryEvidenceAndBlocksExpandedSecrets() {
        Map<String,Object> aligned = new HashMap<>(Map.of(
            "repository","suite/test",
            "repository_mode","github",
            "outcome","completed",
            "code_evidence",List.of(Map.of("evidence_id","file:retry_worker.py:L1-L20","path","retry_worker.py")),
            "pull_requests",List.of(Map.of("source","https://github.com/suite/test/pull/42")),
            "pr_files",List.of(Map.of("source","https://github.com/suite/test/pull/42#file:retry_worker.py")),
            "memory_refs",List.of("mem-pref-1"),
            "issues",List.of(Map.of(
                "title","Harden retry worker timeout",
                "recommendation","Cap timeout at 10s with exponential backoff.",
                "evidence",List.of(
                    "file:retry_worker.py:L1-L20",
                    "https://github.com/suite/test/pull/42",
                    "https://github.com/suite/test/pull/42#file:retry_worker.py",
                    "mem-pref-1"
                )
            ))
        ));
        var snapshot = ActionSnapshot.from(aligned, "suite/test", "op-aligned");
        assertEquals("Harden retry worker timeout", snapshot.get("title"));
        assertTrue(snapshot.get("body").toString().contains("file:retry_worker.py:L1-L20"));
        assertTrue(snapshot.get("body").toString().contains("mem-pref-1"));

        var awsLeak = new HashMap<>(aligned);
        awsLeak.put("issues", List.of(Map.of("title","AWS","recommendation","key AKIAIOSFODNN7EXAMPLE","evidence",List.of("file:retry_worker.py:L1-L20"))));
        assertThrows(ApiException.class, () -> ActionSnapshot.from(awsLeak, "suite/test", "op-aws"));

        var dbUriLeak = new HashMap<>(aligned);
        dbUriLeak.put("issues", List.of(Map.of("title","DB","recommendation","postgres://admin:secret123@db:5432/app","evidence",List.of("file:retry_worker.py:L1-L20"))));
        assertThrows(ApiException.class, () -> ActionSnapshot.from(dbUriLeak, "suite/test", "op-db"));
    }
}
