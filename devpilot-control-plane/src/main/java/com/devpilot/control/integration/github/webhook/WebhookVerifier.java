package com.devpilot.control.integration.github.webhook;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.HexFormat;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import com.devpilot.control.security.ApiException;

public final class WebhookVerifier {
    private WebhookVerifier(){}
    public static String sign(String secret,byte[] raw){
        try{var mac=Mac.getInstance("HmacSHA256");mac.init(new SecretKeySpec(secret.getBytes(StandardCharsets.UTF_8),"HmacSHA256"));return "sha256="+HexFormat.of().formatHex(mac.doFinal(raw));}
        catch(java.security.GeneralSecurityException e){throw new IllegalStateException(e);}
    }
    public static void verify(String secret,byte[] raw,String signature){
        if(secret==null||secret.isBlank())throw new ApiException(503,"WEBHOOK_DISABLED");
        if(signature==null||!signature.matches("sha256=[a-f0-9]{64}")||!MessageDigest.isEqual(sign(secret,raw).getBytes(StandardCharsets.US_ASCII),signature.getBytes(StandardCharsets.US_ASCII)))throw new ApiException(401,"INVALID_WEBHOOK_SIGNATURE");
    }
}
