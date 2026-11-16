# M1 契约冻结批次验收

日期：2026-11-16。范围：M1 Task 2；状态：完成，独立审查Important已修正并通过回归。M0已经完成，本批不重复环境预检。

## 交付

- `contracts/v1/`：六份JSON Schema、23个静态合成JSON示例、93个共享有效/无效案例。
- Python/Java校验库：UTF-8/整数JSONprofile、字节上限、格式与语义、可信绑定比较、HTTP请求指纹。
- Java JAR包含同一组Schema，并测试默认classpath加载；Python缺失Schema包在接收消息前失败。
- [通信契约](../communication-v1.md)：命令/事件、状态接收、去重保留、DLQ重放和HTTP202/409语义。

绑定比较只验证与传入可信上下文相同，不完成可信身份、授权引用或数据库状态核验。样例hash是合成元数据，不是实际报告完整性验证。

## 测试结果

| 检查 | 实际结果 | 证据 |
|---|---|---|
| Python完整契约工程 | 97 passed，0 skipped | `artifacts/m1-contract-python-final.log` |
| Java完整契约工程 | 98 tests，0失败/错误/跳过；BUILD SUCCESS | `artifacts/m1-contract-java-final.log` |
| 共同输入/错误语义 | 两端均通过同一93个cases，包含有效、无效及边界值 | `contracts/v1/cases.json`及Java/Python测试 |
| 请求指纹 | 中文/Unicode转义/顺序/null规范化一致；emoji为相同原始UTF-8；CRLF内容保持区别 | 双端独立字节字面量与SHA256断言 |
| Java JDBC类型 | LongNode绑定与消息IntNode按数学整数值一致，Boolean不冒充数字 | JDBC long反例先失败后通过 |
| 格式/锁文件/本地链接 | 提交前实际检查 | 本轮记录及交付说明 |

测试数字不同是因为Java额外覆盖JDBC数值节点；两端共享输入数量仍是93。此处不涉及P3的108次运行或72次检索评估，不能混用指标。

## 关键失败反例

1. Python缺少校验模块、Java缺少ContractValidator时先失败，再实现。
2. 空JSON在Java被归为Schema错误，Python归解析错误；统一为INVALID_JSON。
3. Java日期格式库允许年份0000，Python不允许；在共享Schema明确排除0000。
4. Python的True==1会误匹配可信代次；增加精确类型检查，Boolean反例通过。
5. Java IntNode与JDBC LongNode的equals不相同；真实typed binding反例修正为整数值比较，仍拒绝Boolean/浮点。
6. 缺少Schema包不能静默初始化；以空目录反例固定启动失败。
7. 独立审查发现Unicode空白判断不同；先加入17个共享反例/正例，Java出现11项失败，再以显式Unicode集合统一全部非空文本及标识符规则，双端全套通过。

JSON Schema校验之外的检查均有双端约定；错误正文只保留稳定code，不转发底层输入片段。

审查与非阻断限制见[M1契约审查记录](M1_CONTRACT_REVIEW.md)；可提交的测试计数和源文件hash见[验证证据](evidence/M1_CONTRACT_VERIFICATION.json)。超长非法整数的错误分类差异已记录，Task3接入HTTP前统一。

## 复现

```powershell
uv sync --project contracts/tests/python --locked --python backend/.venv/Scripts/python.exe
uv run --project contracts/tests/python --locked pytest contracts/tests/python -q
mvn -f contracts/tests/java/pom.xml -B -ntp verify
```

Java使用M0已验证的Boot4.1.2/Java21/Jackson3，新增networknt json-schema-validator3.0.7；Python使用jsonschema4.26.0。未升级原backend/frontend依赖。

## 验收边界

- 本批没有HTTP任务端点、MySQL业务表、RabbitMQ消费者、持久幂等/SSE或权限服务；这些属于Task3/4和M2。
- 固定样例验证字段内时序，不依据测试机器当前时间过期；线上消费者还必须核对真实deadline和在线授权。
- 未连接或改变虚拟机，没有模型调用/Issue写入；旧产品代码与M0数据不变。
- Schema与消息合法不表示事实正确、业务完成或P3质量通过。
- 下一步：M1 Task3，使用已冻结的DTO/指纹/绑定规则实现控制面骨架、授权与原子任务受理。
