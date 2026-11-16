package com.devpilot.control.security;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

@Service
public class CredentialService {
    private final JdbcTemplate db;
    private final StringRedisTemplate redis;
    public CredentialService(JdbcTemplate db,StringRedisTemplate redis) { this.db=db; this.redis=redis; }
    public Actor authenticate(String token) {
        if (token.length()<32 || token.length()>256) throw new ApiException(401,"UNAUTHENTICATED");
        try (var connection=redis.getConnectionFactory().getConnection()) { connection.ping(); }
        var actors=db.query("""
            SELECT c.tenant_id,c.user_id,c.credential_id FROM access_credential c
            JOIN app_user u ON u.tenant_id=c.tenant_id AND u.user_id=c.user_id
            JOIN tenant t ON t.tenant_id=c.tenant_id
            WHERE c.token_hash=? AND c.enabled AND u.enabled AND t.enabled
              AND (c.expires_at IS NULL OR c.expires_at>CURRENT_TIMESTAMP(6))
            """,(rs,n)->new Actor(rs.getString(1),rs.getString(2),rs.getString(3)),hash(token));
        if (actors.size()!=1) throw new ApiException(401,"UNAUTHENTICATED");
        return actors.getFirst();
    }
    public void requireActive(Actor actor) {
        Integer count=db.queryForObject("""
            SELECT COUNT(*) FROM access_credential c
            JOIN app_user u ON u.tenant_id=c.tenant_id AND u.user_id=c.user_id
            JOIN tenant t ON t.tenant_id=c.tenant_id
            WHERE c.credential_id=? AND c.tenant_id=? AND c.user_id=? AND c.enabled AND u.enabled AND t.enabled
              AND (c.expires_at IS NULL OR c.expires_at>CURRENT_TIMESTAMP(6))
            """,Integer.class,actor.credentialId(),actor.tenantId(),actor.userId());
        if (count==null || count!=1) throw new ApiException(401,"UNAUTHENTICATED");
    }
    public static String hash(String value) {
        try { return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8))); }
        catch (NoSuchAlgorithmException e) { throw new IllegalStateException(e); }
    }
}
