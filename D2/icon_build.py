"""生成工作台自绘图标。"""
import struct,zlib
from pathlib import Path
def chunk(tag,data):
    return struct.pack('>I',len(data))+tag+data+struct.pack('>I',zlib.crc32(tag+data))
def icon(n):
    rows=bytearray()
    for j in range(n):
        rows.append(0)
        for i in range(n):
            x=abs((i+.5)*48/n-24)
            y=(j+.5)*48/n
            if max(x-10,0)**2+max(abs(y-24)-10,0)**2>196:
                c=(0,0,0,0)
            elif x<14 and 7+x*.5<=y<=22-x*4/7 or 3<x<14 and 25-(x-3)*.55<y<40-(x-3)*.64:
                c=(255,255,255,255)
            else:c=(98,85,236,255)
            rows+=bytes(c)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',n,n,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(rows,9))+chunk(b'IEND',b'')
sizes=[16,32,48,64,128,256]
out=struct.pack('<HHH',0,1,len(sizes))
images=b''
for size in sizes:
    data=icon(size)
    out+=struct.pack('<BBBBHHII',size%256,size%256,0,0,1,32,len(data),6+16*len(sizes)+len(images))
    images+=data
Path('lab.ico').write_bytes(out+images)
