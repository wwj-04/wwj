# 网站核心文件

- `restored-main-v3.js` 是普通双人网站的兼容核心源码副本。
- 浏览器实际加载 `frontend/public/legacy/app-main-v5.js`。
- 管理员页面与管理员接口已从分享版中移除。
- 新功能放在 `frontend/src/` 的独立模块中，再从 `main.jsx` 注册。
