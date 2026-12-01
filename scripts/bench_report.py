#!/usr/bin/env python3
"""把 iOS 真机跑测导出的 digiboard-report-*.csv 汇总成论文可用的指标。

CSV 列（由 App 侧 RunReport.csv() 生成，0.5s 采样一次）：
    time_s, fps, frame_ms, inference_ms, resident_mb, available_mb,
    cpu_percent, thermal, battery_level

用法：
    python3 bench_report.py ~/Downloads/digiboard-report-20261031-190000.csv
    python3 bench_report.py a.csv b.csv          # 多段（如连续多次跑测）合并
    python3 bench_report.py *.csv --latex        # 额外输出 LaTeX 行
"""

import argparse
import csv
import glob
import os
import sys


def load(path):
    rows = []
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            try:
                rows.append({k: float(v) if k != "thermal" else int(float(v))
                             for k, v in r.items()})
            except (ValueError, TypeError):
                continue
    return rows


def pct(vals, q):
    if not vals:
        return 0.0
    s = sorted(vals)
    if len(s) == 1:
        return s[0]
    pos = q * (len(s) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    frac = pos - lo
    return s[lo] * (1 - frac) + s[hi] * frac


def summarize(rows, label):
    fps = [r["fps"] for r in rows if r["fps"] > 0]
    frames_ms = [r["frame_ms"] for r in rows if r["frame_ms"] > 0]
    infer = [r["inference_ms"] for r in rows if r["inference_ms"] > 0]
    gpu = [r["gpu_ms"] for r in rows if r.get("gpu_ms", 0) > 0]
    mem = [r["resident_mb"] for r in rows if r["resident_mb"] > 0]
    cpu = [r["cpu_percent"] for r in rows]
    thermal = [r["thermal"] for r in rows if "thermal" in r]
    batt = [r["battery_level"] for r in rows if r.get("battery_level", -1) >= 0]
    span = (rows[-1]["time_s"] - rows[0]["time_s"]) if len(rows) > 1 else 0.0

    out = {
        "label": label,
        "seconds": span,
        "samples": len(rows),
        "fps_mean": sum(fps) / len(fps) if fps else 0,
        "fps_min": min(fps) if fps else 0,
        "fps_p5": pct(fps, 0.05),
        "frame_ms_mean": sum(frames_ms) / len(frames_ms) if frames_ms else 0,
        "frame_ms_p95": pct(frames_ms, 0.95),
        "infer_ms_mean": sum(infer) / len(infer) if infer else 0,
        "gpu_ms_mean": sum(gpu) / len(gpu) if gpu else 0,
        "mem_start": mem[0] if mem else 0,
        "mem_end": mem[-1] if mem else 0,
        "mem_peak": max(mem) if mem else 0,
        "mem_growth": (mem[-1] - mem[0]) if mem else 0,
        "cpu_mean": sum(cpu) / len(cpu) if cpu else 0,
        "cpu_peak": max(cpu) if cpu else 0,
        "thermal_max": max(thermal) if thermal else 0,
        "batt_start": batt[0] if batt else -1,
        "batt_end": batt[-1] if batt else -1,
    }
    if len(batt) > 1 and span > 0:
        out["drain_per_hour"] = (batt[0] - batt[-1]) * 100.0 / span * 3600.0
    else:
        out["drain_per_hour"] = -1
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", nargs="+")
    ap.add_argument("--latex", action="store_true", help="输出论文用 LaTeX 行")
    a = ap.parse_args()

    files = []
    for pat in a.csv:
        files.extend(sorted(glob.glob(pat)) or [pat])

    all_rows = []
    print("=" * 78)
    for path in files:
        if not os.path.exists(path):
            print("缺文件:", path)
            continue
        rows = load(path)
        if not rows:
            print("空文件:", path)
            continue
        s = summarize(rows, os.path.basename(path))
        print(f"\n{os.path.basename(path)}  ({s['seconds']:.0f}s, {s['samples']} 采样)")
        print(f"  FPS        mean {s['fps_mean']:6.2f} | min {s['fps_min']:6.2f} | p5 {s['fps_p5']:6.2f}")
        print(f"  Frame (ms) mean {s['frame_ms_mean']:6.2f} | p95 {s['frame_ms_p95']:6.2f}")
        print(f"  Infer (ms) mean {s['infer_ms_mean']:6.2f}"
              + (f" | GPU {s['gpu_ms_mean']:5.2f}" if s["gpu_ms_mean"] else ""))
        print(f"  Memory(MB) start {s['mem_start']:6.1f} | end {s['mem_end']:6.1f} | "
              f"peak {s['mem_peak']:6.1f} | growth {s['mem_growth']:+6.1f}")
        print(f"  CPU (%)    mean {s['cpu_mean']:6.1f} | peak {s['cpu_peak']:6.1f}")
        print(f"  Thermal    max level {s['thermal_max']} "
              f"({['nominal','fair','serious','critical'][min(s['thermal_max'],3)]})")
        if s["batt_start"] >= 0:
            print(f"  Battery    {s['batt_start']*100:.0f}% -> {s['batt_end']*100:.0f}% "
                  f"| drain {s['drain_per_hour']:.1f} %/h")
        else:
            print("  Battery    不可用")
        all_rows.extend(rows)

    if a.latex and all_rows:
        s = summarize(all_rows, "all")
        print("\n" + "=" * 78)
        print("LaTeX 行（跨设备表用）:")
        print(f"iPhone~16 & {s['fps_mean']:.1f} & {s['frame_ms_mean']:.2f} & "
              f"{s['infer_ms_mean']:.2f} & {s['mem_peak']:.0f} & "
              f"{s['thermal_max']} & {s['drain_per_hour']:.1f} \\\\")


if __name__ == "__main__":
    main()
