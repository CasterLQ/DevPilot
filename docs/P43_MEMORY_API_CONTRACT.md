# P4.3 Memory 后端接口与前端交接

2026-11-06。本轮为P4.3第一个资源子批次Memory，后续依次为MD/TXT Knowledge和受信任MCP只读管理。当前对话维护后端与共同契约，前端由独立对话接续。

## 记忆列表

GET `/devpilot/memories`沿用Bearer主体和项目角色。project_id默认default，前端请求显式携带当前授权project_id。客户端主体由BFF令牌确定。

| 参数 | 当前契约 |
|---|---|
| scope | 可选，user或project |
| kind | 可选，user_preference或project_fact |
| q | 可选，最多200字符，去首尾空白并casefold，字面匹配key或value |
| limit | 可选，显式指定时为1–100。未传时保留原完整列表行为 |
| offset | 默认0，非负。与limit共同分页，limit未传时读取offset之后全部记录 |

响应为`{memories:MemoryRecord[],total,limit,offset}`。未传limit时响应limit为null，前端新分页界面显式使用limit=20。原memories字段保留。所有筛选按AND组合，过滤后计算total，再按updated_at DESC/id DESC排序分页。空页200，memories=[]，total仍为同条件总数。

任务episode和过期记录继续排除。SDK先按所有者限定数据，当前分页在Python内完成。total覆盖实际匹配的有效可见记忆，不代表数据库物理行数。

## 用户与项目作用域

user_preference属于当前用户，可在该用户的其他授权项目中读取和应用。project_fact属于当前用户在特定项目下的事实。同项目另一用户读取自己的记忆空间。

viewer可读取自己的有效记忆，developer可捕获、编辑和删除自己的记忆。仅approver角色无memories.read/write。未知/无权项目、其他用户或其他项目的项目事实，沿用服务端权限与404/403语义。

## 捕获、编辑与删除

| 方法 | 请求及响应 |
|---|---|
| POST `/devpilot/memories` 或 `/capture` | `{project_id,message}`，message为1–8000字符。返回`{memories:[MemoryRecord...]}` |
| PATCH `/devpilot/memories/{id}` | `{project_id,value}`，value为1–2000字符。返回更新后的MemoryRecord |
| DELETE `/devpilot/memories/{id}` | query为project_id。成功返回`{deleted:true}` |

MemoryRecord包括id、kind、key、value、scope、source_type、source_ref、source_quote、version、created_at、updated_at、expires_at。时间使用Unix秒。

编辑会更新value、source_quote和source_ref，沿用当前显式来源类型，存储版本递增。source_ref可能是记忆操作的来源标识，展示时按实际字段表达，跳转前需确认存在可访问任务。

敏感字段和值沿用现有拒绝规则，400返回安全说明。非法查询参数和长度422，无认证/过期令牌/停用账号401，缺少操作权限403或404。跨作用域资源和隐藏episode不能通过编辑/删除绕过。

支持的明确声明如“报告使用 JSON”“项目使用 FastAPI”可由确定性提取完成，其他自然语言可能使用后端已配置模型。前端显示本次实际保存条目，空memories表示未提取出可保存事实。

## 权限变化与重读

捕获提取后、存储层内部查询结束且SDK写入紧前、以及响应返回前均有授权复核。列表读取与修改返回前也复核主体。已验证提取期间撤销令牌/账号/项目角色，以及存储内部查询后撤权时拒绝修改。

授权复核与SDK提交之间存在独立连接的竞态，当前保证不含事务级撤权原子性。多条捕获逐条保存，可能部分成功。客户端遇到超时或授权变化应重新认证并GET核对实际状态，再由用户决定后续动作。

现有写入是按kind/key覆盖，version为存储修订号，PATCH尚无expected_version或CAS冲突检测。前端编辑/删除应显示确认内容，成功后刷新对应用户/项目列表与会话缓存。并发编辑可能后写覆盖。

## 前端接续验收

1. 在当前授权项目显示user/project和kind筛选，使用limit=20、offset和q发起真实查询，展示空页及响应total。
2. 捕获两类明确记忆，编辑输出偏好后刷新和重新登录，核对版本与值，再删除并重读确认。
3. 同用户切项目时保留用户偏好，只显示该项目事实。切身份清理旧缓存，授权错误停止查询并隐藏受影响数据。
4. 以真实隔离后端+BFF浏览器验证搜索分页、持久CRUD、敏感输入拒绝、viewer只读、另一用户/项目隔离和撤权。

后端证据见 [Memory执行记录](../backend/docs/P43_MEMORY_EXECUTION.md) 与 [实际HTTP响应](../artifacts/p43-memory-api-evidence.json)。测试使用临时SQLite、合成身份、明确声明和Mock配置。前端浏览器验收待独立对话接续。

## 范围与待办

当前分页仍扫描当前所有者记忆，未做大规模负载验证。并发版本控制、批量事务及严格授权提交原子性继续待后续设计。独立审查记录的低优先级覆盖待办包括不同updated_at排序、完整来源字段断言、多候选中途撤权与写后返回失败语义。

Knowledge、MCP和资源浏览器验收完成后再汇总P4.3整体结果。P3冻结质量状态为未通过。
