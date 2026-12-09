package com.devpilot.control.persistence.mapper;

import java.util.List;
import org.apache.ibatis.annotations.Param;
import com.devpilot.control.persistence.row.PersistenceRows.*;

public interface AuthorizationMapper {
    List<ProjectAccessRow> findProjectAccess(@Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("userId") String userId, @Param("lock") boolean lock);
}
