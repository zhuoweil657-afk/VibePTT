# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "sherpa-onnx>=1.10.30",
#   "sounddevice>=0.5.0",
#   "numpy>=2.1.0",
#   "scipy>=1.14.0",
#   "keyboard>=0.13.5",
#   "pyperclip>=1.9.0",
#   "httpx>=0.27.0",
# ]
# ///
"""
VibePTT v2.2 — 专业麦克风 + 罗技无线鼠侧键 + Vibe Coding 零延迟全局语音引擎
针对性加固：
1. 单实例自动顶替锁 (.vibe_ptt.pid)：重复点 .vbs 或 .bat 自动优雅接管旧实例，彻底杜绝声卡 -9999 冲突报错
2. 三级音频流回退 (WASAPI -> DirectSound -> MME)：声卡被独占时自动降级不断连
3. 启动就绪胶囊提示：静默启动 (.vbs) 加载完毕立即在屏幕底部弹出 2 秒绿色就绪胶囊，告别“点了没反应”
4. 混合双保险鼠标侧键引擎 (WH_MOUSE_LL + GetAsyncKeyState)：
   • 普通窗口：底层吞掉 XBUTTON2“浏览器前进”防误翻页
   • 管理员窗口 (UIPI 隔离)：自动无缝回退硬件异步键态轮询，全桌面 100% 响应
"""

import argparse
import collections
import ctypes
from ctypes import wintypes
import json
import math
import os
import queue
import re
import subprocess
import threading
import time
import tkinter as tk
import urllib.request
import wave
from pathlib import Path

import httpx
import keyboard
import numpy as np
import pyperclip
import sherpa_onnx
import sounddevice as sd
from scipy.signal import resample_poly

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

BASE_DIR = Path(__file__).parent
MODEL_DIR = BASE_DIR / ".models" / "sense-voice-small"
LAST_WAV = BASE_DIR / "last_utterance.wav"
LAST_STATS = BASE_DIR / "last_stats.json"
HOTWORDS_FILE = BASE_DIR / "hotwords.json"
PID_FILE = BASE_DIR / ".vibe_ptt.pid"

MODEL_URLS = {
    "model.int8.onnx": [
        "https://www.modelscope.cn/models/pengzhendong/sherpa-onnx-sense-voice-zh-en-ja-ko-yue/resolve/master/model.int8.onnx",
        "https://hf-mirror.com/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/resolve/main/model.int8.onnx",
    ],
    "tokens.txt": [
        "https://www.modelscope.cn/models/pengzhendong/sherpa-onnx-sense-voice-zh-en-ja-ko-yue/resolve/master/tokens.txt",
        "https://hf-mirror.com/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/resolve/main/tokens.txt",
    ],
}

CODING_SYSTEM_PROMPT = """你是程序员专用的 Vibe Coding 中文语音输入重写器。
输入是语音识别出的口语，当前焦点窗口为：{window_title}。
规则：
1. 删除口头禅（呃、啊、那个、就是说）并执行用户的口头自我纠正（如“改成三百不对五百毫秒” -> “改成500毫秒”）。
2. 将同音误识的编程术语还原为标准拼写（如 Antigravity, Cursor, Claude, API, JSON, TypeScript）。
3. 严禁回答问题或解释！只输出整理后的用户原本想输入的文本本身。"""

PUNCT_ONLY_RE = re.compile(r"^[\s\.,!?;:，。！？；：、·…—\-]+$")

