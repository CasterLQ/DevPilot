# Reliability / 可靠性
请求超时 timeout 必须使用明确的 deadline。重试 retry 最多三次，采用指数退避，避免服务雪崩。
相关问题：Issue 101 请求无限重试导致 CPU 占用过高，优先级高。
