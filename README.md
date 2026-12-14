# DigiBoard iOS

移动端「数字无遮挡白板」系统的 **iOS 原生实现**。

> 相机取景 → 人像分割 → 时序背景重建（去遮挡）→ 图像增强 → 全屏显示

本仓库是 [Me106y/DigiBoard](https://github.com/Me106y/DigiBoard) 的 Android 版在 iOS 上的
**算法对等、实现重写**版本。不是 Kotlin→Swift 的逐行翻译，而是用现代图形栈重写同一条算法链。

## 文档

[`docs/glsl-to-msl.md`](docs/glsl-to-msl.md)：28 个 GLSL 着色器的逐条移植对照。

## 图标

![DigiBoard](docs/app-icon.png)

概念：**白板 + 正在被擦除的人影**——深色人像自左向右渐隐，板上的笔迹从人像身下透出来，
正是这个 App 在做的事。用脚本绘制而非生成式出图，保证几何精确、小尺寸清晰、可复现：

```bash
scripts/.venv/bin/python scripts/assets/make_app_icon.py
```

源图在 `DigiBoard/Resources/Assets.xcassets/AppIcon.appiconset/`（1024×1024，无透明通道，
其余尺寸由 Xcode 自动生成）。

## 技术栈

- **图形**：Metal（`MTKView` + `CVMetalTextureCache`），21 个 MSL 着色器，26 个管线节点
- **推理核心（自研）**：iOS 端推理/渲染管线及前后处理调度由本项目用 Swift 自行实现，基于系统 Core ML 在 ANE 上执行；内置分割模型为 PaddleSeg `PP-HumanSegV2 portrait`（pdmodel → ONNX → `.mlpackage`）。
- **相机**：AVFoundation，1920×1080 @ 30fps，`32BGRA` 零拷贝
- **界面**：SwiftUI 外壳 + UIKit `MTKView` 画布

**零第三方二进制依赖。**

## 当前状态

**已收敛为纯自动管线，并支持离线视频测试（可在模拟器直接验证整条链路）。**

- 输入：**实时视频**（相机）/ **离线视频** / **调试模式**（分段控件切换；模拟器无相机时默认走内置视频）
- 处理：人像分割 → 时序背景重建（去遮挡）→ 白平衡 / 自适应二值化 / 色彩还原
- 不再包含：角点检测、透视校正、拖动与点击交互（已按需求移除）

### 视频测试

内置测试素材 `DigiBoard/Resources/sample_whiteboard.mp4`
（真实拍摄：1920×1080 / HEVC Main 10 / HLG / 29.97fps / 7.54s，讲解者在白板前走动）。
也可以点卡片上的「更换」导入自备视频；导入的文件会被拷贝到 App 沙盒，不受文件选择器
安全作用域与临时收件箱的影响。模拟器直接运行即可看到完整效果：

```bash
xcodebuild -project DigiBoard.xcodeproj -scheme DigiBoard \
  -destination 'platform=iOS Simulator,name=iPhone 17' build
```

**去遮挡实测**（对照合成时使用的干净白板背景真值）：

| 指标 | 结果 |
| --- | --- |
| mask 与真实人像 IoU | 0.838 |
| 人像区去除率 | **86%** |
| 非人像区（背景用当前帧）偏差 | 1.2 |
| 帧率 | 30fps |

### 调试模式

同一段离线视频，但**只跑一遍**（不循环）：放完停在最后一帧并弹出资源报告
（fps / 内存 / CPU 曲线、最高热档、电量起止与耗电速率），同时把**处理后的视频**
编码成 H.264 存进系统相册，并把逐帧明细写成 CSV 落在沙盒 `Documents/`
（方便用 devicectl 拉回本机）。录制会多一次 blit + 回读，想要干净的 fps 读数就把
「保存处理后的视频」关掉再跑一遍做对照。

### 分期交付状态

| 期 | 内容 | 状态 |
| --- | --- | --- |
| P0 | 模型闸门：pdmodel → ONNX → Core ML | ✅ 完成（ONNX↔Core ML 不一致像素 0.073%、前景 IoU 0.9926） |
| P1 | 渲染骨架 + 静态图 → mask | ✅ 完成（模拟器实测 mask 前景 9.9%） |
| P2 | 相机链路 + 去遮挡闭环 | ✅ 完成（模拟器视频素材实测去除率 86%，30fps） |
| P3 | 透视校正 | ⛔ 已按需求移除 |
| P4 | 图像增强 | ✅ 完成（白平衡 / 自适应二值化 / 色彩还原） |
| P5 | 交互与收尾 | ✅ 完成（视频测试按钮 + 逐级调试视图 + 单测 + 着色器对照文档） |

跑测试：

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

本移植版基于对上游 [Me106y/DigiBoard](https://github.com/Me106y/DigiBoard) 的重写。
上游仓库实际附带的许可证为 **GNU General Public License v3.0 (GPL-3.0)**；为与上游保持兼容，
本仓库同样以 GPL-3.0 发布，完整条款见 [LICENSE](LICENSE)。

训练代码与权重位于 [Me106y/PaddleSeg](https://github.com/Me106y/PaddleSeg)，按其自身的
[Apache-2.0](https://github.com/Me106y/PaddleSeg/blob/main/LICENSE) 许可证发布。
