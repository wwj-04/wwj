# 配置说明

配置从项目根目录 `.env` 读取。请从 `.env.example` 开始，不要把填有真实值的 `.env` 提交或发送给别人。

核心配置：

- `LOVE_APP_SECRET`：生产环境必须设置为随机长字符串。
- `LOVE_DB_PATH`：SQLite 数据库位置。
- `LOVE_UPLOAD_DIR`：用户上传文件目录。
- `LOVE_ALLOWED_ORIGINS`：允许访问 API 的前端地址。
- `LOVE_REDIS_URL`：Redis 地址；本地可设为 `disabled`。

短信、Web Push 和 AI 背景均为可选功能。没有配置时，不影响注册登录、邀请绑定、弹幕、签到和普通数据功能。

正式部署时必须使用 HTTPS，并自行设置数据库与上传目录备份、文件大小限制和访问权限。
