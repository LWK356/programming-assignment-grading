"""仅对子进程施加资源限额。父进程额外执行 wall-clock 超时。"""

import os
import sys

MEMORY = 256 * 1024 * 1024


def apply_limits():
    if os.name == "nt":
        _limit_windows()
    else:
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
        resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
        if sys.platform == "linux":
            resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))


def _limit_windows():
    # Win32 Job Object。只管当前的短生命周期子进程，不触碰宿主进程或系统配置。
    import ctypes as c
    from ctypes.wintypes import BOOL, DWORD, HANDLE

    size = c.c_size_t

    class Basic(c.Structure):
        _fields_ = [
            ("process_time", c.c_int64),
            ("job_time", c.c_int64),
            ("flags", DWORD),
            ("min_ws", size),
            ("max_ws", size),
            ("process_limit", DWORD),
            ("affinity", size),
            ("priority", DWORD),
            ("scheduling", DWORD),
        ]

    class Extended(c.Structure):
        _fields_ = [
            ("basic", Basic),
            ("io_counters", c.c_uint64 * 6),
            ("process_memory", size),
            ("job_memory", size),
            ("peak_process_memory", size),
            ("peak_job_memory", size),
        ]

    kernel = c.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateJobObjectW
    create.argtypes, create.restype = (c.c_void_p, c.c_wchar_p), HANDLE
    set_info = kernel.SetInformationJobObject
    set_info.argtypes, set_info.restype = (HANDLE, DWORD, c.c_void_p, DWORD), BOOL
    assign = kernel.AssignProcessToJobObject
    assign.argtypes, assign.restype = (HANDLE, HANDLE), BOOL
    kernel.GetCurrentProcess.restype = HANDLE
    job = create(None, None)
    info = Extended()
    info.basic.flags = 0x100 | 0x08  # PROCESS_MEMORY | ACTIVE_PROCESS
    info.basic.process_limit = 1
    info.process_memory = MEMORY
    # 9 对应 JobObjectExtendedLimitInformation，句柄随当前 worker 一起释放。
    if not (
        job
        and set_info(job, 9, c.byref(info), c.sizeof(info))
        and assign(job, kernel.GetCurrentProcess())
    ):
        raise OSError("无法初始化 Windows 进程资源限制")
