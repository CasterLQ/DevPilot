package com.devpilot.control.persistence.mapper;

import java.util.List;
import org.apache.ibatis.annotations.Param;
import com.devpilot.control.persistence.row.PersistenceRows.*;

public interface CredentialMapper {
    List<CredentialRow> authenticate(@Param("tokenHash") String tokenHash);
    Integer countActiveCredential(@Param("credentialId") String credentialId, @Param("tenantId") String tenantId, @Param("userId") String userId);
}
