# MusicBox · 私人音乐库

一个运行在本机 Windows 上的 **QQ 音乐多维标签管理与智能歌单应用**。

它不是用来替代 QQ 音乐的播放器，而是你的**本地曲库大脑**：将你的「我喜欢」与自建歌单安全同步到本地 SQLite，免费自动补全发行年代、语种、地区、流派、节奏与版本，支持人工多维打标（🔒 锁定防覆盖）与可选 AI 情绪/场景分类，并将符合条件的**智能歌单安全回写到 QQ 音乐**——让你继续在电脑和手机的 QQ 音乐原生客户端里无损、AFK 连续播放。

---

## 核心功能

- **数据主权在本地**：全部歌曲信息、多维标签、星级评分、个人笔记和智能歌单规则独立保存在本地 `data/musicbox.db`（SQLite），支持一键导出 JSON / CSV / SQLite 备份。
- **零 AI 成本免费分类**：直接读取 QQ 音乐官方歌曲详情与规则引擎，自动提取 **年代（70s–20s）、语种、地区（中国大陆 / 港台 / 日本 / 欧美 / 韩国）、流派（Pop / Rock / 民谣 / 电子 / R&B / Jazz 等）、节奏（BPM）与版本（原版 / Live / Remix / 伴奏 / 翻唱）**，不配大模型也能完整使用。
- **多维组合筛选**：支持跨维度 AND、同维度多选 OR、排除模式（右键快速排除）、发行年份区间、最低评分和关键词实时搜索。
- **人工锁定保护（🔒）**：在歌曲抽屉中手动修改任意维度的标签后自动锁定该维度，后续无论重跑规则还是 AI 批量分类，都绝不覆盖你的人工修改。
- **可选 AI 自动打标签**：支持任意 **OpenAI 兼容接口**（内置 DeepSeek / 通义千问 / Gemini / OpenAI / 本地 Ollama 一键预设），专注补充「情绪 / 场景」等主观维度；API Key 使用 **Windows DPAPI** 本地加密存储。
- **智能歌单 + 受控安全回写 QQ 音乐**：
  - 在筛选页一键「＋ 创建智能歌单」，或用可视化规则编辑器自由组合条件；
  - 同步到 QQ 音乐具备**四道安全护栏**：永久禁止修改/删除「我喜欢」（`dir_id=201`）→ 强制通过写前探针（`qqmusic_probe_write`）→ SHA-256 差异预览确认 → 每批 ≤20 首写入并回读验证。
- **后台定时增量同步**：可按计划自动拉取新红心 → 免费补齐元数据 → 增量更新已勾选回写的智能歌单。
- **手机端 PWA + 局域网访问**：单端口托管前后端，同 Wi-Fi 下手机浏览器打开即可「添加到主屏幕」像独立 App 一样使用，并支持可选局域网访问口令（PIN）与 QQ 音乐移动端 H5 唤起链接。

---

## 环境要求

- **操作系统**：Windows 10 / 11（因底层依赖 `qqmusic-mcp` 的 Windows DPAPI 会话加密）
- **浏览器**：已安装 Chrome 或 Edge（用于首次扫码登录 QQ 音乐）
- **运行工具**：`uv`（自动托管独立 Python 3.12 环境）与 `Node.js LTS`

如果尚未安装 `uv` 和 `Node.js`，打开 PowerShell 运行一条命令即可：

```powershell
winget install astral-sh.uv OpenJS.NodeJS.LTS
```
*(安装完成后重新打开终端或直接双击下方脚本即可。)*

---

## 快速上手（4 步运行）

> 每个人在**自己电脑上独立运行、登录自己的 QQ 音乐账号、保存自己的本地数据库**，彼此数据完全隔离。

### 第 1 步：获取项目代码
- **方式 A（无需装 Git）**：点击本仓库右上角绿色 **`Code` → `Download ZIP`**，解压到本地文件夹（例如 `D:\MusicBox`）。
- **方式 B（使用 Git）**：
  ```powershell
  git clone <你的仓库地址>
  cd <项目目录>
  ```

### 第 2 步：一键安装依赖与构建
双击运行 **`scripts\setup.bat`**。脚本会自动完成：
1. 通过 `uv` 安装 Python 3.12 与 `qqmusic-mcp`；
2. 创建后端独立虚拟环境并安装 FastAPI / SQLite 等依赖；
3. 安装前端依赖并打包生产界面到 `frontend\dist`。

