# Only us 网站模板

一个可自行修改的双人空间模板，包含注册登录、邀请码绑定、实时弹幕、悄悄话、签到、提醒、天气、相册、音乐、背景和 Web Push 接口。

本分享版不包含管理后台、真实数据库、用户上传内容、服务器资料、正式域名或任何密钥。

## 环境要求

- Windows 10/11
- Python 3.11 或更新版本
- Node.js 20 或更新版本

## 本地运行

1. 双击 `启动网站.bat`，或在 PowerShell 运行 `./start-site.ps1`。
2. 首次启动会安装 Python 与 npm 依赖，并创建空数据库。
3. 浏览器打开 `http://127.0.0.1:5174/`。

也可以分别运行：

```powershell
./start-backend.ps1 8003
./start-frontend.ps1 5174 http://127.0.0.1:8003
```

## 配置

本地体验不需要外部密钥。需要短信、AI 背景或 Web Push 时，把 `.env.example` 复制为 `.env`，再填写自己的服务配置。

`.env`、`backend/love_public.db` 和 `uploads/` 已被 Git 忽略，不能上传或发给别人。

## 自动检查

```powershell
./test-project.ps1
```

检查包括空临时数据库上的业务接口测试和前端正式构建。

## 目录

- `frontend/`：React + Vite 前端
- `backend/`：FastAPI + SQLite 后端
- `docs/`：结构和配置说明
- `frontend/public/assets/背景.webp`：通用示例背景，可替换为自己的图片

## 许可

仅允许个人、非商业使用，详见 `LICENSE.txt`。第三方软件与字体遵循各自许可证。
