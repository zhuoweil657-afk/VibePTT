# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "sounddevice>=0.5.0",
#   "numpy>=2.1.0",
# ]
# ///
"""
WASAPI 底层麦克风信号链诊断器 (Mic Doctor)
直接绕过上层 UI，检查 ASR 引擎真正收到的原始 PCM 波形质量：
1. 识别蓝牙 Hands-Free (8kHz/16kHz 窄带座机音质陷阱)
2. 检测专业双通道声卡 (XLR Input 1 单边有声、Input 2 死寂导致的 -6dB 混音损耗)
3. 检测爆音削波 (Clipping)、底噪过高、或被 Intel SST / Realtek 降噪门限暴力截断 (绝对零值帧占比)
"""

import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import sounddevice as sd


def list_wasapi_inputs():
    hostapis = sd.query_hostapis()
    wasapi_idx = next(
        (i for i, h in enumerate(hostapis) if "WASAPI" in h["name"]), None
    )
    devices = sd.query_devices()

    print("\n=== [1] Windows WASAPI 录音端点底层扫描 ===")
    default_in = sd.default.device[0]
    wasapi_inputs = []

    for idx, dev in enumerate(devices):
        if dev["max_input_channels"] <= 0:
            continue
        if wasapi_idx is not None and dev["hostapi"] != wasapi_idx:
            continue

        is_def = "★ 默认" if idx == default_in else "      "
        sr = int(dev["default_samplerate"])
        ch = dev["max_input_channels"]
        name = dev["name"]
        flags = []
        if "hands-free" in name.lower() or sr <= 16000:
            flags.append("⚠️ 窄带/蓝牙HFP风险 (高频齿音丢失!)")
        if ch == 2 and any(
            k in name.lower()
            for k in ["usb", "focusrite", "steinberg", "motu", "audient", "ssl", "rode", "shure", "elgato", "dji"]
        ):
            flags.append("ℹ️ 双通道接口 (留意单边XLR声道衰减)")

        flag_str = "  " + " | ".join(flags) if flags else ""
        print(f"  [{idx:2d}] {is_def} | {sr:5d} Hz | {ch}ch | {name}{flag_str}")
        wasapi_inputs.append((idx, dev))

    return wasapi_inputs


def diagnose_recording(device_idx: int | None = None, seconds: float = 4.0):
    dev = sd.query_devices(device_idx, "input")
    sr = int(dev["default_samplerate"])
    ch = min(int(dev["max_input_channels"]), 2)

    print(f"\n=== [2] 4 秒原始 PCM 采样实测: {dev['name']} ({sr}Hz, {ch}ch) ===")
    print(">>> 现在请用平时 Vibe Coding 的音量说一句中英混杂的话（如：帮我把 refresh token 的 try catch 重构一下）...")

    audio = sd.rec(
        int(seconds * sr),
        samplerate=sr,
        channels=ch,
        dtype="float32",
        device=device_idx,
    )
    sd.wait()
    print(">>> 采样完成，正在分析信号链...\n")

    eps = 1e-10
    peak_db = 20 * np.log10(np.max(np.abs(audio)) + eps)
    rms_db = 20 * np.log10(np.sqrt(np.mean(audio**2)) + eps)
    clipped_ratio = float(np.mean(np.abs(audio) >= 0.99))
    digital_zero_ratio = float(np.mean(np.abs(audio) < 1e-6))

    print(f"  • 全局峰值电平 (Peak) : {peak_db:6.1f} dBFS  (理想区间: -12 ~ -3 dBFS)")
    print(f"  • 全局有效电平 (RMS)  : {rms_db:6.1f} dBFS  (理想区间: -26 ~ -14 dBFS)")
    print(f"  • 削波失真率 (Clip)   : {clipped_ratio * 100:5.2f}%")
    print(f"  • 绝对数字静音帧占比  : {digital_zero_ratio * 100:5.2f}%")

    if ch == 2:
        l_rms = 20 * np.log10(np.sqrt(np.mean(audio[:, 0] ** 2)) + eps)
        r_rms = 20 * np.log10(np.sqrt(np.mean(audio[:, 1] ** 2)) + eps)
        print(f"  • 双声道分轨 RMS      : 左(Ch1) = {l_rms:6.1f} dBFS | 右(Ch2) = {r_rms:6.1f} dBFS")
        if abs(l_rms - r_rms) > 15:
            print(
                "  🚨 [命中病灶] 典型 XLR 单边输入陷阱！左/右声道相差超过 15dB。\n"
                "     请在声音控制面板将该设备改为【1 通道, 24位, 48000Hz】，否则立体声混音会平白损失 6dB 信噪比！"
            )

    if sr <= 16000:
        print(
            "  🚨 [命中病灶] 当前设备工作在 <=16kHz 窄带模式！如果是无线麦/蓝牙麦，严禁走蓝牙 Hands-Free，必须插 USB-C 接收器(RX)！"
        )
    if peak_db < -30:
        print("  🚨 [命中病灶] 输入增益极低（<-30dBFS），ASR 会把辅音当底噪丢弃。请调高声卡旋钮或系统麦克风音量。")
    if clipped_ratio > 0.002 or peak_db > -0.5:
        print("  🚨 [命中病灶] 发生削波爆音（Clipping）！可能是 Windows 自动增益(AGC)或声卡 Gain 拧太高，清辅音谐波已被削平。")
    if digital_zero_ratio > 0.35:
        print(
            "  ⚠️ [疑似 DSP 劫持] 超过 35% 帧为硬截断零值，极可能是 Intel 智音技术(SST) / Realtek AI 降噪门限开启，会吃掉句首句尾轻音！"
        )

    out_wav = Path(__file__).parent / "raw_mic_check.wav"
    pcm16 = np.clip(audio * 32767, -32768, 32767).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(ch)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())

    print(f"\n  🎧 已保存 ASR 实际听到的裸音频: {out_wav}")
    print("     戴耳机听一遍这个文件——如果它发闷、断续或只有左耳响，ASR 识别率神仙难救。")


if __name__ == "__main__":
    if "--cpl" in sys.argv:
        print("正在打开经典 Windows 录音控制面板 (mmsys.cpl)...")
        subprocess.Popen(["control.exe", "mmsys.cpl,,1"])
        sys.exit(0)

    list_wasapi_inputs()
    if "--list" in sys.argv:
        sys.exit(0)
    dev_arg = None
    for i, arg in enumerate(sys.argv):
        if arg == "--device" and i + 1 < len(sys.argv):
            dev_arg = int(sys.argv[i + 1])
    diagnose_recording(dev_arg)
