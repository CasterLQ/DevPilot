package com.devpilot.control.persistence.mapper;

import com.devpilot.control.persistence.row.ResourceRows.ResourceCheck;
import org.apache.ibatis.annotations.Param;

public interface McpCheckMapper {
    String latestCheck(@Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("userId") String userId);
    int insertCheck(ResourceCheck check);
}
