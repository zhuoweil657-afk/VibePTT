# VibePTT

**[简体中文](#简体中文说明) | [English](#english-documentation)**

> Zero-latency, GPU-free, Windows-native Push-to-Talk voice engine built specifically for **Vibe Coding**, **pro/wireless microphones**, and **5-button mice**.  
> 专为 **Vibe Coding**、**专业声卡/无线领夹麦** 与 **侧键鼠标** 打造的 Windows 原生零延迟本地语音输入引擎（纯 CPU `<80ms`，无需独立显卡，断网可用）。

---

<a id="简体中文说明"></a>

## 简体中文说明

### 为什么做这个工具？

在 Windows 上用语音跟 AI 编程助手（Cursor、Claude Code、Antigravity、VS Code 等）对话时，传统输入法和系统自带 `Win+H` 往往体验糟糕——哪怕你用的是上千元的专业麦克风或无线领夹麦：
1. **立体声单边死轨陷阱**：无线麦接收器（如 DJI Mic / 罗德 / 猛玛）在立体声分轨模式下，或双通道 XLR 专业声卡只插 `Input 1` 时，另一声道为 `100%` 数字零值，导致普通语音软件要么只读空轨完全无声，要么双声道混音平白损失 `6dB` 信噪比。
2. **系统降噪门吞字**：Windows 默认开启的“音频增强”（Intel SST / Realtek AI 降噪）会暴力截断句首与句尾轻辅音。
3. **跨语种代码词翻车**：纯中文输入法遇到中英混杂（Code-Switching）极易把英文技术术语识别成同音汉字。

**VibePTT** 在底层一次性解决了这些问题：
- **纯 CPU 毫秒级本地推理**：基于 `sherpa-onnx` 运行阿里 `SenseVoiceSmall`（INT8 量化），无需独显，5 秒语音纯 CPU 推理仅需 `~75ms`，原生精通中英混合与自动标点（ITN）。
- **专业音频信号链自愈**：自动检测双声道电平差（`>12dB` 自动剥离死寂声道提取有效单轨）、`360ms` 环形预录缓冲防吞首字、工位悄悄话低音量软增益归一化（`-3 dBFS`）。
- **鼠标侧键按住说 + 防误翻页**：默认支持按住**鼠标左侧靠上前侧键（`XBUTTON2`）**说话、松手即上屏；底层 `WH_MOUSE_LL` 自动吞掉“浏览器/编辑器前进”翻页事件，并通过 `GetAsyncKeyState` 双保险穿透管理员权限窗口（UIPI）。
- **键盘双模热键（`F8`）**：按住说话松手上屏；**轻敲一下（`<0.24s`）自动进入免提长录锁死模式**，解放双手畅聊架构，再按一次完成上屏（`Esc` 随时取消）。
- **无焦点穿透悬浮胶囊 HUD + 无损剪贴板**：屏幕底部实时显示声波跳动，鼠标点击穿透、绝不抢输入框焦点；上屏后 `160ms` 自动还原你原本复制的代码片段。
- **热词实时热加载 + 可选 LLM 口语重写**：支持 `hotwords.json` 保存即生效，亦可通过环境变量接入兼容 OpenAI 接口的模型自动去除口头禅与口误自我纠正。

---

### 系统与硬件要求

- **操作系统**：Windows 10 / Windows 11（64 位）
- **处理器 / 显卡**：任意近 6–7 年主流 x86_64 CPU（Intel / AMD 均可），**无需独立显卡**，内存占用约 `300MB`
- **麦克风**：任意麦克风（无线领夹麦、XLR 独立声卡、USB 电容麦、耳机麦、笔记本内置麦均可，自动映射 WASAPI 原生低延迟通道）
- **鼠标 / 键盘**：任意标准五键鼠标（罗技、雷蛇、VGN/ATK、卓威等均遵循统一 HID `XBUTTON2` 标准）；无侧键设备可直接使用键盘 `F8` 或自定义热键

---

### 快速开始

#### 1. 一键启动（零环境配置）
- **带实时日志窗口启动（首次推荐）**：双击 `启动语音引擎.bat`
  - 若电脑未安装 `uv` 或 Python，脚本会自动安装 `astral-sh/uv` 并拉取隔离运行环境。
  - 首次运行会自动从国内魔搭（ModelScope）/ HuggingFace 镜像下载约 `239MB` 本地模型至 `.models/` 目录，之后每次启动均为毫秒级离线加载。
- **日常无窗口后台静默运行**：双击 `后台静默启动.vbs`
  - 无黑框常驻后台，加载完毕后屏幕底部会弹出绿色 `🟢 语音引擎已就绪` 胶囊提示（将该 `.vbs` 快捷方式放入 `Win+R` -> `shell:startup` 即可开机自启）。
- **停止后台引擎**：双击 `关闭后台引擎.bat`
- **麦克风底层信号体检**：双击 `麦克风体检.bat`（检测蓝牙窄带降级、声道偏置、爆音削波与系统降噪截断，并一键打开经典 `mmsys.cpl` 录音面板）。

#### 2. 日常操作手势
1. 鼠标点进任意输入框（IDE 对话框、终端、浏览器、微信等）。
2. **鼠标触发（推荐）**：大拇指**按住鼠标左侧靠上那颗侧键**说话 -> **松手即刻上屏**（`<180ms` 握鼠标误碰会自动忽略，不会误触发）。
3. **键盘短句模式**：**按住 `F8`** 说话 -> **松手即刻上屏**。
4. **键盘免提长录模式**：**轻敲一下 `F8`（立即松手）** -> 胶囊变橙色进入持续录音 -> 说完后**再按一下 `F8`（或点一下鼠标侧键）**上屏；中途想放弃直接按 **`Esc` 取消**。

---

### 进阶配置

#### 命令行参数
可在 `启动语音引擎.bat` 或终端中通过 `uv run vibe_ptt.py [参数]` 自定义：

| 参数 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `--hotkey` | `f8` | 键盘触发热键（如 `"right alt"`、`f9` 等） |
| `--mouse-btn` | `x2` | 鼠标侧键：`x2`（左侧靠上前侧键）、`x1`（左侧靠下后侧键）、`none`（禁用鼠标触发） |
| `--lang` | `auto` | 识别语种：`auto`（中英代码混合推荐）或 `zh`（锁定纯中文） |
| `--device` | 自动 | 手动指定录音设备索引号（可通过 `uv run mic_doctor.py --list` 查看） |
| `--threads` | `6` | 本地 ONNX CPU 推理线程数 |
| `--no-hud` | 关闭 | 禁用屏幕底部悬浮声波胶囊 |
| `--debug` | 关闭 | 排障模式：将最近一次录音保存为 `last_utterance.wav` 与 `last_stats.json` |

#### 自定义专有名词热词表（`hotwords.json`）
直接编辑项目目录下的 `hotwords.json`（键为大小写不敏感的正则表达式，值为目标替换词），**保存后无需重启立即生效**：
```json
{
  "anttic\\s*gravity": "Antigravity",
  "anti[-\\s]*gravity": "Antigravity",
  "vibe\\s*coding": "Vibe Coding"
}
```

#### 开启可选的 LLM 智能口语重写层
若希望说话时自动删掉“呃、那个”等口头禅并自动执行口误纠正（如说出 *“改成三百不对五百毫秒”* 直接输出 `改成500毫秒`），只需在启动前设置环境变量（支持 DeepSeek、OpenAI 或任意兼容接口）：
```powershell
$env:DEEPSEEK_API_KEY = "sk-your-api-key"
# 或自定义任意 OpenAI 兼容端点：
# $env:VIBE_LLM_API_KEY = "sk-..."
# $env:VIBE_LLM_BASE_URL = "https://api.siliconflow.cn/v1"
# $env:VIBE_LLM_MODEL = "Qwen/Qwen2.5-7B-Instruct"
uv run vibe_ptt.py
```

---

### ⚠️ 注意事项与硬件避坑指南（必读）

1. **无线领夹麦严禁走蓝牙直连电脑**
   使用大疆 DJI Mic、猛玛、罗德等无线麦时，**必须将接收器（RX）通过 USB-C 插在电脑上**，切勿让发射器（TX）通过蓝牙 `Hands-Free` 模式直连 Windows！蓝牙通话协议会将采样率强制锁死在 `8kHz / 16kHz` 窄带，削平所有英文代码词汇的高频清辅音（`s`、`t`、`c`、`sh`）并导致严重吞首字。同时建议在接收器机身上将声道模式从立体声（`S`）切换为**单声道（`M`）**。
2. **关闭 Windows“音频增强”防切尾音**
   运行 `麦克风体检.bat` 打开经典声音控制面板 -> `录制` -> 双击你的麦克风 -> `高级` -> **取消勾选“启用音频增强（Enable Audio Enhancements）”**，避免 Intel 智音技术（SST）或 Realtek 降噪门吃掉轻声尾音。
3. **近讲低增益物理摆位（工位悄悄话秘诀）**
   语音识别不同于录歌：将麦克风置于嘴角侧前方 45 度、距离拉近至 `3–5cm`，调低硬件增益并用平时 30% 的气声说话，信噪比可提升 `14dB` 以上，键盘敲击声与房间混响几乎归零。
4. **鼠标侧键反向与管理员权限窗口（UIPI）**
   - 极少数鼠标固件将左侧上下两颗键反接：若按靠下的侧键才触发，启动参数加上 `--mouse-btn x1` 即可；另请确认鼠标驱动软件（如 G HUB / Synapse）未将该侧键设为“禁用”。
   - 当焦点位于以**管理员身份运行**的终端或 IDE 时，本工具内置的异步键态轮询仍可正常触发录音；若你还希望在管理员窗口内同样拦截侧键的“页面前进”动作，右键“以管理员身份运行”启动脚本即可。
5. **笔记本 `Fn` 键提示**
   若使用键盘 `F8` 触发且笔记本默认开启了多媒体功能键优先，需按 `Fn + F8`（可在 BIOS 或品牌控制中心切换 `Fn Lock`，或用 `--hotkey` 改绑其他按键）。
6. **隐私与数据安全**
   未配置外部 LLM API Key 时，100% 音频采集与语音识别均在本机内存离线完成，无任何网络上传；默认不向磁盘写入任何语音 `.wav` 或文本日志。

---

<a id="english-documentation"></a>

## English Documentation

### Overview

**VibePTT** is a lightweight, zero-latency, Windows-native Push-to-Talk voice dictation engine engineered for **Vibe Coding** with AI coding agents (Cursor, Claude Code, Antigravity, VS Code, Windsurf).

Standard OS voice typing (`Win+H`) and legacy IMEs often perform poorly even on studio-grade microphones due to Windows DSP noise gates, stereo single-channel silence on pro interfaces, and poor Chinese-English code-switching. VibePTT fixes the entire signal chain end-to-end:

- **Sub-80ms Pure CPU Local Inference**: Powered by `sherpa-onnx` running `SenseVoiceSmall` (INT8 ONNX). Transcribes 5 seconds of speech in `~75ms` on a standard laptop CPU—**no discrete GPU required**, 100% offline-capable, with native Mandarin + English code-switching and automatic punctuation (ITN).
- **Pro-Audio & Wireless Mic Signal Rescue**:
  - **Auto Single-Channel Extraction**: Detects `>12 dB` L/R imbalance (common on 2-channel XLR interfaces using `Input 1` or wireless mic receivers in Stereo Split mode) and isolates the active channel instead of suffering a `-6 dB` stereo downmix penalty or reading a dead channel.
  - **360ms Pre-Roll Ring Buffer + Soft Normalization**: Prevents first-syllable clipping and linearly normalizes quiet office-whisper speech to `-3 dBFS` without aggressive noise-gate chopping.
- **Mouse Thumb-Button Push-to-Talk (`XBUTTON2`)**:
  - Hold the **upper-left mouse thumb button** to talk, release to paste instantly.
  - Low-level `WH_MOUSE_LL` hook suppresses unintended "Browser/IDE Forward" navigation, paired with a `GetAsyncKeyState` fallback to pierce Windows UIPI (Elevated/Admin windows).
- **Dual-Mode Keyboard Hotkey (`F8`)**: Hold `F8` to talk, or **quick-tap `F8` (`<0.24s`)** to lock into hands-free continuous dictation (`Esc` to cancel).
- **Click-Through Floating Pill HUD & Atomic Clipboard Paste**: Win32 `WS_EX_NOACTIVATE | WS_EX_TRANSPARENT` waveform capsule never steals window focus, and restores your previous clipboard contents `160ms` after pasting.
- **Live Hotwords & Optional LLM Rewrite**: Instant regex hotword replacement via `hotwords.json` (hot-reloaded on save) plus optional OpenAI-compatible LLM cleanup for verbal fillers and self-corrections.

---

### Requirements

- **OS**: Windows 10 / Windows 11 (64-bit)
- **CPU / GPU**: Any modern x86_64 CPU (`~300MB` RAM). **No discrete GPU needed.**
- **Microphone**: Any input device (Wireless lavalier RX via USB, XLR audio interfaces, USB condenser/dynamic mics, headsets, or built-in mic arrays).
- **Mouse / Keyboard**: Any standard 5-button mouse (`XBUTTON2` / `XBUTTON1` HID standard) and/or keyboard.

---

### Quick Start

1. **Interactive Console Mode (Recommended for first run)**: Double-click `启动语音引擎.bat` (or run `uv run vibe_ptt.py`).
   - Automatically installs `astral-sh/uv` if missing, provisions isolated dependencies, and downloads the `~239MB` INT8 model into `.models/` on first launch.
2. **Silent Background Mode**: Double-click `后台静默启动.vbs`.
   - Runs headless in the background; a green `🟢 Ready` pill flashes at the bottom of your screen once loaded. Drop a shortcut into `shell:startup` for auto-start on boot.
3. **Stop Background Engine**: Double-click `关闭后台引擎.bat` (automatically handled as well via single-instance PID replacement if relaunched).
4. **Hardware Signal Diagnostics**: Double-click `麦克风体检.bat` (or run `uv run mic_doctor.py`) to inspect WASAPI sample rates, L/R channel balance, clipping, and Windows DSP zero-frame gating.

---

### CLI Options & Customization

```powershell
uv run vibe_ptt.py --hotkey f8 --mouse-btn x2 --lang auto --threads 6
```

- `--hotkey`: Keyboard trigger key (default: `f8`; e.g., `"right alt"`, `f9`).
- `--mouse-btn`: Mouse side button binding — `x2` (upper/forward thumb button, default), `x1` (lower/back thumb button), or `none`.
- `--lang`: `auto` (recommended for mixed Chinese/English coding) or `zh`.
- `--device`: Explicit input device index (inspect via `uv run mic_doctor.py --list`).
- `--no-hud`: Disable the bottom floating waveform pill.
- `--debug`: Write the latest utterance to `last_utterance.wav` and `last_stats.json` for acoustic debugging (disabled by default for privacy).

**Custom Hotwords (`hotwords.json`)**: Edit `hotwords.json` with case-insensitive regex patterns; changes take effect immediately on the next utterance without restarting.

**Optional LLM Prompt Cleanup**: Set `DEEPSEEK_API_KEY`, `OPENAI_API_KEY`, or custom `VIBE_LLM_API_KEY` + `VIBE_LLM_BASE_URL` + `VIBE_LLM_MODEL` environment variables before launching to strip filler words and apply spoken self-corrections automatically.

---

### ⚠️ Important Notes & Troubleshooting

- **Never Connect Wireless Mics via Bluetooth Hands-Free**: Always plug the **USB-C Receiver (RX)** into your PC rather than pairing the Transmitter (TX) directly via Windows Bluetooth. Bluetooth HFP forces narrowband `8kHz / 16kHz` audio, destroying high-frequency sibilants essential for English code identifiers and clipping initial words. Switching your RX output mode from Stereo (`S`) to **Mono (`M`)** is also recommended.
- **Disable Windows "Audio Enhancements"**: Open `mmsys.cpl` -> `Recording` -> Microphone `Properties` -> `Advanced` -> Uncheck **Enable audio enhancements** to prevent Intel Smart Sound Technology (SST) or Realtek noise gates from chopping quiet word endings.
- **Close-Talk Placement**: Position the mic `3–5 cm` off-axis (45 degrees from the corner of your mouth) with lower hardware gain. Speaking softly at close range boosts vocal SNR by `>14 dB` while eliminating mechanical keyboard noise and room reverb.
- **Inverted Mouse Side Buttons & Elevated Windows (UIPI)**:
  - If your mouse firmware swaps the upper and lower thumb buttons, pass `--mouse-btn x1`. Ensure your mouse driver software hasn't disabled the button.
  - Recording works inside Administrator windows out of the box via async key-state polling; to also suppress "Browser/App Forward" inside elevated apps, run the launcher as Administrator.
- **Privacy**: Unless an external LLM API key is explicitly provided, 100% of audio capture and speech recognition runs locally in RAM with zero network telemetry and zero disk writes by default.

---

### License

MIT License
