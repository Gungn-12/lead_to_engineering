"""Build an offline session viewer. No external requests or JS dependencies."""
from analysis import folder, out
import csv,json
with (out/'frames.csv').open(encoding='utf-8-sig') as f:
    rows=list(csv.DictReader(f))
data=[[round(float(r['host_s']),4),int(r['device_ms']),*[int(r['S'+str(i)]) for i in range(1,5)],int(r['segment']),r['condition']+('（无效）' if r['exclude_reason'] else ''),r['isolated_step'],int(r['status']),int(r['run_id'])] for r in rows]
summary=json.loads((out/'summary.json').read_text())
windows=json.loads((folder/'windows.json').read_text()) if (folder/'windows.json').exists() else {}
html="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>WSD-Scale 四路数据回放</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#eff3f6;color:#142e40;font:15px/1.55 system-ui,"PingFang SC",sans-serif}
main{max-width:1200px;margin:auto;padding:30px 4%}h1{font-size:clamp(23px,4vw,36px);margin:3px 0 10px;letter-spacing:-.03em}
small,footer{color:#4d6576}section{background:white;border:1px solid #d4dfe7;border-radius:14px;padding:18px;margin:18px 0}
nav,header{display:flex;align-items:center;gap:10px;flex-wrap:wrap}nav{margin:6px 0 14px}button,select{font:inherit;background:#f6f9fb;border:1px solid #b9ceda;color:#163b51;border-radius:7px;padding:6px 10px}
button{cursor:pointer}button:hover{background:#dbebf4}label{display:flex;align-items:center;gap:4px}
canvas{width:100%;height:530px;display:block;cursor:crosshair;touch-action:pan-y}
#info{font:13px/1.7 ui-monospace,monospace;background:#eef4f8;padding:10px;border-radius:7px;min-height:60px;overflow-wrap:anywhere}
.kpi{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:18px}b{font-size:23px;display:block;color:#076b68;font-variant-numeric:tabular-nums}footer{font-size:13px}
</style>
<main><small>SMARTMUSCLE　 /　 WSD-SCALE　 /　 __SESSION__</small>
<h1>四角传感器原始记录</h1>
<header>单次连接内按设备时间绘制，长间隔处断线。切换区间或在图上横向拖选放大。</header>
<section class="kpi" id="stats"></section>
<section><nav><select id="choice" aria-label="选择区间"></select><button id="reset">恢复全段</button>
<label><input type="checkbox" id="filter" checked>标出孤立跳变并排除其纵轴影响</label></nav>
<canvas id="chart"></canvas><div id="info"></div>
<small>纵轴为各通道原始 ADC 码，四行独立缩放。橙色虚线表示时间缺口，红色三角表示疑似孤立异常。鼠标悬停可查原值。</small></section>
<footer>横轴为相对本测量段首帧的设备秒数。前后左右需经实测确认。数据未标定为 kg、N 或压力中心。工况切换由人工标记，精确窗口见实验报告。</footer></main>
<script>
const D=__DATA__,windows=__WINDOWS__,names={empty:"空秤 · 180 秒",loaded:"中心放物 · 180 秒"};
const $=id=>document.getElementById(id),cv=$('chart'),ctx=cv.getContext('2d'),sel=$('choice'),colors=['#006c75','#6454b5','#bf5c1b','#2571ab'];
const phase={E03:'反复加载',E04:'逐角测试',E05:'连续观测',E02:'固定物品',E01:'空秤'};
let views=[],lo=0,hi=D.length-1,anchor=null,hover=null;
function add(name,test){let a=D.findIndex(test),b=D.length-1;while(b>=0&&!test(D[b]))b--;if(a<0||b<=a)return;
views.push([a,b]);sel.add(new Option(name,views.length-1))}
for(let s of new Set(D.map(v=>v[10]))){let seg=D.find(v=>v[10]===s)[6];add('连接 '+seg+' · 测量段 '+(s+1),v=>v[10]===s)}
for(let [k,[s,a,b]] of Object.entries(windows))if(!k.endsWith('_QC'))add(names[k]||k,v=>v[6]===s&&v[0]>=a&&v[0]<b);
for(let k of new Set(D.map(v=>v[7])))if(/^E0[345]/.test(k))add((phase[k.slice(0,3)]||k)+' · '+k,v=>v[7]===k&&v[6]===1);
function restore(){[lo,hi]=views[sel.selectedIndex];update()}
function update(){hover=null;anchor=null;const span=(D[hi][1]-D[lo][1])/1000;let gaps=0,bad=0;
for(let i=lo;i<=hi;i++){if(i>lo&&D[i][1]-D[i-1][1]>156)gaps++;if(D[i][8])bad++}
$('stats').innerHTML=[['有效解析帧数',hi-lo+1],['设备时长 / s',span.toFixed(2)],['平均上报 / Hz',((hi-lo)/span).toFixed(3)],['长间隔 / 次',gaps],['孤立跳变 / 帧',bad]].map(([s,v])=>'<div>'+s+'<b>'+v+'</b></div>').join('');
draw()}
const title=['S1','S2','S3','S4'];let W,L=72,R=27;
function draw(){
 const H=530,p=window.devicePixelRatio||1;W=cv.clientWidth;cv.width=W*p;cv.height=H*p;ctx.scale(p,p);ctx.font='12px system-ui';
 let t0=D[lo][1],t1=D[hi][1],origin=D.find(v=>v[10]===D[lo][10])[1];
 const X=i=>L+(D[i][1]-t0)/(t1-t0)*(W-L-R);
 const rule=(x,y,u,v,c)=>{ctx.beginPath();ctx.strokeStyle=c;ctx.moveTo(x,y);ctx.lineTo(u,v);ctx.stroke()};
 for(let k=0;k<4;k++){
 let y=10+k*122, mn=Infinity,mx=-Infinity, skip=i=>$('filter').checked&&D[i][8].includes(title[k]);
 for(let i=lo;i<=hi;i++){if(!skip(i)){mn=Math.min(mn,D[i][k+2]);mx=Math.max(mx,D[i][k+2])}}
 if(!isFinite(mn)){mn=0;mx=1}let Y=i=>y+94-86*(D[i][k+2]-mn)/Math.max(1,mx-mn);
 ctx.fillStyle=colors[k];ctx.fillText(title[k],3,y+55);ctx.fillStyle='#4b6473';ctx.fillText(mx,8,y+13);ctx.fillText(mn,8,y+99);
 for(let j=0;j<=2;j++)rule(L,y+8+43*j,W-R,y+8+43*j,'#e1e8ee');
 ctx.strokeStyle=colors[k];ctx.lineWidth=1.25;ctx.beginPath();
 for(let i=lo;i<=hi;i++){if(skip(i))continue;if(i===lo||skip(i-1)||D[i][1]-D[i-1][1]>156)ctx.moveTo(X(i),Y(i));else ctx.lineTo(X(i),Y(i))}
 ctx.stroke();ctx.fillStyle='#c8343a';for(let i=lo;i<=hi;i++)if(D[i][8].includes(title[k]))ctx.fillText('▼',X(i)-5,y+6);
 }
 ctx.setLineDash([2,5]);for(let i=lo+1;i<=hi;i++)if(D[i][1]-D[i-1][1]>156)rule(X(i),10,X(i),480,'#de811f88');ctx.setLineDash([]);
 ctx.fillStyle='#486477';ctx.textAlign='center';let n=W>600?8:3;
 for(let j=0;j<=n;j++)ctx.fillText(((t0+(t1-t0)*j/n-origin)/1000).toFixed(1),L+(W-L-R)*j/n,505);
 ctx.textAlign='left';if(anchor!==null&&hover!==null){ctx.fillStyle='#367ba122';ctx.fillRect(X(anchor),6,X(hover)-X(anchor),480)}
 let i=hover??lo,r=D[i];if(hover!==null)rule(X(i),6,X(i),480,'#355064');
 $('info').textContent='帧 '+(i+1)+'  ·  '+r[7]+'  ·  设备 '+r[1]+' ms  ·  主机 '+r[0].toFixed(3)+' s  ·  状态 '+r[9]+'  |  '+title.map((s,k)=>s+' '+r[k+2]).join('   ')+'  '+(r[8]?'异常候选 '+r[8]:'');
}
function near(e){const q=(e.clientX-cv.getBoundingClientRect().left-L)/(W-L-R),t=D[lo][1]+q*(D[hi][1]-D[lo][1]);let l=lo,h=hi;
while(l<h){let m=(l+h)>>1;if(D[m][1]<t)l=m+1;else h=m}return l}
cv.onpointerdown=e=>{anchor=near(e);cv.setPointerCapture(e.pointerId)};
cv.onpointermove=e=>{hover=near(e);draw()};
cv.onpointerup=e=>{let q=near(e);if(anchor!==null&&Math.abs(q-anchor)>=3){lo=Math.min(anchor,q);hi=Math.max(anchor,q);update()}else{anchor=null;draw()}};
cv.onpointercancel=()=>{anchor=null;draw()};sel.onchange=restore;$('reset').onclick=restore;$('filter').onchange=draw;window.onresize=draw;restore()
</script></html>"""
(out/'四路数据回放.html').write_text(html.replace('__DATA__',json.dumps(data,separators=(',',':')).replace('<','\\u003c')).replace('__WINDOWS__',json.dumps(windows).replace('<','\\u003c')).replace('__SESSION__',folder.name))
