import Charts
import SwiftUI

/// 调试模式的运行报告：汇总数字 + 资源曲线 + 保存处理后视频。
struct RunReportView: View {
    let report: RunReport
    let processedVideoURL: URL?
    let reportCSVURL: URL?
    let isSaving: Bool
    let saveMessage: String?
    let onSaveToPhotos: () -> Void
    let onReplay: () -> Void
    let onClose: () -> Void

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    header
                    summaryGrid
                    chartCard(title: "帧率 FPS", systemImage: "speedometer", tint: .green) { fpsChart }
                    chartCard(title: "内存 MB", systemImage: "memorychip", tint: .blue) { memoryChart }
                    chartCard(title: "CPU %", systemImage: "cpu", tint: .orange) { cpuChart }
                    exportSection
                }
                .padding(20)
            }
            .background(Color(.systemGroupedBackground))
            .navigationTitle("调试报告")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("完成", action: onClose)
                }
                ToolbarItem(placement: .cancellationAction) {
                    Button("重新播放", action: onReplay)
                }
            }
        }
    }

    // MARK: - 标题

    private var header: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(report.title.isEmpty ? "离线素材" : report.title)
                .font(.headline)
                .lineLimit(1)
                .truncationMode(.middle)
            Text(String(format: "%d × %d · 处理 %d 帧 · 时长 %.1f s",
                        Int(report.resolution.width), Int(report.resolution.height),
                        report.frames, report.duration))
                .font(.caption)
                .foregroundStyle(.secondary)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    // MARK: - 汇总

    private var summaryGrid: some View {
        LazyVGrid(columns: [GridItem(.flexible(), spacing: 12),
                            GridItem(.flexible(), spacing: 12)],
                  spacing: 12) {
            tile("平均帧率", String(format: "%.1f", report.meanFPS), "fps", .green)
            tile("最低 / 最高", String(format: "%.0f / %.0f", report.minFPS, report.maxFPS), "fps", .green)
            tile("平均帧耗时", String(format: "%.1f", report.meanFrameMillis), "ms", .teal)
            tile("平均分割耗时", String(format: "%.1f", report.meanInferenceMillis), "ms", .teal)
            tile("峰值内存", String(format: "%.0f", report.peakMemoryMB), "MB", .blue)
            tile("内存增长", String(format: "%+.0f", report.memoryGrowthMB), "MB", .blue)
            tile("平均 / 峰值 CPU", String(format: "%.0f / %.0f", report.meanCPU, report.peakCPU), "%", .orange)
        }
    }

    private func tile(_ title: String, _ value: String, _ unit: String, _ tint: Color) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title)
                .font(.caption2)
                .foregroundStyle(.secondary)
            HStack(alignment: .firstTextBaseline, spacing: 3) {
                Text(value)
                    .font(.system(size: 19, weight: .semibold).monospacedDigit())
                    .foregroundStyle(tint)
                if !unit.isEmpty {
                    Text(unit)
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                }
            }
            .lineLimit(1)
            .minimumScaleFactor(0.7)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(12)
        .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 12))
    }

    // MARK: - 图表

    private func chartCard<Content: View>(title: String,
                                          systemImage: String,
                                          tint: Color,
                                          @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Label(title, systemImage: systemImage)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(tint)
            content()
                .frame(height: 140)
        }
        .padding(14)
        .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 14))
    }

    private var samples: [MetricSample] { report.samples }

    private var fpsChart: some View {
        // 30fps 是部署目标，画一条参考线便于一眼看出有没有守住预算
        Chart {
            RuleMark(y: .value("目标", 30.0))
                .lineStyle(StrokeStyle(lineWidth: 1, dash: [4, 4]))
                .foregroundStyle(.secondary)
            ForEach(samples) { sample in
                LineMark(x: .value("时间", sample.time), y: .value("FPS", sample.fps))
                    .interpolationMethod(.monotone)
                    .foregroundStyle(.green)
            }
        }
        .chartYScale(domain: 0...max(32, report.maxFPS * 1.15))
        .chartXAxisLabel("秒")
    }

    private var memoryChart: some View {
        Chart(samples) { sample in
            LineMark(x: .value("时间", sample.time), y: .value("内存", sample.residentMB))
                .interpolationMethod(.monotone)
                .foregroundStyle(.blue)
            AreaMark(x: .value("时间", sample.time), y: .value("内存", sample.residentMB))
                .foregroundStyle(.blue.opacity(0.15))
        }
        .chartXAxisLabel("秒")
    }

    private var cpuChart: some View {
        Chart(samples) { sample in
            LineMark(x: .value("时间", sample.time), y: .value("CPU", sample.cpuPercent))
                .interpolationMethod(.monotone)
                .foregroundStyle(.orange)
        }
        .chartXAxisLabel("秒")
    }



    // MARK: - 导出

    private var exportSection: some View {
        VStack(alignment: .leading, spacing: 10) {
            Label("处理后的视频", systemImage: "square.and.arrow.down")
                .font(.subheadline.weight(.semibold))

            if let url = processedVideoURL {
                Text(url.lastPathComponent)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
                    .truncationMode(.middle)
                Button(action: onSaveToPhotos) {
                    HStack {
                        if isSaving { ProgressView().tint(.white) }
                        Text(isSaving ? "正在保存…" : "保存到相册")
                            .font(.subheadline.weight(.semibold))
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 11)
                }
                .buttonStyle(.borderedProminent)
                .disabled(isSaving)
            } else {
                Text("本次没有录制处理结果（可在调试面板打开「保存处理后的视频」再跑一遍）。")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }

            if let saveMessage {
                Text(saveMessage)
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }

            if let csv = reportCSVURL {
                Divider()
                Label("报告明细 \(csv.lastPathComponent)", systemImage: "tablecells")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
                    .truncationMode(.middle)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(14)
        .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 14))
    }
}

#Preview {
    RunReportView(report: previewReport,
                  processedVideoURL: nil,
                  reportCSVURL: nil,
                  isSaving: false,
                  saveMessage: nil,
                  onSaveToPhotos: {},
                  onReplay: {},
                  onClose: {})
}

/// 预览用样例报告。单独抽出来，避免把整段构造塞进 `#Preview` 的单个表达式里
/// ——表达式过大会让 Swift 类型检查超时（"unable to type-check in reasonable time"）。
private var previewReport: RunReport {
    let samples: [MetricSample] = (0..<15).map { (index: Int) -> MetricSample in
        let t: Double = Double(index) * 0.5
        let fps: Double = 30 - Double(index % 3)
        let residentMB: Double = 180 + Double(index)
        let cpuPercent: Double = 40 + Double(index)
        return MetricSample(time: t,
                            fps: fps,
                            frameMillis: 12,
                            gpuMillis: 9,
                            inferenceMillis: 8,
                            residentMB: residentMB,
                            availableMB: 1200,
                            cpuPercent: cpuPercent)
    }
    let report = RunReport(title: "sample_whiteboard.mp4",
                           resolution: CGSize(width: 1920, height: 1080),
                           duration: 7.5,
                           frames: 225,
                           samples: samples)
    return report
}
