package com.devpilot.control.persistence.mapper;

import java.util.List;
import org.apache.ibatis.annotations.Param;
import com.devpilot.control.persistence.row.PersistenceRows.*;

public interface OutboxMapper {
    List<OutboxMessageRow> claimableMessages();
    int claimMessage(@Param("claimToken") String claimToken, @Param("messageId") String messageId);
    int markMessageSent(@Param("messageId") String messageId, @Param("claimToken") String claimToken);
    int releaseMessage(@Param("messageId") String messageId, @Param("claimToken") String claimToken);
}
