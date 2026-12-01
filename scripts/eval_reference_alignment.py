#!/usr/bin/env python3
"""参考图对齐后的恢复保真度评估（PSNR / SSIM / 笔画 IoU / 时序一致性）。

支持「处理前 vs 处理后」对照
------------------------------
每个场景目录下：
    original.jpg  遮挡前拍的白板照片（参考 / ground truth）
    raw.mp4       可选：**原始（含遮挡）**录像  -> 产生 "Before" 行
    video.mp4     系统**恢复后**的输出          -> 产生 "After" 行

若存在 raw.mp4，脚本会同时算：
    - Before：raw 帧 vs 参考（含遮挡，指标应明显更差）
    - After ：恢复帧 vs 参考
    - 以及遮挡占比 occ_ratio（raw 与参考差异大的像素比例），说明系统要补多少内容
这样 Table 可以并排展示「处理前 / 处理后」，直接体现系统增益。

为什么必须做预处理
------------------
original.jpg 是白板**照片**（灰底、特写），video.mp4 是**增强后输出**（纯白底、视角更宽、
笔画更淡）。直接逐像素比会得到 PSNR≈10 dB 的无效值（测的是拍摄/调色差异，不是恢复误差）。
因此先做三步：
  1) 空间对齐：笔画二值图上 ORB + RANSAC 求单应 H，把参考图 warp 到视频坐标系；
  2) 有效区掩膜：腐蚀掉 warp 黑边，只保留白板区域；
  3) 光度归一化：稳健最小二乘拟合 y = g*x + o（两轮截尾），抵消增强的提亮/去饱和。

时序一致性不需要参考图：直接在视频帧之间算帧间 MAD。

用法
----
    python eval_reference_alignment.py --data ~/Desktop/ocr_data --stride 20
    python eval_reference_alignment.py --data ~/Desktop/ocr_data --csv out.csv
"""

import argparse
import csv
import os
import sys

import cv2
import numpy as np

SCENES = ["Multimedia1", "Multimedia2", "Physics1", "Physics2"]
LANGS = ["chinese", "english"]


def to_luma(bgr):
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)


def stroke_mask(img):
    """笔画掩膜：自适应阈值（局部暗）+ 饱和度（彩色马克笔），比全局 Otsu 稳。

    物理白板常用彩色马克笔，灰度 Otsu 会把整片灰背景当笔画（实测可达 45%），
    导致配准与 IoU 全废；这里改用局部自适应阈值并补一路饱和度通道。
    """
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    g = cv2.GaussianBlur(g, (3, 3), 0)
    dark = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                 cv2.THRESH_BINARY_INV, 41, 12)
    sat = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2HSV)[:, :, 1], (3, 3), 0)
    colorful = cv2.adaptiveThreshold(sat, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                     cv2.THRESH_BINARY, 41, -10)
    m = cv2.bitwise_or(dark, colorful)
    return cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))


def psnr_mask(a, b, m):
    d = (a - b)[m]
    mse = float((d ** 2).mean())
    return 100.0 if mse <= 0 else min(10.0 * np.log10(255.0 ** 2 / mse), 100.0)


def ssim_mask(a, b, m):
    w, s = 11, 1.5
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2

    def bl(z):
        return cv2.GaussianBlur(z, (w, w), s, borderType=cv2.BORDER_REPLICATE)

    ma, mb = bl(a), bl(b)
    maa, mbb, mab = bl(a * a), bl(b * b), bl(a * b)
    va, vb, cab = maa - ma * ma, mbb - mb * mb, mab - ma * mb
    sm = ((2 * ma * mb + c1) * (2 * cab + c2)) / ((ma * ma + mb * mb + c1) * (va + vb + c2))
    return float(sm[m].mean())


def estimate_homography(ref, frame):
    """用笔画结构配准参考图 -> 视频坐标系。返回 (H, 内点数)。"""
    mr, mf = stroke_mask(ref), stroke_mask(frame)
    orb = cv2.ORB_create(4000)
    kr, dr = orb.detectAndCompute(mr, None)
    kf, df = orb.detectAndCompute(mf, None)
    if dr is None or df is None or len(kr) < 10 or len(kf) < 10:
        return None, 0
    bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
    ms = sorted(bf.match(dr, df), key=lambda x: x.distance)
    if len(ms) < 12:
        return None, len(ms)
    src = np.float32([kr[m.queryIdx].pt for m in ms]).reshape(-1, 1, 2)
    dst = np.float32([kf[m.trainIdx].pt for m in ms]).reshape(-1, 1, 2)
    H, inl = cv2.findHomography(src, dst, cv2.RANSAC, 5.0)
    if H is None:
        return None, 0
    return H, int(inl.sum())


