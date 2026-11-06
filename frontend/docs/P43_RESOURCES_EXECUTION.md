# P4.3 Memory 与 Knowledge 前端执行记录

2026-11-06，执行用户“推进4”，按 [实施计划](superpowers/plans/2026-11-06-p43-resources-frontend.md) 顺序完成Memory、Knowledge资源子批次，沿用精简测试要求。

## 实现

Memory由旧基础CRUD改为统一身份/项目/角色的资源页面，接捕获、q/scope/kind、20条分页、实际total、编辑/删除确认。来源、陈述、时间、期限和版本按真实字段展示，捕获无提取时明确为空。编辑2000字符限制与无CAS版本语义在确认中体现。

Knowledge由能力占位页改为真实文档管理。新增精确BFF白名单、运行时schema与领域服务，支持严格UTF-8 MD/TXT上传、64KiB限制、文档元数据、索引持久job、整体重建、检索证据和删除。上传、索引与检索分别由用户触发，纯文本显示来源内容。重建超时后查询状态，服务端结果未知时保持核对提示。

资源请求边界复用现有Query与WorkspaceStore，按主体/项目/资源隔离，中止离页和旧作用域请求。写请求同步锁定、不自动重试，结束后重读实际状态。拒权隐藏列表、操作结果与确认窗口，清理项目缓存；重新检查权限保持遮蔽，实际GET成功后恢复。

## 实施决定

- 第4项依据当前P4资源路线落实Memory和Knowledge，复用已交付接口。原目标文件快照与hash在artifacts/p43-resources-frontend/before及before-hashes.json。沿用无HEAD工作区，新增文件与最终hash单独核对。
- 复用现有Dialog，为通用资源确认新增可选关闭标签，默认提案行为保留。两资源共享中止/拒权请求边界，各自维护领域服务和页面。
- Memory与Knowledge分别验收后汇总，新增8项关键契约/组件检查和4个资源浏览器场景。复用既有MCP浏览器回归，完整工作台/治理/提案矩阵保留先前批次证据。
- Knowledge UI使用项目整体重建入口。持久状态正在读取或错误时展示未知/错误，索引请求与服务端running/indexing期间轮询2秒，离页或拒权停止。当前仍为同步索引契约。

## 先失败后实现

新服务缺失时契约检查失败，Memory新操作未接时组件2项失败，接入后通过。Knowledge组件缺失时失败，接入后补等待实际状态加载，关键检查共6项通过。

首次浏览器2通过、2失败，Knowledge实际索引和共享只读均通过，Memory捕获/编辑/重登录/删除已走完，但敏感拒绝断言误匹配Next路由播报alert。另一失败在项目切回后立刻撤权，刷新按钮已被拒权态禁用。断言限定main且等待该项目首轮读取完成后，4场景全部通过。

初次类型检查发现Query推导未知和返回union推导差异，补显式泛型后通过。构建发现浏览器测试局部变量document遮蔽DOM类型，重命名为documentRow。

资源与MCP组合回归首次6通过、2失败。证据显示上传已成功，但GET documents和GET index并发争用项目知识锁，文档查询409后列表不可见。前端遵循契约，对两种只读GET的409延迟1秒最多补读一次，写操作沿用显式提交，修复后8场景通过。状态尚不可用时不推断“没有作业”。

## 独立审查

一次只读审查发现1项Important，重新检查权限直接清拒权态会短暂显示保留的捕获或检索结果。新增反例证实，现由服务端授权GET核对成功后恢复，重查前清理本地结果/确认对象。

审查另指出连续文件解码可能晚到覆盖。该问题会影响实际上传对象，按正确性问题修复，读取序号保障只采用最新选择。两个反例先2失败、4通过，修复后8项关键检查通过。

轮询原先随所有资源操作busy触发，已收紧为索引请求及真实indexing/running。无延后审查项。

## 当次门禁

证据目录为artifacts/p43-resources-frontend。

| 命令，在frontend执行 | 结果 | 日志 |
|---|---|---|
| pnpm exec vitest run tests/resources.test.ts tests/resource-centers.test.tsx | 8 passed | review-green.log |
| pnpm test | 32文件、224 passed | tests-final.log |
| pnpm lint | 通过 | lint-final.log |
| pnpm build | 通过 | build-final.log |
| pnpm typecheck | 通过 | typecheck-final.log |
| pnpm exec playwright test resources.spec.ts | 4 passed，23.5秒 | e2e-second.log |
| pnpm exec playwright test resources.spec.ts mcp.spec.ts | 8 passed，40.8秒，pageerror断言通过 | e2e-final-fixed.log |

完整工作台/审批/任务/提案矩阵沿用对应批次证据，本轮依用户要求聚焦受影响路径。

## 联调边界与后续

真实隔离后端+BFF，临时账号/SQLite/文件与索引。Memory用确定性明确声明，Knowledge实际使用本地FastEmbed/LanceDB，模型配置Mock，付费模型调用和真实GitHub写入均为0。界面已检查1440px和390px截图。

已知开发服务器destination stream日志沿用前期记录，当前浏览器pageerror检查通过。接口问题与当前适配需求见 [资源同步](../../docs/P43_RESOURCES_FRONTEND_SYNC.md)，本批无新增必需后端适配项。后续Dashboard/Observability与部署按对应阶段接续。
