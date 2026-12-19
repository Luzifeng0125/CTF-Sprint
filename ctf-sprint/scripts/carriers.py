"""Bounded readers for user-provided training artifacts. Never extract to disk."""
from __future__ import annotations

import io
import re
import struct
import wave
import zipfile
import zlib

MIB = 1 << 20
MAX_MEMBER = 8 * MIB
MAX_PIXELS = 6_000_000
PNG = b'\x89PNG\r\n\x1a\n'
ZIP = b'PK\x03\x04'
EOCD = b'PK\x05\x06'
PCAP = {b'\xd4\xc3\xb2\xa1': '<', b'\xa1\xb2\xc3\xd4': '>',
        b'\x4d\x3c\xb2\xa1': '<', b'\xa1\xb2\x3c\x4d': '>'}
PCAPNG = b'\x0a\x0d\x0d\x0a'


def kind(b):
    if b[:4] in PCAP:
        return 'PCAP'
    if b.startswith(PCAPNG):
        return 'PCAPNG'
    if b.startswith(PNG):
        return 'PNG'
    if b.startswith(b'BM') and len(b) > 54 and b[6:10] == b'\0' * 4:
        return 'BMP'
    if b.startswith(b'RIFF') and b[8:12] == b'WAVE':
        return 'WAV'
    if b.startswith((ZIP, EOCD)):
        return 'ZIP'
    if b.startswith(b'\x1f\x8b\x08'):
        return 'gzip'
    if b.startswith((b'x\x01', b'x\x5e', b'x\x9c', b'x\xda')):
        return 'zlib'
    if b.startswith(b'\xff\xd8\xff'):
        return 'JPEG'
    return 'data'


def inflate(b, wbits, limit=MAX_MEMBER):
    stream = zlib.decompressobj(wbits)
    data = stream.decompress(b, limit + 1)
    if len(data) > limit or not stream.eof:
        raise ValueError('压缩流超限或不完整')
    return data, stream.unused_data


def members(b, warn):
    end = b.rfind(EOCD, max(0, len(b) - 65557))
    if end < 0 or len(b) < end + 22:
        raise ValueError('ZIP 目录缺失')
    disk, first, count1, count, size = struct.unpack_from('<4HI', b, end + 4)
    if disk or first or count1 != count or count > 64 or size > 256 * 1024:
        raise ValueError('跳过多卷、ZIP64 或目录超限的压缩包')
    if b'PK\x06\x07' == b[end-20:end-16] or end < size:
        raise ValueError('ZIP64 或目录偏移异常')
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        if z.comment:
            yield 'ZIP.comment', z.comment
        budget = 16 * MIB
        for index, info in enumerate(z.infolist()[:64], 1):
            if info.is_dir():
                continue
            # Filenames and bytes stay data, including absolute and ../ names.
            name = re.sub(r'[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]', '?', info.filename)[:88]
            desc = f'ZIP[{index}] {name}'
            if info.flag_bits & 1:
                warn(f'ZIP[{index}] 已加密，已跳过')
                continue
            if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                warn(f'ZIP[{index}] 压缩方式未支持')
                continue
            if info.file_size > min(budget, MAX_MEMBER):
                warn(f'ZIP[{index}] 展开大小超限')
                continue
            try:
                with z.open(info) as fp:
                    blob = fp.read(min(budget, MAX_MEMBER) + 1)
                if len(blob) != info.file_size:
                    raise ValueError('size')
                budget -= len(blob)
                yield desc, blob
                if info.comment:
                    yield f'ZIP[{index}].comment', info.comment
            except (RuntimeError, OSError, ValueError, zipfile.BadZipFile, zlib.error):
                warn(f'ZIP[{index}] 无法完整读取')


