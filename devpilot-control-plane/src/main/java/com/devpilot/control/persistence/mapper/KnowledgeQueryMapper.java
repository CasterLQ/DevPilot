package com.devpilot.control.persistence.mapper;

import com.devpilot.control.persistence.row.ResourceRows.*;
import java.util.List;
import org.apache.ibatis.annotations.Param;

public interface KnowledgeQueryMapper {
    List<DocumentRow> listDocuments(DocumentQuery query);
    int countDocuments(DocumentQuery query);
    boolean documentExists(@Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("filename") String filename);
    List<JobRow> recentJobs(@Param("tenantId") String tenantId, @Param("projectId") String projectId);
}
