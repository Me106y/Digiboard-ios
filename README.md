# DigiBoard iOS

DigiBoard 的 iOS 原生实现，用于在手机上把被演讲者挡住的白板画面处理成可读的数字化内容。

> 相机取景 → 人像分割 → 时序背景重建（去遮挡）→ 图像增强 → 全屏显示

本仓库把 [Me106y/DigiBoard](https://github.com/Me106y/DigiBoard) 的 Android 版移植到了 iOS。算法流程保持一致，代码是按 iOS 的图形栈重写的，不是从 Kotlin 到 Swift 的逐行翻译。

## 文档

[`docs/glsl-to-msl.md`](docs/glsl-to-msl.md) 记录了 28 个 GLSL 着色器的移植情况。

## 图标

![DigiBoard](docs/app-icon.png)

图标画的是白板和一个人影。人影从左向右渐隐，白板上的字迹从人影下面露出来。图标由脚本绘制，没有使用生成式出图，可以用下面的命令复现：

```bash
scripts/.venv/bin/python scripts/assets/make_app_icon.py
```

源图在 `DigiBoard/Resources/Assets.xcassets/AppIcon.appiconset/`，尺寸为 1024×1024，不含透明通道。其余尺寸由 Xcode 自动生成。

## 技术栈

- **图形**：Metal（`MTKView` + `CVMetalTextureCache`），21 个 MSL 着色器，26 个管线节点
- **推理核心（自研）**：iOS 端的推理与渲染管线及前后处理调度由本项目用 Swift 实现，基于系统 Core ML 在 ANE 上执行
- **相机**：AVFoundation，1920×1080 @ 30fps，`32BGRA` 零拷贝
- **界面**：SwiftUI 外壳 + UIKit `MTKView` 画布

项目没有第三方二进制依赖。

## 当前状态

目前只保留自动处理管线，也支持用离线视频测试。模拟器没有相机，默认播放内置视频，因此整条链路可以直接在模拟器上验证。

- 输入：实时视频（相机）、离线视频、调试模式，由分段控件切换
- 处理：人像分割 → 时序背景重建（去遮挡）→ 白平衡 / 自适应二值化 / 色彩还原
- 当前版本不包含角点检测、透视校正以及拖动和点击交互

### 视频测试

内置素材 `DigiBoard/Resources/sample_whiteboard.mp4` 拍摄于真实白板场景：1920×1080、HEVC Main 10、HLG、29.97fps，时长 7.54 秒，讲解者在白板前走动。点击卡片上的「更换」可以导入自己的视频。导入文件会复制到 App 沙盒，不受文件选择器的安全作用域和临时收件箱影响。

在模拟器里运行即可看到完整效果：

```bash
xcodebuild -project DigiBoard.xcodeproj -scheme DigiBoard \
  -destination 'platform=iOS Simulator,name=iPhone 17' build
```

**去遮挡实测**（以合成样本所用的干净白板背景为参考）：

| 指标 | 结果 |
| --- | --- |
| mask 与真实人像 IoU | 0.838 |
| 人像区去除率 | **86%** |
| 非人像区（背景用当前帧）偏差 | 1.2 |
| 帧率 | 30fps |

### 调试模式

调试模式同样播放这段离线视频，但只播放一遍，不循环。播放结束后停在最后一帧并显示资源报告，包括 fps、内存、CPU 曲线、最高热档、电量起止和耗电速率。同时，处理后的视频会编码成 H.264 存入系统相册，逐帧数据会写入沙盒 `Documents/` 下的 CSV，便于用 `devicectl` 拉回本机。

保存处理后的视频会多一次 blit 和回读。要测干净的 fps，请关闭「保存处理后的视频」后再跑一遍作对照。

### 开发阶段

| 阶段 | 内容 | 状态 |
| --- | --- | --- |
| P0 | 模型检查：pdmodel → ONNX → Core ML | 已完成（ONNX 与 Core ML 不一致像素 0.073%，前景 IoU 0.9926） |
| P1 | 渲染骨架 + 静态图 → mask | 已完成（模拟器实测 mask 前景 9.9%） |
| P2 | 相机链路 + 去遮挡闭环 | 已完成（模拟器视频测试去除率 86%，30fps） |
| P3 | 透视校正 | 已移除 |
| P4 | 图像增强 | 已完成（白平衡 / 自适应二值化 / 色彩还原） |
| P5 | 交互与收尾 | 已完成（视频测试按钮、逐级调试视图、单元测试、着色器对照文档） |

运行测试：

```bash
xcodebuild test -project DigiBoard.xcodeproj -scheme DigiBoard \
  -destination 'platform=iOS Simulator,name=iPhone 17'
```

## 目录结构

```
DigiBoard.xcodeproj     手写工程 + 同步文件夹（新增源文件无需改工程）
DigiBoard/              App 源码（App / Camera / Render / Pipeline /
                        Segmentation / Shaders / Resources）
DigiBoardTests/         单元测试（几何、单应、纹理池）
docs/glsl-to-msl.md     28 个着色器的逐条移植对照
scripts/                模型转换与诊断脚本
```

## 环境

- Xcode 26.3 / iOS SDK 26.2 / Swift 6.2
- 最低部署目标 iOS 17.0
- 真机验证机：iPhone 16（Team `UW345FU9VD`，自动签名）

## 许可

本仓库是对上游 [Me106y/DigiBoard](https://github.com/Me106y/DigiBoard) 的重写。上游仓库附带的许可证是 GNU General Public License v3.0（GPL-3.0），本仓库同样按 GPL-3.0 发布，完整条款见 [LICENSE](LICENSE)。

训练代码与权重在 [Me106y/PaddleSeg](https://github.com/Me106y/PaddleSeg)，按其 [Apache-2.0](https://github.com/Me106y/PaddleSeg/blob/main/LICENSE) 许可证发布。
