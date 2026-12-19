"""CLI and four-lane supervisor. Local JSON in, evidence out."""
from __future__ import annotations

import argparse
import concurrent.futures as futures
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from engine import CONTROL, MIB, local_file, read_limited, solve

VERSION = "1.0"
STATUS = {'candidate': '单一候选', 'review': '需复核', 'unresolved': '未找到',
          'error': '输入或运行错误', 'timeout': '已超时'}
MAX_MANIFEST = 8*MIB
DEMO = HERE.parent.parent / "examples" / "batch.json"


def interpreter():
    # Use the user's pre-existing Conda imaging environment if the base
    # environment lacks Pillow/NumPy. Never look up programs in input folders.
    base = Path(sys.base_prefix)
    optional = base / 'envs' / 'aisec' / 'python.exe'
    if os.name == 'nt' and (base / 'conda-meta').is_dir() and optional.is_file():
        if not all(importlib.util.find_spec(m) for m in ('PIL','numpy')):
            return str(optional)
    console = Path(sys.executable).with_name('python.exe')
    return str(console) if os.name == 'nt' and console.is_file() else sys.executable


def load_batch(raw, prefix=''):
    if len(raw) > MAX_MANIFEST:
        raise ValueError('清单大于 8 MiB')
    doc = json.loads(raw.decode('utf-8-sig'))
    if not isinstance(doc, dict) or set(doc) != {'jobs'}:
        raise ValueError('清单顶层只接受 jobs 数组')
    return validate(doc['jobs'], prefix)


def validate(jobs, prefix=''):
    if not isinstance(jobs, list) or not 1 <= len(jobs) <= 32:
        raise ValueError('一次可传 1–32 题，最多 4 题同时运行')
    ids = set()
    normalized = []
    for i, row in enumerate(jobs):
        if not isinstance(row, dict) or set(row) - {'id','files','prefix','text'}:
            raise ValueError(f'第 {i+1} 题只接受 id、text、files、prefix')
        job = row.copy()
        name = job.setdefault('id', f'Q{i+1}')
        if not isinstance(name, str) or not name.strip() or len(name) > 64 or CONTROL.search(name):
            raise ValueError(f'第 {i+1} 题 id 需为 1–64 字符的单行文本')
        if name in ids:
            raise ValueError('题号重复，请为每题设置不同的 id')
        if prefix:
            job.setdefault('prefix', prefix)
        normalized.append(job)
        ids.add(name)
    return normalized


def failure(name, status, info):
    return dict(id=name, status=status, hits=[], sources=[], signals=[], warnings=[info],
                advice='核对输入后只重跑本题。', nodes=0, bytes_examined=0, suppressed=0)


def child():
    doc = json.load(sys.stdin)
    job = doc['job']
    try:
        result = solve(job, Path(doc['base']), doc['confined'])
    except ValueError as exc:
        result = failure(job['id'], 'error', str(exc)[:240])
    except Exception as exc:
        result = failure(job['id'], 'error', '无法处理 · '+type(exc).__name__)
    result['worker_pid'] = os.getpid()
    print(json.dumps(result, ensure_ascii=True))


