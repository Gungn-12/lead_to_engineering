set -e
cd "$(dirname "$0")"
python3 make.py
pdftoppm -scale-to 800 -png 审阅.pdf review
python3 - <<'PY'
import fitz
from PIL import Image
d=fitz.open('审阅.pdf')
assert len(d)==10
print([len(p.get_links()) for p in d])
assert len(set(l['uri'] for p in d for l in p.get_links()))==9
for j in range(2):
    im=Image.new('RGB',(1050,996),'#dddddd')
    for k in range(5):
        a=Image.open('review-%02d.png'%(j*5+k+1));a.thumbnail((348,495));im.paste(a,((k%3)*350,(k//3)*498))
    im.save('grid%d.png'%j)
PY
