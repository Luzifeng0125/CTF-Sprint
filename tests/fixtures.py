"""Original offline drills. Generate without importing any solver code."""
import base64
import gzip
import io
import json
from pathlib import Path
import struct
import wave
import zipfile
import zlib

HOME = Path(__file__).resolve().parents[1]
EXAMPLES = HOME / 'examples'


def archive(items, comment=b''):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for name, data in items:
            info = zipfile.ZipInfo(name, date_time=(2026, 8, 1, 0, 0, 0))
            z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
        z.comment = comment
    return buf.getvalue()


def chunk(tag, body):
    return struct.pack('>I', len(body)) + tag + body + struct.pack('>I', zlib.crc32(tag+body))


def plane(value, channel=None, little=False, text=b'', tail=b''):
    w, h = 192, 96
    bits = ''.join(format(c,'08b')[::-1 if little else 1] for c in value + b'\0'*6)
    it = iter(map(int, bits))
    data = bytearray()
    for y in range(h):
        data.append(0)
        for x in range(w):
            for n,c in enumerate((20+x//3, 45+y, 102+(x+y)//3)):
                bit = next(it,0) if channel is None or n == channel else 0
                data.append((c & 254) | bit)
    head = struct.pack('>2I5B', w,h,8,2,0,0,0)
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',head)
            +(chunk(b'zTXt', b'Memo\0\0'+zlib.compress(text)) if text else b'')
            +chunk(b'IDAT',zlib.compress(data,9))+chunk(b'IEND',b'')+tail)


def samples(value):
    out = io.BytesIO()
    with wave.open(out, 'wb') as f:
        f.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        f.writeframes(b''.join(bytes([int(bit),0]) for v in value+b'\0'*3 for bit in format(v,'08b')))
    return out.getvalue()


def frame(seq, blob, sport=1234):
    # Synthetic, documentation-only endpoints, checksums intentionally absent.
    eth = b'\0'*12+b'\x08\x00'
    ip = struct.pack('!BBHHHBBH4s4s', 69,0,40+len(blob),0,0,64,6,0,
                     bytes([192,0,2,1]), bytes([192,0,2,2]))
    tcp = struct.pack('!HHIIBBHHH', sport,4321,seq,0,80,24,0,0,0)
    return eth+ip+tcp+blob


def capture(frames, ng=True):
    if not ng:
        def pkt(b):
            return struct.pack('<IIII', 1,0,len(b),len(b))+b
        return struct.pack('<IHH4I', 0xa1b2c3d4,2,4,0,0,65535,1)+b''.join(map(pkt,frames))
    def block(t,b):
        sz = 12+len(b)
        return struct.pack('<II',t,sz)+b+struct.pack('<I',sz)
    data = block(0x0a0d0d0a,struct.pack('<IHHq',0x1a2b3c4d,1,0,-1))
    data += block(1,struct.pack('<HHI',1,0,65535))
    for i,b in enumerate(frames):
        data += block(6,struct.pack('<5I',0,0,i,len(b),len(b))+b+b'\0'*(-len(b)%4))
    return data


def make():
    EXAMPLES.mkdir(exist_ok=True)
    answers = ['flag{follow_the_bytes}', 'moeCTF{layers_in_order}',
               'flag{one_bit_at_a_time}', 'JNUCTF{order_matters}']
    a,b,c,d = [s.encode() for s in answers]
    note = '信封里是 ' + base64.b64encode(a.hex().encode()).decode()
    parcel = gzip.compress(''.join('%%%02X'%v for v in b).encode(),mtime=0)
    (EXAMPLES/'parcel.zip').write_bytes(archive([('notes/data.gz',parcel)]))
    (EXAMPLES/'dawn.png').write_bytes(plane(c))
    (EXAMPLES/'post.pcapng').write_bytes(capture([frame(112,d[12:]),frame(100,d[:6]),frame(106,d[6:12])]))
    tasks = [dict(id='A · 信封',text=note),dict(id='B · 包中包',files=['parcel.zip']),
             dict(id='C · 晨光',files=['dawn.png']), dict(id='D · 迟到的明信片',files=['post.pcapng'])]
    for path,obj in [(EXAMPLES/'batch.json',{'jobs':tasks}), (HOME/'tests'/'answers.json',answers)]:
        path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


if __name__ == '__main__':
    make()
