"""Repeatable local measurement. No model, internet or ground truth in inputs."""
import json
import os
import platform
from pathlib import Path
import statistics
import sys

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / 'ctf-sprint' / 'scripts'))
import sprint

answers = json.loads((TESTS / 'answers.json').read_text(encoding='utf-8'))
batch = sprint.load_batch(sprint.DEMO.read_bytes())


def measure(n):
    report = sprint.run(batch, sprint.DEMO.parent, True, workers=n)
    rows = report['results']
    for row, expected in zip(rows, answers):
        assert row['status']=='candidate' and [hit['value'] for hit in row['hits']]==[expected], row
    windows = [(r['start_ms'],r['end_ms']) for r in rows]
    peak = max(sum(start <= mark < end for start,end in windows) for mark,_ in windows)
    return dict(workers=n, elapsed_ms=report['elapsed_ms'], first_ms=min(r['end_ms'] for r in rows),
                peak_jobs=peak, pids=[r['worker_pid'] for r in rows], windows_ms=windows, matched=len(rows))


def benchmark():
    for n in (1,4):
        measure(n)
    data = [measure(n) for i in range(7) for n in ((4,1) if i%2 else (1,4))]
    summary = {}
    for n in (1,4):
        runs = [d for d in data if d['workers']==n]
        d = [t['elapsed_ms'] for t in runs]
        summary[n] = dict(median_ms=statistics.median(d), minimum_ms=min(d), maximum_ms=max(d),
                          first_median_ms=statistics.median(t['first_ms'] for t in runs),
                          min_peak=min(t['peak_jobs'] for t in runs), passes=len(runs))
    ratio = round(summary[1]['median_ms']/summary[4]['median_ms'],2)
    print(json.dumps(dict(python=platform.python_version(), logical_cpus=os.cpu_count(),
                          timing='run() to all workers returned, no chat or parent startup, 1 warmup each',
                          summary=summary, median_ratio=ratio, runs=data),indent=2))


if __name__ == '__main__':
    benchmark()
