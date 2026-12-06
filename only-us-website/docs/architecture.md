# 项目结构

## 前端

- `frontend/src/entry.jsx`：前端入口和字体加载。
- `frontend/src/main.jsx`：加载稳定核心与功能模块。
- `frontend/src/features/`：背景、生日祝福、签到、互动、消息、通知、提醒和天气。
- `frontend/public/legacy/app-main-v5.js`：当前稳定 UI 核心。

## 后端

- `backend/core/`：FastAPI 应用、数据库和限流基础能力。
- `backend/routes/`：账号、背景、互动、媒体、回忆、通知、提醒、天气和 WebSocket。
- `backend/init_db.py`：创建空 SQLite 数据库结构。
- `backend/tests/`：使用临时目录和虚构账号的自动测试。

所有双人空间的业务数据按 `space_id` 隔离，私人记事内容同时按当前用户身份限制。上传文件按用户和双人空间分目录保存。

本模板没有管理后台和管理员接口。