def one(job, base, confined, timeout, t0, replay):
    start = time.perf_counter()
    raw = json.dumps(dict(job=job, base=str(base), confined=confined), ensure_ascii=False).encode()
    command = [interpreter(), '-I', '-B', '-X', 'utf8', str(HERE/'sprint.py'), '--worker']

    def execute():
        left = timeout - (time.perf_counter()-start)
        if left <= 0:
            raise subprocess.TimeoutExpired(command, timeout)
        proc = subprocess.run(command, input=raw, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=left, cwd=HERE, shell=False,
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if proc.returncode:
            raise RuntimeError('工作进程退出')
        return json.loads(proc.stdout)

    try:
        result = execute()
        if replay and result['hits']:
            check = execute()
            stable = all(result.get(k) == check.get(k) for k in ('hits','sources','warnings','status'))
            result['replay'] = 'match' if stable else 'changed'
            if not stable:
                result.update(status='review', advice='复跑不一致，重新核对原材料。')
                result['warnings'].append('复跑时输入或结果发生变化')
    except subprocess.TimeoutExpired:
        result = failure(job['id'], 'timeout', f'超过本题的 {timeout:g} 秒预算')
    except (OSError, ValueError, RuntimeError) as exc:
        result = failure(job['id'], 'error', '工作进程不可用 · ' + type(exc).__name__)
    stop = time.perf_counter()
    result.update(start_ms=round((start-t0)*1000, 2), end_ms=round((stop-t0)*1000, 2),
                  wall_ms=round((stop-start)*1000, 2))
    return result


def run(jobs, base=None, confined=False, workers=4, timeout=12, replay=False, on_result=None):
    jobs = validate(jobs)
    if not 1 <= workers <= 4 or not 0.01 <= timeout <= 90:
        raise ValueError('并发数应为 1–4，每题限时 0.01–90 秒')
    base = Path(base or Path.cwd()).absolute()
    t0 = time.perf_counter()
    by_index = [None] * len(jobs)
    lanes = min(workers, len(jobs))
    with futures.ThreadPoolExecutor(max_workers=lanes, thread_name_prefix='lane') as pool:
        mapping = {pool.submit(one, job, base, confined, timeout, t0, replay): i
                   for i, job in enumerate(jobs)}
        for f in futures.as_completed(mapping):
            idx = mapping[f]
            try:
                row = f.result()
            except Exception as exc:
                row = failure(jobs[idx]['id'], 'error', '调度失败 · ' + type(exc).__name__)
            by_index[idx] = row
            if on_result:
                on_result(row)
    return dict(version=VERSION, workers=lanes, elapsed_ms=round((time.perf_counter()-t0)*1000, 2),
                results=by_index)


def describe(row, hints=False):
    lines = [f"[{row['id']}] {STATUS[row['status']]}  ·  {row.get('wall_ms',0):.0f} ms"]
    for hit in row['hits']:
        path = ' → '.join([hit['source']] + hit['steps'])
        if hints:
            steps = [step.split(']')[0]+']' if step.startswith('ZIP[') else step for step in hit['steps']]
            lines.append('  提示  ' + (' → '.join(steps) or '查看原始可读字符串'))
        else:
            lines.append('  ' + hit['value'] + ('  [疑似示例或诱饵]' if hit['suspect'] else ''))
            lines.append(f"  {path}  ·  末层字节偏移 {hit['offset']}")
    if not row['hits'] or row['status'] == 'review':
        lines.append('  ' + row['advice'])
    for msg in row['warnings']:
        lines.append('  注意  ' + msg)
    if row.get('replay') == 'match':
        lines.append('  再次读取，证据一致')
    return '\n'.join(lines)


def main():
    for stream in (sys.stdout, sys.stderr, sys.stdin):
        if stream is not None:
            stream.reconfigure(encoding='utf-8', errors='replace')
    if sys.argv[1:] == ['--worker']:
        child()
        return 0
    ap = argparse.ArgumentParser(description='CTF Sprint · 仅处理本地静态训练材料。')
    inputs = ap.add_mutually_exclusive_group()
    inputs.add_argument('--batch', help='UTF-8 JSON，附件路径相对清单所在目录')
    inputs.add_argument('--stdin', action='store_true', help='从标准输入收取自建 JSON，路径相对当前目录')
    inputs.add_argument('--demo', action='store_true', help='内置四题')
    inputs.add_argument('--gui', action='store_true', help='打开四题工作台')
    ap.add_argument('--text', default='', help='单题原文，可与附件一起使用')
    ap.add_argument('--id', help='保留单题编号，默认为 Q1')
    ap.add_argument('--file', action='append', default=[], help='单题附件，可重复使用')
    ap.add_argument('--prefix', default='', help='精确前缀，区分大小写，不含花括号')
    ap.add_argument('--jobs', type=int, default=4, help='并发题数，1 到 4')
    ap.add_argument('--timeout', type=float, default=12, help='每题秒数，含可选复跑')
    ap.add_argument('--replay', action='store_true', help='有命中时再读一次并检查结果一致性')
    fmt = ap.add_mutually_exclusive_group()
    fmt.add_argument('--json', action='store_true', help='按输入顺序输出一份 JSON')
    fmt.add_argument('--events', action='store_true', help='按完成顺序输出 JSON Lines')
    fmt.add_argument('--hints', action='store_true', help='练习时隐藏匹配值')
    ns = ap.parse_args()
    if (ns.batch is not None or ns.stdin or ns.demo or ns.gui) and (ns.file or ns.text or ns.id is not None):
        ap.error('单题与批次、图形模式不能混用')
    if ns.gui:
        from desk import launch
        launch()
        return 0
    if not (ns.text or ns.file or ns.stdin or ns.batch or ns.demo):
        ap.print_help()
        return 2
    try:
        confined = ns.batch is not None or ns.demo
        base = Path.cwd()
        if confined:
            path = DEMO if ns.demo else local_file(ns.batch, base)
            base = path.parent
            jobs = load_batch(read_limited(path, MAX_MANIFEST), ns.prefix)
        elif ns.stdin:
            jobs = load_batch(sys.stdin.buffer.read(MAX_MANIFEST+1), ns.prefix)
        else:
            jobs = [dict(id='Q1' if ns.id is None else ns.id, text=ns.text, files=ns.file, prefix=ns.prefix)]

        def progress(row):
            if ns.events:
                print(json.dumps({'event':'result', **row}, ensure_ascii=False), flush=True)
            elif not ns.json:
                print(describe(row, ns.hints), flush=True)

        report = run(jobs, base, confined, ns.jobs, ns.timeout, ns.replay, progress)
    except (OSError, ValueError, RecursionError) as exc:
        ap.error('请核对输入 · ' + str(exc)[:180])
    if ns.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif ns.events:
        print(json.dumps({'event':'done', 'workers':report['workers'], 'elapsed_ms':report['elapsed_ms']}))
    else:
        print(f"共 {len(jobs)} 题  ·  {report['workers']} 路  ·  {report['elapsed_ms']:.1f} ms  ·  本地候选，未提交判题")
    return 1 if any(r['status'] in ('error','timeout') for r in report['results']) else 0


if __name__ == '__main__':
    sys.exit(main())
