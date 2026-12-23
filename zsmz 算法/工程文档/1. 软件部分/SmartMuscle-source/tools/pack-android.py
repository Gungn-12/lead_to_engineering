from zipfile import ZipFile,ZIP_STORED,ZIP_DEFLATED
from pathlib import Path
import struct
root=Path(__file__).resolve().parents[1]
with ZipFile(root.parent/'SmartMuscle-Capture-0.26.apk') as old,ZipFile('unsigned.apk','w') as out:
 for n in old.namelist():
  if n.startswith(('META-INF/','assets/studio/')):continue
  b=old.read(n)
  if n in ('AndroidManifest.xml','resources.arsc'):
   for a,c in [('cn.smartmuscle.capture05','cn.smartmuscle.trainer01'),('0.26.0','3.02.0'),('0.26','3.02')]:
    b=b.replace(a.encode('utf-16le'),c.encode('utf-16le'))
   if n=='AndroidManifest.xml':
    i=8
    while i<len(b):
     tag,h,size=struct.unpack_from('<HHI',b,i)
     if tag==258:break
     i+=size
    assert struct.unpack_from('<I',b,i+52)[0]==260
    b=b[:i+52]+struct.pack('<I',312)+b[i+56:]
   if n=='resources.arsc':
    # align stored resource data using a valid ZIP extra field
    from zipfile import ZipInfo
    info=ZipInfo(n)
    pad=(-(out.fp.tell()+30+len(n)))%4
    info.extra=struct.pack('<HH',0xcafe,pad)+bytes(pad)
    out.writestr(info,b)
    continue
  out.writestr(n,b,compress_type=ZIP_DEFLATED)
 for p in (root/'assets/studio').rglob('*'):
  if p.is_file():out.write(p,p.relative_to(root),compress_type=ZIP_DEFLATED)