def png_parts(b, warn):
    p, found_end = 8, False
    for _ in range(4096):
        if p + 12 > len(b):
            break
        n, tag = struct.unpack_from('>I4s', b, p)
        end = p + n + 12
        if end > len(b):
            break
        if tag in (b'tEXt', b'zTXt', b'iTXt', b'IEND', b'IHDR'):
            if zlib.crc32(b[p+4:end-4]) != int.from_bytes(b[end-4:end], 'big'):
                warn(f'PNG @{p} 块校验异常')
        if tag in (b'tEXt', b'zTXt', b'iTXt'):
            body = b[p+8:end-4]
            try:
                _, data = body.split(b'\0', 1)
                if tag == b'zTXt':
                    data = inflate(data[1:], 15, MIB)[0]
                elif tag == b'iTXt':
                    compressed = data[0]
                    _, _, data = data[2:].split(b'\0', 2)
                    if compressed:
                        data = inflate(data, 15, MIB)[0]
                yield f'PNG.{tag.decode()}@{p}', data
            except (ValueError, zlib.error, IndexError):
                warn(f'PNG 文本块 @{p} 无法解析')
        if tag == b'IEND':
            found_end = True
            if end < len(b):
                yield f'PNG.IEND+@{end}', b[end:]
            break
        p = end
    if not found_end:
        warn('PNG 缺少完整 IEND 或块数超限')


