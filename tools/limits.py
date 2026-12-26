#!/usr/bin/env python3
"""limits.py   Source files at most 800 lines; comment lines in a row at most 2 (3 at the top of a file);
no task names in comments; no function body twice in the library."""
import os, re, subprocess, sys
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], capture_output=True, text=True).stdout.split("\n")
files = [f for f in files if f.endswith((".blood", ".c", ".h", ".sh", ".py")) and not f.startswith("vendor/") and os.path.exists(f)]
bad, seen = [], {}
for f in files:
    text = open(f, encoding="utf-8").read()
    lines = text.split("\n")
    if len(lines) > 800: bad.append(f"{f}: {len(lines)} lines")
    if not f.endswith((".blood", ".c", ".h")): continue
    run, top = 0, True
    for n, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith("//"):
            run += 1
            if run == (4 if top else 3): bad.append(f"{f}:{n}: more than {run - 1} comment lines in a row")
            if re.search(r"\b(MCP|SQL|SRT|[GTMSEP])\d+\b", s): bad.append(f"{f}:{n}: a task name in a comment")
        else:
            run = 0
            if s: top = False
    if f.endswith(".blood"):
        for m in re.finditer(r"^(?:pub |priv )?fn ([\w.]+)[^\n]*\{\n((?:.*\n)*?)\}\n", text, re.M):
            body = re.sub(r"\s+", " ", re.sub(r"//[^\n]*", "", m[2])).strip()
            if len(body) > 80: seen.setdefault(body, []).append(f"{f}:{m[1]}")
bad += ["the same function twice: " + " = ".join(v) for v in seen.values() if len(v) > 1]
if bad: print("\n".join(bad))
print(f"limits: {len(bad)} over")
sys.exit(1 if bad else 0)
