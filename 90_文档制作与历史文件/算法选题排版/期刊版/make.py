from pathlib import Path
import re,subprocess
from playwright.sync_api import sync_playwright
work=Path(__file__).resolve().parent
out=work.parents[2]/'06_算法研究与复算'
md=out/'智慧增肌算法创新18题.md'
s=md.read_text()
assert [int(x) for x in re.findall(r'^### (\d{2})',s,re.M)]==list(range(1,19))
css="""@page{size:A4;margin:0}*{box-sizing:border-box}body{margin:0;color:#192f42;font:16px/1.66 'PingFang SC',sans-serif;-webkit-print-color-adjust:exact}section{width:210mm;height:296.8mm;break-after:page;position:relative;padding:42px 54px 0}section:last-child{break-after:auto}header,footer{display:flex;justify-content:space-between;align-items:center;font-size:13px;letter-spacing:1px;color:#536c80}header{padding-bottom:12px;border-bottom:2px solid var(--color);margin-bottom:24px}header b, footer b{color:var(--color);font:bold 16px Arial;letter-spacing:.6px}footer{position:absolute;bottom:30px;left:54px;right:54px;border-top:1px solid #b4c3ce;padding-top:10px}h1,h2,h3,p,ul,blockquote{margin:0}h1{font-size:36px;letter-spacing:1px}h2{font-size:28px;line-height:1.42}h1~h2{font-size:21px;margin:20px 0 10px}h3{font-size:19.5px;margin:18px 0 6px;color:var(--color);border-top:1px solid #b8ccd6;padding-top:14px;line-height:1.45}p{margin-top:6px;text-align:justify}h2+p,h1+p{font-size:17px;margin-top:12px;color:#41586b}strong,a{color:var(--color)}a{text-decoration:underline;text-underline-offset:3px;text-decoration-color:#92baba}ul{padding-left:19px}li{margin-top:8px}blockquote{margin:19px 0 0;padding:12px 17px;border-left:4px solid var(--color);background:#eff5f6;font-size:15px}blockquote p{margin:0}table{border-collapse:collapse;width:100%;margin:17px 0;font-size:15px}td,th{padding:10px 8px;border-bottom:1px solid #c6d2dc}th{background:#15344a;color:white;font-weight:500;text-align:left}tr:nth-child(even){background:#f2f6f8}section:first-child td{padding:11px 9px;line-height:1.7}section:first-child td:first-child{width:24%;font-weight:600;color:var(--color)}section:first-child td:nth-child(2){width:35%}section:nth-child(2) tbody tr:nth-child(5){background:#def2ed}section:last-child ul:first-of-type{list-style:none;padding:0;font:14px/1.45 Arial}section:last-child ul:first-of-type li{border-bottom:1px solid #d0dce1;padding:5px 0;margin:0;color:#51677b}section:last-child li{font-size:14.8px}section:last-child a{text-decoration:none}code{font:14px Menlo}"""
html='<meta charset="UTF-8"><title>智慧增肌的 18 个算法创新点</title><style>'+css+'</style>'
for i,blk in enumerate(s.split('\n---\n')):
 body=subprocess.check_output(['pandoc','-f','gfm','-t','html','--wrap=none'],input=blk.encode()).decode()
 color=['#006e63','#006e63','#175991','#175991','#006e63','#006e63','#854428','#854428','#006e63','#006e63'][i]
 title=['产品问题与选题','自动分段和分类','单模态算法','单模态算法','跨模态信号处理','跨模态信号处理','多模态协作','多模态协作','特征对照','资料索引'][i]
 html+=f'<section style="--color:{color}"><header><b>SmartMuscle</b><span>智慧增肌　 /　 {title}</span></header><main>{body}</main><footer>国际期刊版　　·　　信号特征与产品验证<b>{i+1:02d}　/　10</b></footer></section>'
with sync_playwright() as pw:
 browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-background-networking'])
 page=browser.new_page()
 page.emulate_media(media='print')
 page.set_content(html)
 page.evaluate("document.fonts.ready")
 page.add_style_tag(content="""section:first-child td{padding:8px}section:first-child table{margin:10px 0}section:nth-child(9) td{padding:7px}section:nth-child(9) table{margin:12px 0}section:nth-child(2) td,section:nth-child(2) th{font-size:14px}section:last-child ul:first-of-type li{margin:0;padding:6px 0}section:last-child a{color:#00695e}section:last-child ul:first-of-type{line-height:1.4}""")
 print(page.evaluate("""Array.from(document.querySelectorAll('section'),s=>{
 let m=s.querySelector('main'), f=s.querySelector('footer')
 let gap=()=> f.getBoundingClientRect().top-m.getBoundingClientRect().bottom
 let g=gap(),z=1
 while(gap()<30 && z>.78){z-=.005;m.style.zoom=z}
 if(gap()>60){let ps=m.querySelectorAll('p,li');let add=Math.min(10,(gap()-42)/ps.length); for(let p of ps)p.style.marginTop=(parseFloat(getComputedStyle(p).marginTop)+add)+'px'}
 return [Math.round(g),Math.round(gap()),z.toFixed(2)]
 })"""))
 page.pdf(path=str(work/'审阅.pdf'),prefer_css_page_size=True,print_background=True)
 browser.close()
