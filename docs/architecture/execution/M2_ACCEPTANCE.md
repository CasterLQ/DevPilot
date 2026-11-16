# M2 验收

日期为2026-11-16，范围为Task5–8。Java受理、RabbitMQ命令、Python持久接管、受控执行、报告校验、结果投影和持久SSE已接通。

## 交付行为

- Python将inbox、execution_job和accepted事件事务提交后ACK。相同execution使用新message_id保持一个job，内容与作用域冲突拒绝。
- 未开始的CLAIMED租约过期可由新worker接管并增加lease_epoch。RUNNING失联生成LOST，旧租约不能提交终态。
- 引擎状态、报告、事件和待发送状态同事务提交。发布确认后标记已发，确认与落库之间退出允许使用同一消息重投。
- Java通过独立方向服务令牌复核派发内容、grant、权限、当前执行和期限。报告从固定内部端点读取，验证作用域、实际大小和SHA256。
- inbox、execution sequence、业务状态、报告及task_event在控制库事务内提交后ACK。终态先到可补历史，迟到started保持业务终态。
- SSE读取持久事件，支持跨Java实例重连、游标归属校验和流中撤权。取消竞争下可见终止事件与GET一致。

## 实际覆盖

| 场景 | 实测内容 |
|---|---|
| 持久接管与fencing | MySQL真实去重、替换过期未执行租约、拒绝旧worker提交 |
| 三种结果 | 完成、证据不足、执行失败的HTTP/MQ/报告链路 |
| 重复命令 | 新message_id重复同execution，仅一个job |
| ACK后退出 | 子进程71退出后，两个worker竞争，只产生一次有效执行 |
| 执行完成后退出 | 子进程73退出，终态与Outbox保留 |
| 确认后退出 | 子进程74退出，过期claim重投原消息 |
| 结果乱序 | 终态先投递、历史补取、迟到started和重复终态保持一致 |
| SSE | 第二Java实例重连、重复/跨任务游标、连接中撤权 |
| 租户隔离 | 同名user/project、同幂等键独立；伪造作用域拒绝 |
| RUNNING退出 | 子进程72退出后LOST，保持一次started |
| Java提交后退出 | 单次Java容器75退出，重新投递保持一份业务结果 |
| 取消 | 取消状态阻止业务完成提交 |

组合脚本按11组运行，部分组合同时覆盖多个窗口。额外2组定向回归覆盖取消竞争和只剩1条的历史缺口。共享契约更新为8份Schema、99个共同案例，Python103通过、Java104通过。

## 审查修正

唯一一次独立审查提出2项Important，均先在真实服务复现失败。

1. 取消先提交，迟到finished仍含completed=true。修正可见终止事件为cancelled/false并移除报告引用，原消息保留在execution_event，V5迁移修正本批已生成的同类事件。
2. sequence最高4、已收到3条时，旧补取条件跳过最后1个缺口。修正为同时比较已收数量和最高序号，源历史恢复后定时补取通过。

首轮MySQL反例还发现JSON列不能写入binary字符串，执行命令改为UTF-8文本写入。测试环境更新镜像后使用`up`重建worker容器，保证执行代码与验收代码一致。

## 取舍和下一入口

按快速推进要求，将计划中的多个测试文件归并为组合脚本和2个定向回归。执行仓储与生命周期集中在execution.py，消费/发布/替身集中在worker.py，便于下一批定向抽取。

M2使用受控替身。默认all角色阻塞期间会延后发布事件，M3接真实长任务前使用独立发布角色。历史每次最多100条，完整长历史分页和持续吞吐接续M3。SSE代理片段已提供，当前通过直接HTTP验收。浏览器产品适配接续M4。

结果、日志/源码/镜像产物hash和部署状态见[验证证据](evidence/M2_VERIFICATION.json)。操作命令见[M2运行](../../../deploy/m2/README.md)，下一批按[M3实施计划](../../superpowers/plans/2026-11-16-m3-agent-extraction.md)推进。
