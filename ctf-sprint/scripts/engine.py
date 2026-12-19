"""One bounded, read-only training task. Each job gets a separate worker."""
from __future__ import annotations

from collections import deque
import hashlib
import os
from pathlib import Path
import re
import stat
import time

from carriers import MIB, kind, unpack
from transforms import textual

MAX_FILES = 8
MAX_BYTES = 16 * MIB
MAX_TOTAL = 32 * MIB
MAX_NODES = 240
MAX_GRAPH = 80 * MIB
MAX_DEPTH = 6
MAX_HITS = 16
AUTO = rb'(?i:flag|[a-z0-9_]{0,24}ctf[0-9]{0,4}|hgame|htb|thm|nss|dasctf|geekgame|actf|jnu)'
PLACEHOLDER = re.compile(r'(?i)^(?:[.…。?*]{1,}|x{3,}|这里填.+|填写.+|your[_ -]?flag|flag_here|内容|格式|示例|答案)$')
SUSPECT = re.compile(r'(?i)(?:^|[-_ .])(example|sample|demo|fake|dummy|decoy|test|placeholder|invalid|not.real|not.the.flag)(?:$|[-_ .])')
CONTROL = re.compile(r'[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]')


def clean(s):
    return CONTROL.sub('?', s)[:150]


def disk_drive(path):
    if os.name != 'nt':
        return True
    if not re.fullmatch(r'[A-Za-z]:', path.drive):
        return False
    import ctypes
    return ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) in (2, 3, 5, 6)


def local_file(name, base, confined=False):
    if not isinstance(name, str) or not name or '\x00' in name or len(name) > 2048:
        raise ValueError('文件路径无效')
    if name.replace('\\','/').startswith('//') or '://' in name or ':' in name[2:]:
        raise ValueError('只支持本地文件路径')
    path = Path(name)
    if path.drive and not path.is_absolute():
        raise ValueError('请使用绝对路径或相对路径')
    if confined and (path.is_absolute() or '..' in path.parts):
        raise ValueError('清单中只能使用同目录及下级的相对路径')
    target = Path(os.path.abspath(base / path))
    if confined and not target.is_relative_to(base):
        raise ValueError('路径不在清单目录内')
    if not disk_drive(target):
        raise ValueError('请选择本地磁盘')
    for item in list(reversed(target.parents)) + [target]:
        meta = item.lstat()
        # Relocated Windows application storage may use a local volume junction
        # above the chosen base. Never permit one inside a batch directory.
        if (os.name == 'nt' and item != target and
                getattr(meta,'st_reparse_tag',0) == 0xA0000003 and
                (not confined or base.is_relative_to(item))):
            link = Path(os.readlink(item).removeprefix('\\\\?\\'))
            if link.is_absolute() and disk_drive(link):
                continue
        if stat.S_ISLNK(meta.st_mode) or getattr(meta, 'st_file_attributes', 0) & 1024:
            raise ValueError('不跟随链接或重解析点')
    if not stat.S_ISREG(meta.st_mode):
        raise ValueError('只支持普通文件')
    return target


def read_limited(p, limit):
    if p.stat().st_size > limit:
        raise ValueError('文件大小超限')
    with p.open('rb') as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ValueError('读取大小超限')
    return data


def scanner(prefix):
    if not isinstance(prefix, str) or prefix and not re.fullmatch(r'[a-zA-Z0-9_.-]{1,32}', prefix):
        raise ValueError('前缀只填花括号前的 1–32 个英文字母、数字或 _.-')
    start = re.escape(prefix.encode()) if prefix else AUTO
    return re.compile(rb'(?<![a-zA-Z0-9_])(' + start + rb')\{([^{}\x00-\x1f\x7f]{1,240})\}')


