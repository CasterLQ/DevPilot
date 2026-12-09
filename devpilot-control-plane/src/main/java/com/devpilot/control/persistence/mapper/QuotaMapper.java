package com.devpilot.control.persistence.mapper;

import java.util.List;
import java.sql.Date;
import org.apache.ibatis.annotations.Param;
import com.devpilot.control.persistence.row.PersistenceRows.*;

public interface QuotaMapper {
    int insertBucket(@Param("tenantId") String tenantId, @Param("scopeType") String scopeType, @Param("projectId") String projectId, @Param("quotaDay") java.sql.Date quotaDay);
    List<QuotaPolicyRow> findPolicy(@Param("tenantId") String tenantId, @Param("scopeType") String scopeType, @Param("projectId") String projectId);
    List<QuotaBucketRow> findBucket(@Param("tenantId") String tenantId, @Param("scopeType") String scopeType, @Param("projectId") String projectId, @Param("quotaDay") java.sql.Date quotaDay, @Param("lock") boolean lock);
    Date utcDay();
    List<QuotaReservationRow> lockReservation(@Param("callId") String callId);
    int chargeBucket(@Param("amount") Number amount, @Param("tenantId") String tenantId, @Param("scopeType") String scopeType, @Param("projectId") String projectId, @Param("quotaDay") java.sql.Date quotaDay);
    int insertReservation(@Param("callId") String callId, @Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("executionId") String executionId, @Param("generation") Number generation, @Param("leaseEpoch") Number leaseEpoch, @Param("workerId") String workerId, @Param("requestHash") String requestHash, @Param("quotaDay") java.sql.Date quotaDay, @Param("reservedTokens") Number reservedTokens);
    QuotaReservationRow findReservation(@Param("callId") String callId);
    List<QuotaReservationRow> listReservation(@Param("callId") String callId);
    QuotaReservationRow lockReservationByScope(@Param("callId") String callId);
    int chargeBucketByScope(@Param("delta") Number delta, @Param("tenantId") String tenantId, @Param("scopeType") String scopeType, @Param("projectId") String projectId, @Param("quotaDay") java.sql.Date quotaDay);
    int settleReservation(@Param("state") String state, @Param("actualTokens") Number actualTokens, @Param("settlementHash") String settlementHash, @Param("callId") String callId);
    List<ReservationCountRow> reservationCounts(@Param("tenantId") String tenantId, @Param("projectId") String projectId, @Param("quotaDay") java.sql.Date quotaDay);
}
