<div align="center">
  <img src="assets/app_icon.png" width="128" height="128" alt="DownMeni Icon" />
  <h1>DownMeni</h1>
  <p><strong>治好了 DownKyi 的“间歇性罢工”，一个更稳、更省心的 B 站视频下载桌面工具 🎬✨</strong></p>
</div>

---

## 为什么做 DownMeni？

用过 DownKyi 的朋友大概都懂：它很好用，但**有时候真的挺不稳**——PCDN 节点卡成 PPT、大文件下到一半链接过期直接报错、外部 `aria2` 进程偶尔闹脾气……

所以干脆走 **路线 A** 自己撸了一套内核：**不依赖外部 `aria2`**，把解析、分片下载、CDN 选路、断点续传全掌控在自己手里，最后只留一个干净利落的 `ffmpeg` 做几秒钟无损混流。

## 核心亮点

- **🧠 智能 CDN 选路 & 动态降级**：自动识别并优先走 B 站官方 **UPOS 镜像节点**，避开不稳定的 PCDN/MCDN；哪个节点抽风就立刻降级、无缝切换备用节点。
- **🚀 原生多段 HTTP Range 下载器**：进程内异步并发分片，支持字节级 `.meta.json` 持久化断点续传，暂停/关机重启都能接着下。
- **🔄 链接过期自动重签**：大文件下到一半遇到 `403/410`，自动刷新播放地址并从上次断开的字节位置继续。
- **🛡️ WBI 签名 + 温柔限流**：自带请求节流和指数退避重试，尽量不触发 `-412` 风控。
- **🎥 高画质 & 无损混流**：支持单 P / 多 P / 番剧 `ep/ss` / `b23.tv` 短链，最高支持 4K / 8K / 杜比 / Hi-Res，调用 `ffmpeg -c copy` 无损封装为 `.mp4` / `.mkv` 或提取纯音频。
- **🖥️ 清爽深色 PySide6 GUI**：支持扫码登录 / Cookie 导入、多 P 批量勾选、实时显示当前 CDN 节点和下载速度，还能一键打包成单文件 `.exe`！

## 快速开始

### 1. 环境要求
- Python 3.12+
- 本地已安装 `ffmpeg`（已加入 `PATH`，或放在 `DownMeni.exe` 同目录）

### 2. 安装依赖并启动
```bash
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe main.py
```
或者直接双击根目录的 `run.bat` 🚀

### 3. 打包单文件 EXE
```bat
build_exe.bat
```
产物在 `dist\DownMeni.exe`（已内置自定义猫猫图标，并排除了 QtWebEngine 等冗余模块）。

## 运行测试
```bash
.venv\Scripts\python.exe -m pytest -v
```
包含 WBI 签名、链接解析、CDN 排序与失败降级、本地 Range 服务器分片下载 / 过期重签 / 暂停续传等测试用例。

---

<div align="center">
  <sub>Made with ❤️ · <strong>By Gemini</strong></sub>
</div>
