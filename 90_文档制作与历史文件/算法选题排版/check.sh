set -e
python3 90_文档制作与历史文件/算法选题排版/make.py
pdftoppm -scale-to 700 -png 06_算法研究与复算/*.pdf 90_文档制作与历史文件/算法选题排版/p
python3 - <<'PY'
import fitz,glob
from PIL import Image
pdf=fitz.open(glob.glob('06_算法研究与复算/*.pdf')[0])
print(len(pdf),[len(p.get_links()) for p in pdf])
im=Image.new('RGB',(3*360,3*510),'#eeeeee')
for i,p in enumerate(pdf):
 page=Image.open('90_文档制作与历史文件/算法选题排版/p-%d.png'%(i+1));page.thumbnail((356,506));im.paste(page,(i%3*360,i//3*510))
 print(p.get_text()[:48].strip(),p.get_text()[-40:].strip())
im.save('90_文档制作与历史文件/算法选题排版/grid.png')
PY