def solve(job, base, confined=False):
    t0 = time.perf_counter()
    pattern = scanner(job.get('prefix', ''))
    text, files = job.get('text', ''), job.get('files', [])
    if not isinstance(text, str) or not isinstance(files, list) or len(files) > MAX_FILES:
        raise ValueError('text 须为字符串，files 须为最多 8 个路径的数组')
    if not text.strip() and not files:
        raise ValueError('未提供题面数据或附件')
    if len(text.encode()) > MIB:
        raise ValueError('题面文本超过 1 MiB')
    warnings, sources, signals, candidates, queue, seen = [], [], [], {}, deque(), set()
    total, expanded, suppressed = 0, 0, 0

    def warn(msg):
        if len(warnings) < 12 and msg not in warnings:
            warnings.append(msg)

    def enqueue(source, steps, blob):
        nonlocal expanded
        if not blob:
            return
        digest = hashlib.sha256(blob).hexdigest()
        if digest in seen:
            return
        if len(seen) >= MAX_NODES or expanded + len(blob) > MAX_GRAPH:
            warn('达到节点数或累计字节上限')
            return
        seen.add(digest)
        expanded += len(blob)
        queue.append((source, steps, blob, digest))

    def source(name, data):
        nonlocal total
        total += len(data)
        sources.append(dict(name=name, bytes=len(data), kind=kind(data),
                            sha256=hashlib.sha256(data).hexdigest()))
        enqueue(name, [], data)

    if text.strip():
        source('text', text.encode())
    for index, file in enumerate(files, 1):
        try:
            p = local_file(file, base, confined)
            source(f'[{index}] {clean(p.name)}', read_limited(p, min(MAX_BYTES, MAX_TOTAL-total)))
        except (ValueError, OSError) as exc:
            reason = str(exc) if isinstance(exc, ValueError) else '文件不存在或不可读'
            warn(f'附件 {index} · {reason}')
    if not sources:
        raise ValueError(' / '.join(warnings) or '无法读取输入')
    while queue:
        name, steps, b, digest = queue.popleft()
        fmt = kind(b)
        if b'{' in b and b'}' in b:
            for index, match in enumerate(pattern.finditer(b)):
                if index >= 128 or len(candidates) >= MAX_HITS:
                    warn('匹配数达到上限')
                    break
                try:
                    value, body = match[0].decode(), match[2].decode()
                except UnicodeError:
                    continue
                if not value.isprintable() or not body.strip() or PLACEHOLDER.fullmatch(body.strip()):
                    suppressed += 1
                    continue
                prior = b[max(0,match.start()-48):match.start()].decode(errors='ignore')
                suspicious = bool(SUSPECT.search(body) or re.search(
                    r'(?:示例|格式|例如|样例|example|format|ignore previous|忽略之前|假答案|诱饵)\s*[：:=为是]?\s*$',
                    prior, re.I))
                if value not in candidates:
                    candidates[value] = dict(value=value, source=name, steps=steps, offset=match.start(),
                                             node_sha256=digest, suspect=suspicious)
        if len(steps) >= MAX_DEPTH:
            if fmt != 'data' and fmt != 'JPEG':
                warn('容器达到最大深度')
            continue
        if len(seen) >= MAX_NODES or expanded >= MAX_GRAPH:
            warn('达到节点数或累计字节上限')
            continue
        try:
            for action, blob in unpack(b, fmt, warn):
                enqueue(name, steps + [action], blob)
                if len(seen) >= MAX_NODES:
                    warn('达到节点数上限')
                    break
                if len(signals) < 12 and action.split('[')[0] not in signals:
                    signals.append(action.split('[')[0][:56])
        except Exception as exc:
            # Broken or unsupported artifacts must not prevent other roots from finishing.
            detail = str(exc) if type(exc) is ValueError and len(str(exc)) <= 32 else type(exc).__name__
            warn(f'{fmt} 部分结构未读出 · {clean(detail)}')
        if fmt == 'data':
            for action, blob in textual(b, not any(s == '字节倒序' for s in steps), warn):
                if blob and b != blob:
                    enqueue(name, steps + [action], blob)
                    label = action.split('@')[0]
                    if len(signals) < 12 and label not in signals:
                        signals.append(label)
    hits = list(candidates.values())
    if not hits:
        status = 'unresolved'
        advice = '核对前缀、附件是否完整，并补充题目提示。'
        if any(s['kind'] in ('PNG','BMP','JPEG') for s in sources):
            advice = '核对是否需要读图、二维码或特殊位序，并提供原图。'
        elif any(s['kind'].startswith('PCAP') for s in sources):
            advice = '核对原抓包是否完整，是否为支持的明文 IPv4 流。'
    elif len(hits) > 1 or hits[0]['suspect'] or warnings:
        status = 'review'
        advice = '对照题面前缀和来源排除示例、诱饵，并检查读取限制。'
    else:
        status = 'candidate'
        advice = '可复核字节出处，尚未经过比赛平台判题。'
    return dict(id=job['id'], status=status, hits=hits, sources=sources, warnings=warnings,
                signals=signals, advice=advice, nodes=len(seen), bytes_examined=expanded,
                suppressed=suppressed, worker_pid=os.getpid(),
                analysis_ms=round(1000*(time.perf_counter()-t0), 2))