WH_MOUSE_LL = 14
WM_XBUTTONDOWN = 0x020B
WM_XBUTTONUP = 0x020C
WM_QUIT = 0x0012
VK_XBUTTON1 = 0x05
VK_XBUTTON2 = 0x06
LowLevelMouseProc = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t)


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wintypes.POINT),
        ("mouseData", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


def ensure_single_instance():
    """若已有旧的 vibe_ptt 实例在后台运行，自动终止旧进程并等待释放声卡句柄"""
    my_pid = os.getpid()
    killed_any = False
    if PID_FILE.exists():
        try:
            old_pid = int(PID_FILE.read_text(encoding="utf-8").strip())
            if old_pid != my_pid:
                res = subprocess.run(
                    ["taskkill", "/PID", str(old_pid), "/T", "/F"],
                    capture_output=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                if res.returncode == 0:
                    killed_any = True
        except Exception:
            pass
    try:
        PID_FILE.write_text(str(my_pid), encoding="utf-8")
    except Exception:
        pass
    if killed_any:
        time.sleep(0.35)


class MouseSideButtonHook:
    """
    混合双保险侧键检测器：
    1. WH_MOUSE_LL 底层钩子：拦截侧键按下并吞掉浏览器/IDE 默认的“前进/后退”翻页
    2. GetAsyncKeyState 轮询兜底：当焦点在管理员权限窗口 (UIPI 隔离钩子) 时依然 100% 触发
    """

    def __init__(self, target_btn: str, wake_event: threading.Event):
        is_x2 = target_btn.lower() == "x2"
        self.target_hiword = 0x0002 if is_x2 else 0x0001
        self.target_vk = VK_XBUTTON2 if is_x2 else VK_XBUTTON1
        self.other_vk = VK_XBUTTON1 if is_x2 else VK_XBUTTON2
        self.wake_event = wake_event
        self._hook_pressed = False
        self._async_pressed = False
        self._running = False
        self._hook_id = None
        self._thread_id = None
        self._hinted_other = False
        self._proc_ref = LowLevelMouseProc(self._mouse_proc)
        self._user32 = ctypes.windll.user32
        self._user32.SetWindowsHookExW.argtypes = [
            ctypes.c_int,
            LowLevelMouseProc,
            ctypes.c_void_p,
            ctypes.c_uint32,
        ]
        self._user32.SetWindowsHookExW.restype = ctypes.c_void_p
        self._user32.CallNextHookEx.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_size_t,
            ctypes.c_ssize_t,
        ]
        self._user32.CallNextHookEx.restype = ctypes.c_ssize_t
        self._user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
        self._user32.UnhookWindowsHookEx.restype = ctypes.c_int

    @property
    def pressed(self) -> bool:
        return self._hook_pressed or self._async_pressed

    def _mouse_proc(self, nCode: int, wParam: int, lParam: int) -> int:
        if nCode >= 0 and (wParam == WM_XBUTTONDOWN or wParam == WM_XBUTTONUP):
            info = ctypes.cast(lParam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
            hiword = (info.mouseData >> 16) & 0xFFFF
            if hiword == self.target_hiword:
                if wParam == WM_XBUTTONDOWN:
                    if not self.pressed:
                        self._hook_pressed = True
                        self.wake_event.set()
                    else:
                        self._hook_pressed = True
                else:
                    self._hook_pressed = False
                return 1  # 吞掉默认的前进/后退翻页
            elif wParam == WM_XBUTTONDOWN and not self._hinted_other:
                self._hinted_other = True
                print("  💡 [侧键提示] 检测到你刚按了另一颗侧键(下侧后退键)，当前绑定的是靠上前侧键。")
        return self._user32.CallNextHookEx(self._hook_id, nCode, wParam, lParam)

    def start(self) -> bool:
        self._running = True
        ready = threading.Event()

        def _pump():
            self._thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
            self._hook_id = self._user32.SetWindowsHookExW(WH_MOUSE_LL, self._proc_ref, None, 0)
            ready.set()
            if not self._hook_id:
                return
            msg = wintypes.MSG()
            while self._user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                self._user32.TranslateMessage(ctypes.byref(msg))
                self._user32.DispatchMessageW(ctypes.byref(msg))
            self._user32.UnhookWindowsHookEx(self._hook_id)
            self._hook_id = None

        def _async_poller():
            # 15ms 硬件键态兜底：穿透管理员权限焦点窗口 (UIPI)
            while self._running:
                down = bool(self._user32.GetAsyncKeyState(self.target_vk) & 0x8000)
                if down and not self.pressed:
                    self._async_pressed = True
                    self.wake_event.set()
                elif not down and self._async_pressed:
                    self._async_pressed = False
                time.sleep(0.015)

        threading.Thread(target=_pump, daemon=True).start()
        threading.Thread(target=_async_poller, daemon=True).start()
        ready.wait(timeout=2.0)
        return True

    def stop(self):
        self._running = False
        if self._thread_id:
            self._user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)


class PillHUD:
    """底部无焦点鼠标穿透悬浮胶囊"""

    def __init__(self):
        self.q: queue.Queue = queue.Queue()
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.92)
        self.bg = "#141619"
        self.root.configure(bg=self.bg)

        self.width = 340
        self.height = 42
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = (sw - self.width) // 2
        y = sh - self.height - 68
        self.root.geometry(f"{self.width}x{self.height}+{x}+{y}")

        self.canvas = tk.Canvas(
            self.root,
            width=self.width,
            height=self.height,
            bg=self.bg,
            highlightthickness=1,
            highlightbackground="#333842",
        )
        self.canvas.pack(fill="both", expand=True)
        self.dot = self.canvas.create_oval(14, 15, 26, 27, fill="#ff4d4f", outline="")
        self.label = self.canvas.create_text(
            36,
            21,
            anchor="w",
            text="聆听中...",
            fill="#f0f2f5",
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        self.bars = [
            self.canvas.create_rectangle(
                self.width - 68 + i * 9, 24, self.width - 63 + i * 9, 26, fill="#40a9ff", outline=""
            )
            for i in range(6)
        ]
        self._hide_timer = None
        self.root.after(40, self._apply_win32_exstyle)
        self.root.after(25, self._poll)

    def _apply_win32_exstyle(self):
        try:
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            GWL_EXSTYLE = -20
            WS_EX_LAYERED = 0x00080000
            WS_EX_TRANSPARENT = 0x00000020
            WS_EX_TOOLWINDOW = 0x00000080
            WS_EX_NOACTIVATE = 0x08000000
            style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            ctypes.windll.user32.SetWindowLongW(
                hwnd,
                GWL_EXSTYLE,
                style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
            )
        except Exception:
            pass

    def post(self, action: str, **kwargs):
        self.q.put((action, kwargs))

    def _poll(self):
        try:
            while True:
                action, kw = self.q.get_nowait()
                if action == "show":
                    if self._hide_timer:
                        self.root.after_cancel(self._hide_timer)
                        self._hide_timer = None
                    self.canvas.itemconfig(self.dot, fill=kw.get("color", "#ff4d4f"))
                    self.canvas.itemconfig(self.label, text=kw.get("text", "聆听中..."))
                    self.root.deiconify()
                    self.root.lift()
                elif action == "level":
                    db = kw.get("db", -60.0)
                    norm = max(0.05, min(1.0, (db + 52.0) / 42.0))
                    weights = [0.5, 0.8, 1.0, 0.9, 0.7, 0.45]
                    for i, bar in enumerate(self.bars):
                        h = max(3, int(22 * norm * weights[i]))
                        x0 = self.width - 68 + i * 9
                        self.canvas.coords(bar, x0, 21 - h // 2, x0 + 5, 21 + h // 2 + 1)
                elif action == "flash":
                    self.canvas.itemconfig(self.dot, fill=kw.get("color", "#52c41a"))
                    self.canvas.itemconfig(self.label, text=kw.get("text", "已上屏"))
                    for i, bar in enumerate(self.bars):
                        x0 = self.width - 68 + i * 9
                        self.canvas.coords(bar, x0, 20, x0 + 5, 22)
                    self.root.deiconify()
                    self.root.lift()
                    if self._hide_timer:
                        self.root.after_cancel(self._hide_timer)
                    self._hide_timer = self.root.after(kw.get("ms", 550), self.root.withdraw)
                elif action == "hide":
                    self.root.withdraw()
                elif action == "quit":
                    self.root.quit()
                    return
        except queue.Empty:
            pass
        self.root.after(25, self._poll)

    def mainloop(self):
        self.root.mainloop()


class HotwordReplacer:
    def __init__(self, path: Path):
        self.path = path
        self.mtime = 0.0
        self.rules: list[tuple[re.Pattern, str]] = []

    def apply(self, text: str) -> str:
        try:
            if self.path.exists():
                m = self.path.stat().st_mtime
                if m != self.mtime:
                    data = json.loads(self.path.read_text(encoding="utf-8"))
                    self.rules = [(re.compile(k, re.IGNORECASE), v) for k, v in data.items()]
                    self.mtime = m
        except Exception:
            pass
        for pat, repl in self.rules:
            text = pat.sub(repl, text)
        return text


def ensure_model() -> tuple[Path, Path]:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for fname, urls in MODEL_URLS.items():
        target = MODEL_DIR / fname
        if target.exists() and target.stat().st_size > 1024:
            continue
        print(f"[模型初始化] 正在下载 {fname}...")
        for url in urls:
            try:
                tmp = target.with_suffix(".part")
                req = urllib.request.Request(url, headers={"User-Agent": "VibePTT/2.2"})
                with urllib.request.urlopen(req, timeout=30) as resp, open(tmp, "wb") as f:
                    while chunk := resp.read(1024 * 256):
                        f.write(chunk)
                tmp.replace(target)
                break
            except Exception as e:
                print(f"  镜像切换 ({e})...")
        else:
            raise RuntimeError(f"无法下载 {fname}")
    return MODEL_DIR / "model.int8.onnx", MODEL_DIR / "tokens.txt"


def open_resilient_input_stream(device_arg: int | None, callback):
    """按 WASAPI -> DirectSound -> 系统默认 三级回退安全打开录音流，永不因独占冲突崩溃"""
    candidates: list[int | None] = []
    if device_arg is not None:
        candidates.append(device_arg)
    else:
        try:
            default_name = sd.query_devices(kind="input")["name"]
            devices = sd.query_devices()
            hostapis = sd.query_hostapis()
            for api_keyword in ("WASAPI", "DirectSound", "MME"):
                api_idx = next((i for i, h in enumerate(hostapis) if api_keyword in h["name"]), None)
                if api_idx is None:
                    continue
                for i, d in enumerate(devices):
                    if d["hostapi"] == api_idx and d["max_input_channels"] > 0:
                        if default_name in d["name"] or d["name"] in default_name:
                            candidates.append(i)
                for i, d in enumerate(devices):
                    if (
                        d["hostapi"] == api_idx
                        and d["max_input_channels"] > 0
                        and "realtek" not in d["name"].lower()
                        and i not in candidates
                    ):
                        candidates.append(i)
        except Exception:
            pass
        candidates.append(None)

    last_err = None
    for dev_idx in candidates:
        try:
            info = sd.query_devices(dev_idx, "input")
            sr = int(info["default_samplerate"])
            ch = min(int(info["max_input_channels"]), 2)
            block_frames = int(sr * 40 / 1000)
            stream = sd.InputStream(
                samplerate=sr,
                channels=ch,
                dtype="float32",
                blocksize=block_frames,
                device=dev_idx,
                callback=callback,
            )
            stream.start()
            return stream, dev_idx, info, sr, ch
        except Exception as e:
            last_err = e
            continue
    raise RuntimeError(f"所有录音通道均无法打开，请检查麦克风连接: {last_err}")


def get_active_window_title() -> str:
    hwnd = ctypes.windll.user32.GetForegroundWindow()
    length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return "Unknown"
    buf = ctypes.create_unicode_buffer(length + 1)
    ctypes.windll.user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def process_and_analyze_audio(
    chunks: list[np.ndarray], src_sr: int, save_debug: bool = False
) -> tuple[np.ndarray, dict]:
    raw = np.concatenate(chunks, axis=0)
    eps = 1e-10
    lr_diff_db = 0.0
    channel_mode = "mono"

    if raw.ndim == 2 and raw.shape[1] >= 2:
        l_rms = float(20 * np.log10(np.sqrt(np.mean(raw[:, 0] ** 2)) + eps))
        r_rms = float(20 * np.log10(np.sqrt(np.mean(raw[:, 1] ** 2)) + eps))
        lr_diff_db = round(abs(l_rms - r_rms), 1)
        if l_rms - r_rms > 12:
            mono = raw[:, 0]
            channel_mode = "left_only"
        elif r_rms - l_rms > 12:
            mono = raw[:, 1]
            channel_mode = "right_only"
        else:
            mono = np.mean(raw[:, :2], axis=1)
            channel_mode = "stereo_merged"
    else:
        mono = raw.reshape(-1)

    active_peak_db = float(20 * np.log10(np.max(np.abs(mono)) + eps))
    active_rms_db = float(20 * np.log10(np.sqrt(np.mean(mono**2)) + eps))
    clip_pct = float(np.mean(np.abs(mono) >= 0.99) * 100)
    zero_pct = float(np.mean(np.abs(mono) < 1e-7) * 100)

    if save_debug:
        try:
            pcm16 = np.clip(mono * 32767, -32768, 32767).astype(np.int16)
            with wave.open(str(LAST_WAV), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(src_sr)
                wf.writeframes(pcm16.tobytes())
        except Exception:
            pass

    mono = mono - np.mean(mono)
    peak = float(np.max(np.abs(mono)))
    gain_applied_db = 0.0
    if 0.02 < peak < 0.5:
        scale = min(10.0, 0.707 / peak)
        mono = mono * scale
        gain_applied_db = round(20 * np.log10(scale), 1)

    if src_sr != 16000:
        g = math.gcd(src_sr, 16000)
        mono = resample_poly(mono, 16000 // g, src_sr // g).astype(np.float32)

    stats = {
        "duration_s": round(len(mono) / 16000, 2),
        "samplerate": src_sr,
        "peak_dbfs": round(active_peak_db, 1),
        "rms_dbfs": round(active_rms_db, 1),
        "clip_pct": round(clip_pct, 2),
        "active_zero_pct": round(zero_pct, 1),
        "lr_diff_db": lr_diff_db,
        "channel_mode": channel_mode,
        "soft_gain_db": gain_applied_db,
    }
    return mono.astype(np.float32), stats


def llm_rewrite(text: str, window_title: str) -> str:
    api_key = (
        os.environ.get("VIBE_LLM_API_KEY")
        or os.environ.get("DEEPSEEK_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
    )
    if not api_key:
        return text
    base_url = os.environ.get(
        "VIBE_LLM_BASE_URL",
        "https://api.deepseek.com/v1" if os.environ.get("DEEPSEEK_API_KEY") else "https://api.openai.com/v1",
    )
    model = os.environ.get("VIBE_LLM_MODEL", "deepseek-chat" if "deepseek" in base_url else "gpt-4o-mini")
    try:
        resp = httpx.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": model,
                "temperature": 0.1,
                "messages": [
                    {"role": "system", "content": CODING_SYSTEM_PROMPT.format(window_title=window_title)},
                    {"role": "user", "content": text},
                ],
            },
            timeout=4.0,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        print(f"  [LLM 润色跳过: {e}]")
        return text


def atomic_paste(text: str):
    if not text:
        return
    try:
        backup = pyperclip.paste()
    except Exception:
        backup = None

    pyperclip.copy(text)
    time.sleep(0.03)
    keyboard.send("ctrl+v")

    if backup is not None:
        def _restore():
            time.sleep(0.16)
            try:
                pyperclip.copy(backup)
            except Exception:
                pass
        threading.Thread(target=_restore, daemon=True).start()


def engine_worker(args, recognizer, hud: PillHUD | None):
    hotwords = HotwordReplacer(HOTWORDS_FILE)
    preroll = collections.deque(maxlen=9)
    active_chunks: list[np.ndarray] = []
    recording = False
    lock = threading.Lock()
    last_hud_ts = 0.0

    def audio_callback(indata, frames, time_info, status):
        nonlocal last_hud_ts
        chunk = indata.copy()
        with lock:
            is_rec = recording
            if is_rec:
                active_chunks.append(chunk)
            else:
                preroll.append(chunk)
        if is_rec and hud is not None:
            now = time.perf_counter()
            if now - last_hud_ts > 0.05:
                last_hud_ts = now
                peak = float(np.max(np.abs(chunk))) + 1e-10
                hud.post("level", db=20 * math.log10(peak))

    stream, target_dev, dev_info, sr, ch = open_resilient_input_stream(args.device, audio_callback)
    host_name = sd.query_hostapis(dev_info["hostapi"])["name"]

    wake_event = threading.Event()
    kb_hook = keyboard.on_press_key(args.hotkey, lambda _: wake_event.set())

    mouse_hook: MouseSideButtonHook | None = None
    if args.mouse_btn.lower() in ("x1", "x2"):
        mouse_hook = MouseSideButtonHook(args.mouse_btn, wake_event)
        mouse_ok = mouse_hook.start()
    else:
        mouse_ok = False

    llm_enabled = bool(
        os.environ.get("VIBE_LLM_API_KEY")
        or os.environ.get("DEEPSEEK_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
    )
    key_upper = args.hotkey.upper()
    mouse_desc = (
        "无线鼠标左侧靠上键 (XBUTTON2)"
        if args.mouse_btn.lower() == "x2"
        else "无线鼠标左侧靠下键 (XBUTTON1)"
    )
    print("\n" + "=" * 70)
    print(f"🎙️  录音通道: [{target_dev}] {dev_info['name']} ({host_name} {sr}Hz {ch}ch)")
    if mouse_ok:
        print(f"🖱️  鼠标触发: 按住【{mouse_desc}】说话 -> 松开立即识别上屏")
    print(f"⌨️  键盘触发: 按住 [{key_upper}] 说话松手上屏 | 轻敲 [{key_upper}] 免提锁死长录 (Esc 取消)")
    print(f"📖  热词词典: {HOTWORDS_FILE.name} (实时热加载) | LLM 重写: {'开启' if llm_enabled else '关闭'}")
    print("=" * 70 + "\n")

    # 启动成功在屏幕底部弹出 2.2s 绿色胶囊，确保静默启动 (.vbs) 也有明确反馈
    if hud:
        hud.post("flash", color="#52c41a", text=f"🟢 语音引擎已就绪 · 按住侧键或 {key_upper} 说话", ms=2200)

    try:
        while True:
            wake_event.wait()
            wake_event.clear()

            by_mouse = bool(mouse_hook and mouse_hook.pressed)
            by_kb = keyboard.is_pressed(args.hotkey)
            if not by_mouse and not by_kb:
                continue

            with lock:
                active_chunks = list(preroll)
                recording = True
            t_press = time.perf_counter()
            win_title = get_active_window_title()
            canceled = False

            if by_mouse:
                if hud:
                    hud.post("show", color="#ff4d4f", text="侧键聆听中... (松手即上屏)")
                while mouse_hook.pressed:
                    if keyboard.is_pressed("esc"):
                        canceled = True
                        break
                    if time.perf_counter() - t_press > 120:
                        break
                    time.sleep(0.012)

                hold_dur = time.perf_counter() - t_press
                if not canceled and hold_dur < 0.18:
                    with lock:
                        recording = False
                        active_chunks = []
                    if hud:
                        hud.post("hide")
                    continue
            else:
                if hud:
                    hud.post("show", color="#ff4d4f", text=f"聆听中... (松开{key_upper}上屏)")
                while keyboard.is_pressed(args.hotkey):
                    if keyboard.is_pressed("esc"):
                        canceled = True
                        break
                    time.sleep(0.015)

                hold_dur = time.perf_counter() - t_press
                if not canceled and hold_dur < 0.24:
                    if hud:
                        hud.post("show", color="#fa8c16", text=f"免提长录 (按{key_upper}/侧键完成 · Esc取消)")
                    print(f"🟠 [免提锁死模式] 正在录音... 再按 {key_upper} 或鼠标侧键结束，Esc 取消", end="\r", flush=True)
                    time.sleep(0.12)
                    while True:
                        if keyboard.is_pressed("esc"):
                            canceled = True
                            while keyboard.is_pressed("esc"):
                                time.sleep(0.02)
                            break
                        if keyboard.is_pressed(args.hotkey):
                            while keyboard.is_pressed(args.hotkey):
                                time.sleep(0.02)
                            break
                        if mouse_hook and mouse_hook.pressed:
                            while mouse_hook.pressed:
                                time.sleep(0.02)
                            break
                        time.sleep(0.02)

            if canceled:
                with lock:
                    recording = False
                    active_chunks = []
                if hud:
                    hud.post("flash", color="#8c8c8c", text="已取消录音", ms=450)
                print("⚪ 已取消本次录音" + " " * 35)
                continue

            time.sleep(0.14)
            with lock:
                recording = False
                captured = active_chunks
                active_chunks = []

            if not captured:
                if hud:
                    hud.post("hide")
                continue

            t_asr = time.perf_counter()
            samples_16k, stats = process_and_analyze_audio(captured, sr, save_debug=args.debug)

            if stats["peak_dbfs"] < -34.0:
                if hud:
                    hud.post("flash", color="#8c8c8c", text="未检测到人声", ms=450)
                print(f"⚪ 忽略空按/底噪 (Peak {stats['peak_dbfs']}dBFS)")
                continue

            if hud:
                hud.post("show", color="#1890ff", text="极速识别中...")

            s = recognizer.create_stream()
            s.accept_waveform(16000, samples_16k)
            recognizer.decode_stream(s)
            raw_text = s.result.text.strip()
            asr_ms = round((time.perf_counter() - t_asr) * 1000, 1)

            if not raw_text or PUNCT_ONLY_RE.match(raw_text):
                if hud:
                    hud.post("flash", color="#8c8c8c", text="未检测到有效语句", ms=450)
                continue

            text_after_hotwords = hotwords.apply(raw_text)
            final_text = llm_rewrite(text_after_hotwords, win_title) if llm_enabled else text_after_hotwords

            trigger_src = "mouse_side" if by_mouse else args.hotkey
            stats.update(
                {
                    "trigger": trigger_src,
                    "asr_ms": asr_ms,
                    "raw_text": raw_text,
                    "final_text": final_text,
                    "timestamp": time.strftime("%H:%M:%S"),
                }
            )
            if args.debug:
                LAST_STATS.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")

            atomic_paste(final_text)
            if hud:
                hud.post("flash", color="#52c41a", text=f"✓ {asr_ms:.0f}ms 已上屏", ms=550)

            src_icon = "🖱️" if by_mouse else "⌨️"
            print(
                f"📊 {src_icon} {stats['duration_s']}s ({stats['channel_mode']}) | Peak {stats['peak_dbfs']}dBFS | "
                f"RMS {stats['rms_dbfs']}dBFS | 有效轨零帧 {stats['active_zero_pct']}% | 增益 +{stats['soft_gain_db']}dB"
            )
            print(f"✅ [{asr_ms:.0f}ms] {final_text}\n")

    except KeyboardInterrupt:
        pass
    finally:
        keyboard.unhook(kb_hook)
        if mouse_hook:
            mouse_hook.stop()
        stream.stop()
        stream.close()
        if hud:
            hud.post("quit")


def main():
    parser = argparse.ArgumentParser(description="VibePTT v2.2 全局低延迟语音引擎")
    parser.add_argument("--hotkey", default="f8", help="键盘热键 (默认: f8)")
    parser.add_argument(
        "--mouse-btn",
        default="x2",
        choices=["x2", "x1", "none"],
        help="鼠标侧键绑定: x2=左侧靠上前侧键(默认), x1=左侧靠下后侧键, none=禁用",
    )
    parser.add_argument("--device", type=int, default=None, help="指定输入设备编号")
    parser.add_argument("--threads", type=int, default=6, help="CPU 推理线程数")
    parser.add_argument("--lang", default="auto", help="语种: auto 或 zh")
    parser.add_argument("--no-hud", action="store_true", help="禁用桌面底部悬浮胶囊")
    parser.add_argument("--debug", action="store_true", help="保存最近一次录音与声学指标用于排障")
    parser.add_argument("--download-only", action="store_true", help="仅预下载并校验模型后退出")
    args = parser.parse_args()

    if not args.download_only:
        ensure_single_instance()

    model_path, tokens_path = ensure_model()
    lang_param = "" if args.lang == "auto" else args.lang
    recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=str(model_path),
        tokens=str(tokens_path),
        num_threads=args.threads,
        language=lang_param,
        use_itn=True,
        debug=False,
    )
    if args.download_only:
        print("✅ VibePTT v2.2 模型校验与推理器初始化成功！")
        return

    if args.no_hud:
        engine_worker(args, recognizer, None)
    else:
        hud = PillHUD()
        t = threading.Thread(target=engine_worker, args=(args, recognizer, hud), daemon=True)
        t.start()
        try:
            hud.mainloop()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