def bit_views(b, fmt, warn):
    try:
        import numpy as np
    except ImportError:
        warn(f'{fmt} 位平面需 NumPy，请从 start.cmd 启动')
        return
    if fmt == 'WAV':
        with wave.open(io.BytesIO(b), 'rb') as f:
            w, c = f.getsampwidth(), f.getnchannels()
            if not 1 <= w <= 4 or not 1 <= c <= 8:
                raise ValueError('WAV 格式未支持')
            samples = np.frombuffer(f.readframes(len(b) // (w*c)), dtype=np.uint8)
            bits = (samples[::w] & 1).reshape(-1, c)
        channels = [('all', list(range(c)))]
        if c > 1:
            channels += [(f'ch{i+1}', [i]) for i in range(c)]
    else:
        try:
            from PIL import Image
        except ImportError:
            warn('图片位平面需 Pillow，请从 start.cmd 启动')
            return
        with Image.open(io.BytesIO(b), formats=[fmt]) as im:
            if im.width * im.height > MAX_PIXELS:
                warn('像素数超过 600 万，跳过位平面')
                return
            alpha = 'A' in im.getbands() or 'transparency' in im.info
            n = 4 if alpha else 3
            bits = np.asarray(im.convert('RGBA' if alpha else 'RGB'), dtype=np.uint8).reshape(-1, n) & 1
        channels = [('RGB', [0,1,2]), ('BGR', [2,1,0]), ('R', [0]), ('G', [1]), ('B', [2])]
        if alpha:
            channels += [('A', [3]), ('RGBA', [0,1,2,3])]
    for label, indices in channels:
        a = bits[:, indices].ravel()
        for order in ('big', 'little'):
            yield f'{fmt}.LSB/{label}/{order}', np.packbits(a, bitorder=order).tobytes()


def packets(b, warn):
    """Only classic PCAP and PCAPNG enhanced packets. No live capture."""
    if b[:4] in PCAP:
        order = PCAP[b[:4]]
        link, = struct.unpack_from(order + 'I', b, 20)
        p = 24
        for _ in range(40000):
            if p == len(b):
                return
            n, = struct.unpack_from(order + 'I', b, p+8)
            p += 16
            if p+n > len(b):
                raise ValueError('PCAP 记录被截断')
            yield link & 65535, b[p:p+n]
            p += n
    else:
        p, links, order = 0, [], '<'
        for _ in range(50000):
            if p == len(b):
                return
            if b[p:p+4] == PCAPNG:
                magic = b[p+8:p+12]
                if magic not in (b'\x4d\x3c\x2b\x1a', b'\x1a\x2b\x3c\x4d'):
                    raise ValueError('PCAPNG 字节序无效')
                order = '<' if magic[0] == 77 else '>'
                links = []
            tag, n = struct.unpack_from(order+'II', b, p)
            if n < 12 or n % 4 or p+n > len(b) or struct.unpack_from(order+'I', b, p+n-4)[0] != n:
                raise ValueError('PCAPNG 块长度异常')
            if tag == 1 and n >= 20:
                links.append(struct.unpack_from(order+'H', b, p+8)[0])
            if tag == 6 and n >= 32:
                idx, _, _, size = struct.unpack_from(order+'IIII', b, p+8)
                if idx < len(links) and size <= n - 32:
                    yield links[idx], b[p+28:p+28+size]
            p += n
    warn('抓包记录达到上限')


def payloads(b, warn):
    """Read offline cleartext in one direction. Never invent bytes across gaps."""
    streams, udp = {}, 0
    for link, frame in packets(b, warn):
        if link == 1:
            start = 14
            if frame[12:14] == b'\x81\x00':
                start = 18
            if frame[start-2:start] != b'\x08\x00':
                continue
        elif link in (101, 228):
            start = 0
        else:
            continue
        ip = frame[start:]
        if len(ip) < 20 or ip[0] >> 4 != 4 or int.from_bytes(ip[6:8],'big') & 0x3fff:
            continue
        h, total = (ip[0] & 15) * 4, int.from_bytes(ip[2:4], 'big')
        if h < 20 or total > len(ip):
            continue
        segment = ip[h:total]
        if ip[9] == 17 and len(segment) > 8:
            udp += 1
            if udp <= 64:
                yield f'UDP[{udp}]', segment[8:int.from_bytes(segment[4:6],"big")]
            elif udp == 65:
                warn('仅处理前 64 条 UDP 数据')
        if ip[9] != 6 or len(segment) < 20:
            continue
        k = (ip[12:20], segment[:4])
        off = (segment[12] >> 4) * 4
        if not 20 <= off < len(segment):
            continue
        if k not in streams and len(streams) >= 64:
            warn('仅处理前 64 个单向 TCP 流')
            continue
        seq = int.from_bytes(segment[4:8], 'big')
        streams.setdefault(k, []).append((seq, segment[off:]))
    for i, segments in enumerate(streams.values(), 1):
        block, pos, j = bytearray(), None, 1
        for seq, data in sorted(segments, key=lambda part: part[0]):
            if pos is None or seq > pos:
                if block:
                    yield f'TCP[{i}].part{j}', bytes(block)
                    j += 1
                block, pos = bytearray(), seq
            overlap = pos - seq
            if overlap > 0 and bytes(block[len(block)-overlap:len(block)-overlap+min(overlap,len(data))]) != data[:overlap]:
                warn('TCP 重叠片段内容不一致')
            if overlap < len(data):
                block.extend(data[overlap:])
                pos = seq + len(data)
        if block:
            yield f'TCP[{i}].part{j}', bytes(block)


def unpack(b, fmt, warn):
    if fmt == 'ZIP':
        yield from members(b, warn)
    elif fmt in ('gzip', 'zlib'):
        data, rest = inflate(b, 31 if fmt == 'gzip' else 15)
        yield fmt, data
        if rest:
            yield fmt+' 尾部', rest
    elif fmt in ('PCAP', 'PCAPNG'):
        yield from payloads(b, warn)
    elif fmt in ('PNG', 'BMP', 'WAV'):
        if fmt == 'PNG':
            yield from png_parts(b, warn)
        yield from bit_views(b, fmt, warn)
    elif fmt == 'JPEG':
        end = b.rfind(b'\xff\xd9')
        if end >= 0 and end + 2 < len(b):
            yield f'JPEG.EOI+@{end+2}', b[end+2:]
    if fmt in ('data', 'WAV', 'BMP', 'JPEG'):
        pos = b.find(ZIP, 1)
        if pos > 0 and EOCD in b[pos:]:
            yield f'附加 ZIP@{pos}', b[pos:]
