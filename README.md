# 🎮 Windows 实时游戏翻译器

一个基于 Python 的轻量级 Windows 游戏实时翻译助手。自动捕获游戏画面，使用本地 OCR 提取文字，通过翻译引擎（传统 API 或 LLM）翻译成中文，最终以半透明无边框的悬浮字幕形式显示在游戏画面底部。

## ✨ 核心特性

- **🖱️ 可视化窗口选择**：启动后弹出窗口选择器，列出所有可见窗口并附带实时预览缩略图，支持中日英等任意语言标题搜索，点击即可绑定——无需手输窗口名。
- **📋 交互式区域选取**：选完窗口后拖框框选对话文字所在区域，自动缓存到 `regions.json`，同一游戏下次启动自动加载，不用反复设置。
- **🔍 智能窗口捕获**：依次尝试 PrintWindow → BitBlt → 屏幕截图（mss）三种方式，适配各种游戏引擎（含 Direct3D/OpenGL/视觉小说）。
- **📝 本地高性能 OCR**：集成 PaddleOCR，全本地离线运算，支持日语/英语/中英/韩语。内置噪声过滤器，自动过滤 UI 碎片和低置信度误识别。
- **🌐 多翻译引擎抽象层**：支持 MyMemory、Google、DeepL、微软 Azure、Yandex、Papago 以及任何 OpenAI 兼容的 LLM（智谱、DeepSeek、Moonshot、Ollama 等）。引擎失败自动 fallback，无需手动切换。
- **⚡ 流式翻译 + 后台线程**：LLM 翻译结果逐字流式显示，翻译在独立后台线程运行，不阻塞界面。
- **🖥️ 游戏级悬浮 UI**：PyQt6 打造的无边框、半透明字幕条，鼠标点击穿透（不挡游戏操作），自适应文本长度，高对比度可读性。
- **📐 完美适配 DPI 缩放**：物理像素与逻辑像素自动转换，100%/125%/150%/200% 缩放都能精确定位。
- **⚙️ 全配置化**：所有设置通过 `.env` 文件管理，代码零硬编码。

## 📦 安装

确保已安装 Python 3.10+，建议在 Conda 等虚拟环境中运行：

```bash
pip install -r requirements.txt
```

复制配置模板并按需修改：

```bash
cp .env.example .env
```

> **注意**：本项目使用 `paddlepaddle==2.6.2` 和 `paddleocr==2.8.1` 以确保在 Windows 及各类新老 CPU 架构下的极高稳定性，请尽量不要随意升级这两个依赖。

## 🚀 使用方法

```bash
python main.py
```

启动后会依次弹出三个步骤：

1. **选择游戏窗口** — 在窗口列表中搜索并选中目标游戏，右侧实时预览画面确认
2. **选择对话区域** — 在游戏截图上用鼠标拖框框住对话文字（已缓存的游戏会自动跳过此步）
3. **开始翻译** — 字幕条贴附在游戏窗口底部，实时显示翻译结果

在终端按 `Ctrl + C` 退出程序。

## ⚙️ 配置说明

所有配置在 `.env` 文件中管理（参考 `.env.example`）：

### 代理

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `USE_PROXY` | 是否启用代理 | `false` |
| `PROXY_URL` | SOCKS5 代理地址 | `socks5://127.0.0.1:20808` |

> LLM 调用国内 API（智谱/DeepSeek/Moonshot 等）时会自动跳过代理。

### OCR

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `OCR_LANG` | 游戏语言：`japan` / `en` / `ch` / `korean` | `japan` |
| `OCR_MIN_CONFIDENCE` | 最低置信度（0-1），越高误识别越少 | `0.75` |
| `OCR_INTERVAL_MS` | 截图识别间隔（毫秒） | `1000` |

### 翻译引擎

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `TRANSLATOR_PROVIDER` | 主引擎 | `llm` |
| `TRANSLATOR_API_KEY` | 传统引擎的 API Key | 空 |
| `TRANSLATOR_FALLBACKS` | 备用引擎（逗号分隔） | `google,mymemory` |

可选引擎：`mymemory`（免费无 Key）、`google`（免费，可能被限流）、`deepl`、`microsoft`、`yandex`、`libre`、`papago`、`llm`。

### LLM 翻译

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `LLM_BASE_URL` | OpenAI 兼容 API 地址 | 智谱地址 |
| `LLM_API_KEY` | API 密钥 | 空 |
| `LLM_MODEL` | 模型名 | `glm-4-flash` |
| `LLM_TEMPERATURE` | 采样温度 | `0.3` |

兼容的 LLM 服务（改 `base_url` 和 `model` 即可）：

| 服务 | base_url | model 示例 |
|------|----------|-----------|
| 智谱 GLM | `https://open.bigmodel.cn/api/coding/paas/v4` | `glm-4-flash` |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` |
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` |
| Moonshot | `https://api.moonshot.cn/v1` | `moonshot-v1-8k` |
| Groq | `https://api.groq.com/openai/v1` | `llama-3.3-70b-versatile` |
| Ollama 本地 | `http://localhost:11434/v1` | `qwen2.5:7b` |
| LM Studio 本地 | `http://localhost:1234/v1` | 加载的模型名 |

### 字幕外观

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `OVERLAY_FONT_SIZE` | 字体大小 | `16` |
| `OVERLAY_BOTTOM_INSET` | 距游戏窗口底部边距（px） | `24` |
| `OVERLAY_MAX_HEIGHT` | 字幕条最大高度（px） | `280` |
| `OVERLAY_MIN_WIDTH` | 字幕条最小宽度（px） | `320` |

## 🛠️ 调试工具

运行区域调试器，可视化检查截图和 OCR 效果：

```bash
python crop_debugger.py
```

支持切换截图方式（PrintWindow / 屏幕截图）、拖框选取区域、实时 OCR 验证、切换识别语言。

## 📁 项目结构

```
├── main.py              # 主程序入口，启动流程和主循环
├── config.py            # 配置加载（从 .env 读取）
├── .env                 # 实际配置（不入版本控制）
├── .env.example         # 配置模板
├── capture.py           # 窗口捕获（PrintWindow/BitBlt/mss）
├── ocr.py               # OCR 识别 + 噪声过滤
├── translator.py        # 翻译引擎抽象层（多 provider + fallback）
├── overlay.py           # 悬浮字幕 UI（点击穿透/DPI 适配/自适应）
├── window_picker.py     # 可视化窗口选择器
├── region_selector.py   # 交互式对话区域选取（自动缓存）
├── crop_debugger.py     # 截图/OCR 调试工具
├── regions.json         # 各游戏的区域缓存（自动生成）
└── requirements.txt     # 依赖列表
```

## 🧰 技术栈

- **文字识别**：PaddleOCR
- **翻译引擎**：deep-translator + OpenAI Python SDK（LLM）
- **截图与窗口捕获**：win32gui / win32ui（PrintWindow/BitBlt）+ mss
- **图形界面**：PyQt6
- **图像处理**：OpenCV（cv2）、NumPy
- **配置管理**：python-dotenv
