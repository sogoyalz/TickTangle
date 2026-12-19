"""Record non-identifying local diagnostics without changing affinity or permissions."""
import argparse
import json
import os
import platform
import shutil
import subprocess
from pathlib import Path


def field(path):
    try:
        return path.read_text().strip()
    except OSError:
        return None


def linux(allowed, sys_root=Path("/sys/devices/system/cpu")):
    rows = {}
    for number in sorted(allowed):
        path = sys_root/f"cpu{number}"
        topology = {name:field(path/"topology"/name) for name in
                    ("core_id","physical_package_id","thread_siblings_list")}
        rows[number] = dict(**topology, nodes=sorted(p.name for p in path.glob("node[0-9]*")),
                            governor=field(path/"cpufreq/scaling_governor"))
    return rows


def sysctl(name):
    try:
        return int(subprocess.check_output(["/usr/sbin/sysctl","-n",name],
                                           text=True,stderr=subprocess.DEVNULL))
    except (OSError, ValueError, subprocess.CalledProcessError):
        return None


def inspect(folder):
    system = platform.system()
    report = dict(schema=1, system=system, machine=platform.machine(), kernel=platform.release(),
                  logical_cpus=os.cpu_count(), free_bytes=shutil.disk_usage(folder).free,
                  exclusive_cores_verified=False, counters_verified=False, controlled=False,
                  decision="development_only", reasons=["No independent verification of isolation or counters"])
    if system == "Darwin":
        report.update(physical_cpus=sysctl("hw.physicalcpu"), memory_bytes=sysctl("hw.memsize"))
        report["reasons"].append("No exclusive physical-core assignment established on Darwin")
    if system == "Linux":
        report["allowed_cpus"] = linux(os.sched_getaffinity(0))
        report["counter_policy"] = field(Path("/proc/sys/kernel/perf_event_paranoid"))
        report["reasons"].append("Allowed mask and kernel policy cannot certify access or exclusivity")
    return report


if __name__=="__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    report = inspect(args.output.parent)
    with args.output.open("x") as out:
        print(json.dumps(report,indent=2,sort_keys=True),file=out)
