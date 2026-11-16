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
}
