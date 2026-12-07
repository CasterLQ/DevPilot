package com.devpilot.control.security;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import com.devpilot.control.persistence.mapper.CredentialMapper;
import com.devpilot.control.persistence.row.PersistenceRows.*;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

@Service
public class CredentialService {
    private final CredentialMapper mapper;
    private final StringRedisTemplate redis;
    public CredentialService(CredentialMapper mapper,StringRedisTemplate redis) { this.mapper=mapper; this.redis=redis; }
    public Actor authenticate(String token) {
        if (token.length()<32 || token.length()>256) throw new ApiException(401,"UNAUTHENTICATED");
        try (var connection=redis.getConnectionFactory().getConnection()) { connection.ping(); }
        var actors=mapper.authenticate(hash(token));
        if (actors.size()!=1) throw new ApiException(401,"UNAUTHENTICATED");
        var row=actors.getFirst();
        return new Actor(row.tenantId(),row.userId(),row.credentialId());
    }
    public void requireActive(Actor actor) {
        Integer count=mapper.countActiveCredential(actor.credentialId(),actor.tenantId(),actor.userId());
        if (count==null || count!=1) throw new ApiException(401,"UNAUTHENTICATED");
    }
    public static String hash(String value) {
        try { return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8))); }
        catch (NoSuchAlgorithmException e) { throw new IllegalStateException(e); }
    }
}
