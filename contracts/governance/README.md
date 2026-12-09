# Governance v1

公共DTO见 [M5接口](../../docs/architecture/M5_GOVERNANCE_API.md)。Java是动作hash/审批/许可/账本唯一权威，Python不消费审批命令，不新增MQ协议。

`v1/action-view.schema.json`约束公共动作预览，`v1/snapshot-vectors.json`给出跨语言payload hash样例。SHA256输入为递归按对象键排序、数组保留顺序、紧凑UTF-8 JSON，无ASCII转义；中文、LF换行、emoji和转义字符已纳入Java定向测试。标题/建议CRLF/CR转LF发生在生成预览时，审批直接复用服务器的content_hash。source_report_hash为精确原报告字节hash，与payload规范化hash不同。

许可不作为公共DTO字段或MQ消息传给客户端。Idempotency-Key与source_task_id绑定；新的正文需要新动作和新审批，不能用重试键修改已有预览。内部worker共用MySQL条件更新消费，HTTP POST在事务提交后执行且不自动重试。
