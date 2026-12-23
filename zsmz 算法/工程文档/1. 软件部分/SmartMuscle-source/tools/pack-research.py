"""Build an unsigned, separately installable research APK from the 3.2 shell."""
from pathlib import Path
import struct
import sys
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED

studio = Path(__file__).resolve().parents[1] / "assets/studio"
with ZipFile(sys.argv[1]) as src, ZipFile(sys.argv[2], "w") as out:
    for name in src.namelist():
        if name.startswith("META-INF/"):
            continue
        data = src.read(name)
        if name in ("AndroidManifest.xml", "resources.arsc"):
            for old, new in [("cn.smartmuscle.trainer01","cn.smartmuscle.coach0034"),
                             ("3.02.0","3.04.0"), ("3.02","3.04")]:
                assert len(old)==len(new)
                data=data.replace(old.encode("utf-16le"),new.encode("utf-16le"))
            if name=="AndroidManifest.xml":
                i=8
                while struct.unpack_from("<H",data,i)[0]!=258:
                    i+=struct.unpack_from("<I",data,i+4)[0]
                assert struct.unpack_from("<I",data,i+52)[0]==312
                data=data[:i+52]+struct.pack("<I",340)+data[i+56:]
        if name.startswith("assets/studio/") and (studio / name[14:]).is_file():
            continue
        out.writestr(name,data,compress_type=ZIP_STORED if name=="resources.arsc" else ZIP_DEFLATED)
    for file in studio.rglob("*"):
        if file.is_file():
            out.write(file,file.relative_to(studio.parents[1]),compress_type=ZIP_DEFLATED)
