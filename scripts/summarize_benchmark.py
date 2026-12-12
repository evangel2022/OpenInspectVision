"""Summarise a benchmark JSON: headline numbers plus 10-minute block evolution."""

from __future__ import annotations

import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
data = json.loads(path.read_text(encoding="utf-8"))
s = data["summary"]
samples = data["samples"]
print(json.dumps(s, indent=1))
print()
states = sorted({x["state"] for x in samples})
print("states seen:", states)
blocks = 6
size = max(1, len(samples) // blocks)
for start in range(0, len(samples), size):
    chunk = samples[start : start + size]
    fps = [c["fps"] for c in chunk if isinstance(c.get("fps"), (int, float))]
    e2e = [c["e2eP95Ms"] for c in chunk if c.get("e2eP95Ms")]
    rss = [c["procRssMb"] for c in chunk if c.get("procRssMb")]
    cpu = [c["cpuPct"] for c in chunk if c.get("cpuPct")]
    q = [c["queueDepth"] for c in chunk if isinstance(c.get("queueDepth"), (int, float))]
    t0 = chunk[0]["t"]
    t1 = chunk[-1]["t"]
    print(
        f"t={t0:6.0f}-{t1:6.0f}s fps={sum(fps)/len(fps):6.2f} "
        f"e2e_p95_max={max(e2e) if e2e else 0:7.2f}ms rss={rss[-1] if rss else 0:6.1f}MB "
        f"cpu={sum(cpu)/len(cpu) if cpu else 0:5.1f}% queue_max={max(q) if q else 0}"
    )
