package com.devpilot.control.persistence.mapper;

import java.util.List;
import org.apache.ibatis.annotations.Param;
import com.devpilot.control.persistence.row.PersistenceRows.*;

public interface WebhookMapper {
    int insertDelivery(@Param("deliveryId") String deliveryId, @Param("requestHash") String requestHash, @Param("eventName") String eventName, @Param("actionName") String actionName);
    WebhookDeliveryRow lockDelivery(@Param("deliveryId") String deliveryId);
    List<WebhookBindingRow> findBinding(@Param("installationId") Number installationId, @Param("repositoryId") Number repositoryId, @Param("repositoryFullName") String repositoryFullName);
    List<CredentialLockRow> lockBindingCredential(@Param("credentialId") String credentialId);
    RepositoryConfigurationRow lockBindingProject(@Param("tenantId") String tenantId, @Param("projectId") String projectId);
    int acceptDelivery(@Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("taskId") String taskId, @Param("deliveryId") String deliveryId);
    WebhookDeliveryRow findDelivery(@Param("deliveryId") String deliveryId);
    int ignoreDelivery(@Param("reasonCode") String reasonCode, @Param("deliveryId") String deliveryId);
}
