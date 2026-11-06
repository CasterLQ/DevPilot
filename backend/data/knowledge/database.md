# Database / 数据库
SQLite 写事务应尽量短。数据库连接必须关闭；写入失败应回滚 transaction rollback。
相关问题：Issue 103 批量导入失败后事务未回滚。
