# Security / 安全
日志 logging 只允许记录脱敏后的字段。禁止输出 API token、密码和 Authorization header。
相关问题：Issue 102 调试日志包含 token，发布前必须修复。