def _fit(a, b, m):
    A = np.stack([a[m], np.ones(int(m.sum()))], 1).astype(np.float64)
    sol, *_ = np.linalg.lstsq(A, b[m].astype(np.float64), rcond=None)
    return float(sol[0]), float(sol[1])


def photometric_fit(a, b, mask, trim=0.3, rounds=2):
    """稳健拟合 b ≈ g*a + o：两轮截尾，避免遮挡区域把增益拉偏。"""
    m = mask.copy()
    g, o = _fit(a, b, m)
    for _ in range(rounds):
        resid = np.abs(np.clip(g * a + o, 0, 255) - b)
        if m.sum() == 0:
            break
        thr = np.quantile(resid[m], 1.0 - trim)
        m2 = mask & (resid <= thr)
        if m2.sum() < 1000:
            break
        m = m2
        g, o = _fit(a, b, m)
    return np.clip(g * a + o, 0, 255), g, o


def _read_mid(vid_path):
    cap = cv2.VideoCapture(vid_path)
    if not cap.isOpened():
        return None, None, 0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    if total <= 0:
        cap.release()
        return None, None, 0
    cap.set(cv2.CAP_PROP_POS_FRAMES, total // 2)
    ok, mid = cap.read()
    cap.release()
    if not ok:
        return None, None, 0
    return mid, cap, total


def eval_stream(vid_path, ref_l, valid, ref_strokes, H, w, h, stride, occ_ref=None,
                occ_thresh=25):
    """对一个视频流算对齐后的指标。occ_ref 给定时顺带统计遮挡占比（用于 raw）。"""
    cap = cv2.VideoCapture(vid_path)
    if not cap.isOpened():
        return None
    psnrs, ssims, mae, ious, mads, occs = [], [], [], [], [], []
    prev = None
    idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if frame.shape[1] != w or frame.shape[0] != h:
            frame = cv2.resize(frame, (w, h), interpolation=cv2.INTER_AREA)
        cur = to_luma(frame)
        if prev is not None:
            mads.append(float(np.abs(cur - prev)[valid].mean()))
        prev = cur

        if idx % stride == 0:
            norm_ref, g, o = photometric_fit(ref_l, cur, valid)
            psnrs.append(psnr_mask(norm_ref, cur, valid))
            ssims.append(ssim_mask(norm_ref, cur, valid))
            mae.append(float(np.abs(norm_ref - cur)[valid].mean()))
            sf = stroke_mask(frame) > 0
            inter = (ref_strokes & sf & valid).sum()
            union = ((ref_strokes | sf) & valid).sum()
            ious.append(float(inter) / max(int(union), 1))
            if occ_ref is not None:
                occ = (np.abs(cur - occ_ref) > occ_thresh) & valid
                occs.append(float(occ.sum()) / max(int(valid.sum()), 1))
        idx += 1
    cap.release()
    if not psnrs:
        return None
    return dict(psnr=float(np.mean(psnrs)), psnr_std=float(np.std(psnrs)),
                ssim=float(np.mean(ssims)), ssim_std=float(np.std(ssims)),
                mae=float(np.mean(mae)), iou=float(np.mean(ious)),
                mad=float(np.mean(mads)) if mads else float("nan"),
                occ=float(np.mean(occs)) if occs else float("nan"))


def eval_scene(ref_path, vid_path, raw_path, stride):
    ref = cv2.imread(ref_path)
    if ref is None:
        return None, "读不到参考图"
    mid, _, total = _read_mid(vid_path)
    if mid is None:
        return None, "读不到视频"

    H, inliers = estimate_homography(ref, mid)
    if H is None:
        return None, "配准失败"

    h, w = mid.shape[:2]
    warp = cv2.warpPerspective(ref, H, (w, h))
    valid = (cv2.cvtColor(warp, cv2.COLOR_BGR2GRAY) > 0).astype(np.uint8)
    valid = cv2.erode(valid, np.ones((9, 9), np.uint8)).astype(bool)
    if valid.sum() < 0.05 * valid.size:
        return None, "有效区过小"

    ref_l = to_luma(warp)
    ref_strokes = stroke_mask(warp) > 0

    after = eval_stream(vid_path, ref_l, valid, ref_strokes, H, w, h, stride)
    if after is None:
        return None, "处理后视频无可用帧"

    out = dict(frames=total, inliers=inliers, sampled=int(round(total / stride)) or 1,
               after_psnr=after["psnr"], after_psnr_std=after["psnr_std"],
               after_ssim=after["ssim"], after_ssim_std=after["ssim_std"],
               after_iou=after["iou"], after_mad=after["mad"])

    # 可选：处理前（raw，含遮挡）
    if raw_path and os.path.exists(raw_path):
        raw_mid, _, _ = _read_mid(raw_path)
        if raw_mid is not None:
            if raw_mid.shape[:2] != (h, w):
                raw_mid = cv2.resize(raw_mid, (w, h), interpolation=cv2.INTER_AREA)
            occ_ref = to_luma(raw_mid)
            before = eval_stream(raw_path, ref_l, valid, ref_strokes, H, w, h,
                                 stride, occ_ref=occ_ref)
            if before is not None:
                out.update(
                    before_psnr=before["psnr"], before_psnr_std=before["psnr_std"],
                    before_ssim=before["ssim"], before_ssim_std=before["ssim_std"],
                    before_iou=before["iou"], before_mad=before["mad"],
                    occ_ratio=before["occ"])
    return out, None


def main(a):
    rows = []
    for lang in LANGS:
        for scene in SCENES:
            d = os.path.join(a.data, lang, scene)
            ref = os.path.join(d, "original.jpg")
            vid = os.path.join(d, "video.mp4")
            raw = os.path.join(d, "raw.mp4")
            if not (os.path.exists(ref) and os.path.exists(vid)):
                print("跳过（缺文件）:", d)
                continue
            res, err = eval_scene(ref, vid, raw, a.stride)
            if res is None:
                print("%-9s %-12s 失败: %s" % (lang, scene, err))
                continue
            res.update(lang=lang, scene=scene)
            rows.append(res)
            line = "%-9s %-12s 内点=%4d  After: PSNR=%.2f SSIM=%.4f IoU=%.3f MAD=%.3f" % (
                lang, scene, res["inliers"], res["after_psnr"], res["after_ssim"],
                res["after_iou"], res["after_mad"])
            if "before_psnr" in res:
                line += "  |  Before: PSNR=%.2f SSIM=%.4f IoU=%.3f (遮挡 %.1f%%)" % (
                    res["before_psnr"], res["before_ssim"], res["before_iou"],
                    res["occ_ratio"] * 100)
            print(line)

    if not rows:
        sys.exit("没有任何场景成功")

    has_before = any("before_psnr" in r for r in rows)

    def stat(key):
        v = np.array([r[key] for r in rows if key in r and not np.isnan(r[key])])
        return None if v.size == 0 else (v.mean(), v.std())

    print("\n================ 汇总（%d 个场景）================" % len(rows))
    print("%-22s %-22s %-22s %-20s" % ("PSNR (dB)", "SSIM", "Stroke IoU", "Temporal MAD"))
    for tag, pre in (("Before (raw)", "before_"), ("After (ours)", "after_")):
        if pre == "before_" and not has_before:
            continue
        cells = []
        for k in ("psnr", "ssim", "iou", "mad"):
            s = stat(pre + k)
            cells.append("%-22s" % ("%.4f ± %.4f" % s if s else "-"))
        print("%-22s %s" % (tag, " ".join(cells)))

    out = a.csv or os.path.join(a.data, "reference_metrics.csv")
    keys = ["lang", "scene", "frames", "sampled", "inliers"]
    keys += ["before_psnr", "before_psnr_std", "before_ssim", "before_ssim_std",
             "before_iou", "before_mad", "occ_ratio"]
    keys += ["after_psnr", "after_psnr_std", "after_ssim", "after_ssim_std",
             "after_iou", "after_mad"]
    with open(out, "w", newline="", encoding="utf-8") as fh:
        wr = csv.DictWriter(fh, fieldnames=keys, extrasaction="ignore")
        wr.writeheader()
        for r in rows:
            wr.writerow(r)
    print("\n已写入:", out)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--data", default=os.path.expanduser("~/Desktop/ocr_data"))
    p.add_argument("--stride", type=int, default=20, help="每隔多少帧采样一次空间指标")
    p.add_argument("--csv", default=None)
    main(p.parse_args())
