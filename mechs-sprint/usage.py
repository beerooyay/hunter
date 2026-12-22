"""Linux GitHub runners. No background sampler and no per-candidate instrumentation."""
import os
import platform
import signal
import sys
import time
from pathlib import Path


def host():
    def read(name):
        try:
            return Path(name).read_text().strip()
        except OSError:
            return None
    info = (read('/proc/cpuinfo') or '').splitlines()
    return dict(cpu=next((s.partition(':')[2].strip() for s in info if s.startswith('model name')), None),
                affinity=len(os.sched_getaffinity(0)), cpu_max=read('/sys/fs/cgroup/cpu.max'),
                arch=platform.machine(), kernel=platform.release(), python=sys.version.split()[0],
                image=os.getenv('ImageOS'), image_version=os.getenv('ImageVersion'))


def reap(child, lane, flags=os.WNOHANG):
    # Single-threaded parent. Popen.poll()/terminate() would lose per-child usage.
    if child.returncode is not None:
        return True
    pid, status, ru = os.wait4(child.pid, flags)
    if pid == 0:
        return False
    child.returncode = os.waitstatus_to_exitcode(status)
    lane['usage'] = dict(user_s=ru.ru_utime, system_s=ru.ru_stime,
                         cpu_s=ru.ru_utime+ru.ru_stime, rss_kib=ru.ru_maxrss,
                         exit_code=child.returncode, observed_exit=time.time(),
                         involuntary_switches=ru.ru_nivcsw)
    return True


def stop(children, lanes, grace=12):
    # All unreaped child PIDs are owned by this parent until wait4 returns.
    for proc, lane in zip(children, lanes):
        if not reap(proc, lane):
            os.kill(proc.pid, signal.SIGTERM)
    limit = time.monotonic()+grace
    for proc, lane in zip(children, lanes):
        while not reap(proc, lane):
            if time.monotonic() >= limit:
                os.kill(proc.pid, signal.SIGKILL)
                reap(proc, lane, 0)
                break
            time.sleep(.02)
