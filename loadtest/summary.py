"""Print the key numbers of a JMeter run: python loadtest/summary.py loadtest/results/<name>"""
import csv
import sys
from collections import Counter
from pathlib import Path

folder = Path(sys.argv[1])
with open(folder / "results.jtl", encoding="utf-8", newline="") as f:
    rows = [r for r in csv.DictReader(f) if not r["label"].startswith("Setup")]
if not rows:
    sys.exit("No transactions in this run.")
times = sorted(int(r["elapsed"]) for r in rows)
start = min(int(r["timeStamp"]) for r in rows)
seconds = (max(int(r["timeStamp"]) + int(r["elapsed"]) for r in rows) - start) / 1000
at = lambda p: times[min(len(times) - 1, int(len(times) * p))]
codes = Counter(r["responseCode"] for r in rows)
print(f"{folder.name}: {len(rows):,} transactions in {seconds:,.0f} s ({len(rows) / seconds:.1f}/s, {len(rows) / seconds * 3600:,.0f} per hour)")
print(f"  server errors (5xx): {sum(n for c, n in codes.items() if c.startswith('5'))}, all failures: {sum(r['success'] != 'true' for r in rows)}, codes: {dict(codes)}")
print(f"  response time: average {sum(times) / len(times):.0f} ms, median {at(.5)} ms, 95% {at(.95)} ms, 99% {at(.99)} ms, max {times[-1]} ms")