### 第 3 步：扫码登录自己的 QQ 音乐
双击运行 **`scripts\login_qqmusic.bat`**，在弹出的 Chrome/Edge 窗口右上角用 **QQ 或微信扫码登录**。
- 登录成功后窗口会自动关闭；
- 登录态由 Windows DPAPI 加密保存在本机 `%LOCALAPPDATA%\QQMusicOrganizer\session.dpapi`，不以明文落盘，也不在项目目录内。

### 第 4 步：启动 MusicBox
- **仅本机电脑使用**：双击 **`scripts\start_backend.bat`**，浏览器打开 `http://127.0.0.1:8000`
- **电脑 + 手机同 Wi-Fi 使用**：双击 **`scripts\start_lan.bat`**（首次弹出防火墙提示请允许专用网络）

进入页面后推荐操作顺序：
1. 点击右上角 **「同步」**（只读拉取你的「我喜欢」与全部自建歌单）；
2. 进入 **「AI 与同步设置」** → 点击 **「免费补全年份/语种/流派（无需 AI）」**；
3. 回到 **「全部歌曲」** 筛选组合，点 **「＋ 创建智能歌单」** → 在「智能歌单」中同步回 QQ 音乐，打开 QQ 音乐原生客户端即可 AFK 连续播放！

---

## 手机端 PWA 使用方式

1. 电脑双击 **`scripts\start_lan.bat`** 启动局域网模式；
2. 建议在电脑端「AI 与同步设置 → 手机端 PWA 与局域网访问」中查看本机真实局域网地址（如 `http://192.168.x.x:8000`），按需设置 4 位以上局域网访问口令（本机 `127.0.0.1` 免密）；
3. 手机连接同一 Wi-Fi，用浏览器打开该地址：
   - **iPhone Safari**：底部「分享」→「添加到主屏幕」
   - **Android Chrome / Edge**：右上角菜单 →「添加到主屏幕 / 安装应用」
4. 电脑关闭后，已经同步到 QQ 音乐的智能歌单在手机 QQ 音乐客户端中仍可随时播放。

---

## 技术栈

| 模块 | 选型 |
| :--- | :--- |
| 前端 | React 19 + TypeScript + Vite + Tailwind CSS v4 + PWA |
| 后端 | Python 3.12（`uv` 管理）+ FastAPI + SQLAlchemy 2.0 |
| 数据库 | SQLite（WAL 模式） |
| QQ 音乐连接 | [`baoozak/qqmusic-mcp`](https://github.com/baoozak/qqmusic-mcp)（MCP `stdio` 协议） |
| AI 分类（可选） | 通用 OpenAI 兼容 Chat Completions 接口 + Windows DPAPI 密钥加密 |

---

## 隐私与安全说明

- `.gitignore` 已默认排除 `data/`（本地曲库与备份）、`.env`、`.venv/`、`node_modules/` 与构建产物，不会将个人歌单、听歌记录或 API Key 提交到 Git 仓库。
- QQ 音乐登录态由 `qqmusic-mcp` 通过 Windows DPAPI 加密存储于当前 Windows 用户目录；AI API Key 同样经 Windows DPAPI 加密后写入本地库，前端仅展示掩码。
- 所有写回操作均硬编码禁止触碰「我喜欢」（`directory_id=201`），仅对用户新建/确认的智能歌单执行探针校验与差异确认后的分批同步。

---

## 致谢与声明

- 核心 QQ 音乐账号同步与安全写探针能力基于开源项目 [`baoozak/qqmusic-mcp`](https://github.com/baoozak/qqmusic-mcp)（MIT License）。
- 移动端 H5 播放跳转链接格式参考腾讯官方开源仓库 [`tencentmusic/qqmusic-skills`](https://github.com/tencentmusic/qqmusic-skills)。
- 本项目为个人学习与私人曲库整理工具，开发过程借助 AI 辅助完成，与腾讯或 QQ 音乐官方无任何关联。非官方接口可能随上游改版而失效，请定期使用内置备份功能导出本地数据。

## License

[MIT](LICENSE)
