"""Small, deterministic reversible encodings for training data."""
from __future__ import annotations

import base64
import binascii
import html
import re
import urllib.parse

TOKEN = re.compile(rb'[A-Za-z0-9+/_-]{8,}={0,6}')
NUMERIC = re.compile(rb'(?<!\d)(?:\d{1,3}[\t ,;]{1,8}){3,4095}\d{1,3}(?!\d)')
HEX_RUN = re.compile(rb'(?<![a-fA-F0-9])(?:(?:0[xX])?[a-fA-F0-9]{2}[:\s,-]{1,6}){3,4095}(?:0[xX])?[a-fA-F0-9]{2}(?![a-fA-F0-9])')
HEX = re.compile(rb'[0-9a-fA-F]+')
BITS = re.compile(rb'[01]+')
B32 = re.compile(rb'[A-Z2-7]+=*')
B64 = re.compile(rb'[A-Za-z0-9+/_-]+=*')
BYTE_ESC = re.compile(rb'\\x([a-fA-F0-9]{2})')
UNI_ESC = re.compile(rb'\\u([a-fA-F0-9]{4})')
PERCENT = re.compile(rb'%[0-9a-fA-F]{2}')
VISIBLE = bytes(range(32, 127)) + b'\n\r\t'
ZERO = re.compile('[\u200b\u200c\u200d\u2060\ufeff]')
TEXT_LIMIT = 1024 * 1024


def packed(s):
    return int(s, 2).to_bytes(len(s) // 8, 'big')


def decode_token(x):
    if not 4 <= len(x) <= TEXT_LIMIT:
        return
    if len(x) % 8 == 0 and BITS.fullmatch(x):
        yield '二进制字节', packed(x)
        return
    if len(x) % 2 == 0 and HEX.fullmatch(x):
        yield 'Hex', binascii.unhexlify(x)
    if B32.fullmatch(x):
        try:
            pad = x.rstrip(b'=')
            y = base64.b32decode(pad + b'=' * (-len(pad) % 8))
            if base64.b32encode(y).rstrip(b'=') == pad:
                yield 'Base32', y
        except (ValueError, binascii.Error):
            pass
    if B64.fullmatch(x):
        try:
            pad = x.rstrip(b'=').translate(bytes.maketrans(b'-_', b'+/'))
            y = base64.b64decode(pad + b'=' * (-len(pad) % 4), validate=True)
            if base64.b64encode(y).rstrip(b'=') == pad:
                yield 'Base64URL' if b'-' in x or b'_' in x else 'Base64', y
        except (ValueError, binascii.Error):
            pass


def zero_width(t):
    symbols = ZERO.findall(t)
    if not 8 <= len(symbols) <= 262144:
        return
    keys = sorted(set(symbols))
    if len(keys) != 2:
        return
    for a, b in (keys, keys[::-1]):
        bits = ''.join('0' if v == a else '1' for v in symbols)
        yield f'零宽 U+{ord(a):04X}=0,U+{ord(b):04X}=1', packed(bits[:len(bits)//8*8])


def textual(b, allow_reverse, warn):
    # Process text and short readable runs in compact binary objects.
    if len(b) < 4:
        return
    if len(b) > TEXT_LIMIT:
        if len(b[:2048].translate(None, VISIBLE)) < 20:
            warn('长文本仅查明文，建议按行拆成 1 MiB 以内')
        return
    if b'\0' in b or b.startswith((b'\xff\xfe', b'\xfe\xff')):
        for order, label in [('le', 'UTF-16LE'), ('be', 'UTF-16BE')]:
            if len(b) % 2 == 0:
                try:
                    text = b.decode('utf-16-'+order).lstrip('\ufeff')
                    if any(c in text for c in '{}') or len(text) < 65536 and text.isascii():
                        yield label, text.encode()
                except UnicodeError:
                    pass
    if b'\xe2\x80' in b or b'\xef\xbb\xbf' in b or b'\xe2\x81\xa0' in b:
        t = b.decode('utf-8', 'replace')
        if ZERO.search(t):
            yield '移除零宽字符', ZERO.sub('', t).encode()
            yield from zero_width(t)
    if PERCENT.search(b):
        yield 'URL 百分号', urllib.parse.unquote_to_bytes(b)
    if b'\\x' in b:
        yield r'\xHH', BYTE_ESC.sub(lambda m: bytes([int(m[1], 16)]), b)
    if b'\\u' in b:
        yield r'\uHHHH', UNI_ESC.sub(lambda m: chr(int(m[1], 16)).encode('utf-8', 'replace'), b)
    if b'&' in b and b';' in b and len(b) < 131072:
        yield 'HTML 实体', html.unescape(b.decode('utf-8', 'replace')).encode()
    stripped = b.strip()
    if len(stripped) < 4:
        return
    if len(stripped) <= 131072 and any(s in b for s in (b' ',b',',b':',b';',b'\t',b'-')):
        for i, match in enumerate(NUMERIC.finditer(b)):
            if i >= 12:
                break
            entries = re.split(rb'[\s,;]+', match[0])
            if match[0] != stripped and all(int(v) <= 255 for v in entries):
                yield f'十进制字节@{match.start()}', bytes(map(int, entries))
        for i, match in enumerate(HEX_RUN.finditer(b)):
            if i >= 12:
                break
            if match[0] != stripped:
                digits = re.sub(rb'0[xX]|[:\s,-]', b'', match[0])
                yield f'分隔 Hex@{match.start()}', binascii.unhexlify(digits)
    printable = len(stripped[:512].translate(None, VISIBLE)) <= 8
    if printable:
        x = stripped.translate(None, b' \r\n\t')
        yield from decode_token(x)
        if b':' in stripped or b',' in stripped or b'0x' in stripped or b'-' in stripped:
            hx = re.sub(rb'0[xX]|[:,\s-]', b'', stripped)
            if len(hx) >= 8 and len(hx) % 2 == 0 and HEX.fullmatch(hx):
                yield '分隔 Hex', binascii.unhexlify(hx)
        if len(stripped) <= 131072 and re.fullmatch(rb'[\d ,;\r\n\t]+', stripped):
            parts = re.split(rb'[\s,;]+', stripped.strip(b' ,;\r\n\t'))
            if len(parts) >= 4 and all(1 <= len(s) <= 3 and int(s) <= 255 for s in parts):
                yield '十进制字节', bytes(map(int, parts))
        if allow_reverse and len(stripped) <= 65536 and (b'{' in stripped or B64.fullmatch(x) or x.startswith(b'=')):
            yield '字节倒序', stripped[::-1]
    # A prefixed message, short log line or payload can contain a single encoded token.
    count = 0
    for m in TOKEN.finditer(b):
        if m[0] == stripped or len(m[0]) < 10:
            continue
        count += 1
        if count > 32:
            if printable:
                warn('内嵌编码串仅检查前 32 个')
            break
        for tag, blob in decode_token(m[0]):
            yield f'{tag}@{m.start()}', blob
