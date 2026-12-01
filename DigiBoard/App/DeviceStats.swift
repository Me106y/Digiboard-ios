import Foundation
import UIKit

#if canImport(os)
import os
#endif

/// 运行时资源采样：内存 / CPU。
///
/// 只保留与推理/渲染性能直接相关的量；热状态与电量不再采集，
/// 对应展示与 CSV 列也已移除。
final class DeviceStats {

    struct Sample {
        /// 本进程常驻内存（MB）
        var residentMB: Double = 0
        /// 设备物理内存总量（MB）
        var totalMemoryMB: Double = 0
        /// 系统允许本进程继续申请的可用内存（MB）；不可用时为 -1
        var availableMB: Double = -1
        /// 进程累计 CPU 时间（user + system，秒）
        var cpuSeconds: Double = 0
        /// 自上次采样以来的进程 CPU 占用（%）
        var cpuPercent: Double = 0
    }

    private(set) var latest = Sample()

    private var lastCPUSeconds: Double = -1
    private var lastSampleTime: CFTimeInterval = 0
    private var firstBatteryLevel: Float = -1
    private var firstBatteryTime: CFTimeInterval = 0

    init() {}

    /// 采样一次；建议挂在 0.5–1 s 的统计轮询里调用。
    @discardableResult
    func sample() -> Sample {
        let now = CACurrentMediaTime()
        var s = Sample()
        s.residentMB = Self.residentMemoryMB()
        s.totalMemoryMB = Double(ProcessInfo.processInfo.physicalMemory) / 1024 / 1024
        s.availableMB = Self.availableMemoryMB()
        s.cpuSeconds = Self.cpuSeconds()

        if lastCPUSeconds >= 0, now > lastSampleTime {
            let wall = now - lastSampleTime
            s.cpuPercent = max(0, (s.cpuSeconds - lastCPUSeconds) / wall * 100)
        }
        lastCPUSeconds = s.cpuSeconds
        lastSampleTime = now



        latest = s
        return s
    }

    // MARK: - 底层取值

    /// 本进程常驻内存（resident size，MB）。
    static func residentMemoryMB() -> Double {
        var info = mach_task_basic_info()
        var count = mach_msg_type_number_t(
            MemoryLayout<mach_task_basic_info>.size / MemoryLayout<natural_t>.size)
        let result = withUnsafeMutablePointer(to: &info) { pointer in
            pointer.withMemoryRebound(to: integer_t.self, capacity: Int(count)) {
                task_info(mach_task_self_,
                          task_flavor_t(MACH_TASK_BASIC_INFO),
                          $0,
                          &count)
            }
        }
        guard result == KERN_SUCCESS else { return 0 }
        return Double(info.resident_size) / 1024 / 1024
    }

    /// 进程累计 CPU 时间（user + system，秒）。
    static func cpuSeconds() -> Double {
        // 注意：iOS 上 mach_task_basic_info 的 user_time/system_time 恒为 0（实测），
        // 只有 resident_size 有效。这里改用 getrusage 取本进程累计 CPU 时间。
        var usage = rusage()
        guard getrusage(RUSAGE_SELF, &usage) == 0 else { return 0 }
        let user = Double(usage.ru_utime.tv_sec) + Double(usage.ru_utime.tv_usec) / 1_000_000
        let system = Double(usage.ru_stime.tv_sec) + Double(usage.ru_stime.tv_usec) / 1_000_000
        return user + system
    }

    /// 系统认为本进程还能申请的可用内存（MB）；不可用时返回 -1。
    static func availableMemoryMB() -> Double {
        #if canImport(os)
        let bytes = os_proc_available_memory()
        return bytes > 0 ? Double(bytes) / 1024 / 1024 : -1
        #else
        return -1
        #endif
    }
}
