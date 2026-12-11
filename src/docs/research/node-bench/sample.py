#!/usr/bin/env python3
"""采样目标进程 RSS，记录基线/峰值/回落到终点值。用 -I 运行。"""
import subprocess
import sys
import time

pid = int(sys.argv[1])
label = sys.argv[2]
duration = float(sys.argv[3])
interval = 0.01


def rss():
    out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)],
                         capture_output=True, text=True).stdout.strip()
    return int(out) if out else None


base = rss()
peak = base or 0
end = time.time() + duration
samples = 0
while time.time() < end:
    v = rss()
    if v is None:
        break
    if v > peak:
        peak = v
    samples += 1
    time.sleep(interval)
final = rss()
print(f"{label}\tbase={base}\tpeak={peak}\tfinal={final}\tsamples={samples}")
