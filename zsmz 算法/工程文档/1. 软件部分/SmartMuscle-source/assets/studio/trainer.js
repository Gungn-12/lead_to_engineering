(()=>{
const {plans,joint,Segment,trend}=MotionLab
const host=document.createElement('div');document.body.append(host)
host.style.cssText='position:fixed;inset:0;z-index:2147483600;display:block;isolation:isolate'
const root=host.attachShadow({mode:'open'}),$=id=>root.getElementById(id)
root.innerHTML=`<style>
*{box-sizing:border-box}main{height:100%;overflow:auto;background:#f4f6f8;color:#172b3e;font:15px/1.55 system-ui,sans-serif;overscroll-behavior:contain}
article{max-width:620px;margin:auto;padding:20px 16px 65px}
header,nav,.line{display:flex;align-items:center;justify-content:space-between;gap:8px}
header{font-size:21px;font-weight:900}small,label{font-size:13px;color:#53677b}button,select,input{font:inherit;color:inherit;border:0;border-radius:13px;padding:12px;min-height:46px;background:#edf2f7;max-width:100%}
button{cursor:pointer;font-weight:650}button:active{opacity:.7}button:disabled{opacity:.45}input,select{width:100%;display:block;margin-top:5px}button.go,nav button.on{background:#165fe2;color:white}
nav{margin:17px 0}nav button,.line>*{flex:1;min-width:0}nav button{background:white}
section{background:white;border-radius:22px;margin:12px 0;padding:17px;box-shadow:0 4px 18px #19396107}
.hero{color:white;background:radial-gradient(circle at 100% 0,#2861bd,#142f55 65%);position:relative;overflow:hidden}
.hero small{color:#c2dafe}.hero b{color:#93f5d2}h1{font-size:30px;margin:8px 0}h3,p{margin:8px 0}strong{font-size:24px;display:block;font-variant-numeric:tabular-nums}
.full{width:100%;margin-top:10px}.cue{background:#dff6ed;color:#10564b;border-radius:14px;padding:12px;margin:10px 0}
video{width:100%;display:block;max-height:38vh;background:#0c1e31}canvas{position:absolute;inset:0;width:100%;height:100%;object-fit:contain}
#view{position:relative;border-radius:15px;overflow:hidden;background:#0c1e31}
#return{position:fixed;bottom:15px;right:12px;background:#1257cd;color:white;box-shadow:0 4px 16px #1234}
hr{border:0;border-top:1px solid #edf1f6}summary{cursor:pointer}svg{display:block;margin:auto}#notice{color:#a5311a}
main{background:#f3f5f9;color:#151d30;font:14px/1.55 system-ui,sans-serif}
article{padding:18px 17px 122px}header{margin-bottom:18px;letter-spacing:-.5px;font-size:20px}
header span{display:flex;align-items:center;gap:8px}header i{display:grid;place-items:center;width:32px;height:32px;border-radius:10px;background:#204ff8;color:white}
#lab,#change{background:transparent;color:#234ede;font-size:13px;padding:4px;flex:none;min-height:30px}
#lab{border-radius:50px;padding:6px 12px;background:white;color:#344361;font-size:12px}
nav{position:fixed;bottom:0;left:50%;transform:translateX(-50%);width:100%;max-width:620px;background:#fffffffa;z-index:5;box-shadow:0 -1px 0 #dee3ec;margin:0;padding:6px 7px calc(9px + env(safe-area-inset-bottom));gap:0}
nav button,nav button.on{background:none;color:#738098;font-size:11px;padding:3px;line-height:1.35}
nav button.on{color:#2356f7}nav svg{width:23px;height:23px;margin-bottom:4px}
section{border-radius:19px;padding:16px;box-shadow:0 2px 6px #172c5405}
.hero{background:#101e3c;color:white}.hero small{color:#ccdcff}.hero b{color:#d4f969}
.cover{position:relative;height:203px;background:#0e172a;overflow:hidden;color:white;border-radius:22px;margin:10px 0 17px;padding:19px;isolation:isolate}
.cover img{position:absolute;height:100%;width:88%;right:-14%;top:0;object-fit:cover;z-index:-2;filter:saturate(.7)}
.cover:before{content:"";position:absolute;inset:0;background:linear-gradient(90deg,#0d172a 5%,#0d172af5 25%,#0e192d00 68%),linear-gradient(0deg,#081328bf,transparent 55%);z-index:-1}
.cover h1{font-size:30px;font-weight:800;letter-spacing:-1px;margin:10px 0 1px}.cover small{color:#d4deee}.tag{display:inline-block;font-size:11px;letter-spacing:1px;font-weight:750;color:#d8fa85}
.cover button{position:absolute;left:18px;bottom:17px;border-radius:30px;font-size:13px;background:white;color:#172039;min-height:34px;padding:8px 15px}
.cover em{position:absolute;bottom:20px;right:16px;font:italic 750 15px system-ui;color:#fff}
h3{font-size:17px;letter-spacing:-.3px;margin:0}.line{gap:9px}.line label{font-size:12px;color:#54617a}
input,select{background:#f3f5f9;border-radius:10px;color:#1c2c4e;padding:10px;font-weight:650;font-size:15px}
input[type=number]{font-size:19px;text-align:center;padding:6px;-moz-appearance:textfield}
input::-webkit-inner-spin-button{display:none}
button{background:#ecf0f9;color:#284180}button.go{background:#2458f6;color:white;font-size:16px;font-weight:700;box-shadow:0 5px 13px #2255ee24}
.cue{background:#edf3ff;color:#21427f;font-size:13px;padding:12px;margin:14px 0 3px}.cue:before{content:'✦  ';color:#275df9}
small{color:#65748d;font-size:12px}strong{font-size:26px;letter-spacing:-.6px}
.summary{display:flex;justify-content:space-around;margin:8px 0 16px}.summary>div{flex:1;padding-left:13px;border-left:1px solid #dce3ee}.summary>div:first-child{border:0;padding-left:0}
.summary strong{line-height:1.15;margin-top:5px}
.thumb{height:88px;width:102px;object-fit:cover;border-radius:14px}
.item{width:100%;display:flex;align-items:center;gap:14px;padding:9px;background:white;margin:12px 0;text-align:left;color:#121e38;border-radius:18px}
.item span{flex:1}.item b{font-size:17px}.item small{display:block;margin-top:5px}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:7px}.pair img{width:100%;border-radius:10px}
.chart{height:92px;display:flex;gap:5px;align-items:end;margin:10px 0}.chart i{background:#3263ef;flex:1;min-width:0;border-radius:5px 5px 2px 2px}
table{font-size:13px;width:100%;text-align:right;border-collapse:collapse}td,th{padding:7px 3px;border-bottom:1px solid #edf1f6}td:first-child,th:first-child{text-align:left}
#stats{line-height:2}#angle{margin-top:10px;color:#d8fa85}#view{margin-top:15px}#view video{max-height:39vh}#stats strong{font-size:18px}
details{margin:12px 0}summary{font-weight:650}
</style><link rel="stylesheet" href="club.css"><link rel="stylesheet" href="personal.css"><main><article><header><span><i><svg viewBox="0 0 32 32" fill="currentColor"><path d="M1 19L10 6h6L7 19zm7 7L22 6h6L14 26zm10 0 10-14h4L23 26z"/></svg></i>智慧增肌</span><button id="lab">连接设备 ↗</button></header><nav id="nav"></nav><div id="notice"></div><div id="page"></div></article></main><button id="return" hidden>回到训练</button>`
let store={logs:[],who:'我的档案',id:0,configs:{}}
try{Object.assign(store,JSON.parse(localStorage.getItem('sm-train-v1')||'{}'))}catch{}
function save(){try{localStorage.setItem('sm-train-v1',JSON.stringify(store));return true}catch{$('notice').textContent='本机存储空间不足，请先备份。';return false}}
const esc=s=>String(s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';')
const click=(k,f)=>$(k).onclick=f,html=s=>{$('page').innerHTML=s;root.querySelector('main').scrollTop=0}
let id=store.id,cfg,rows=[],set=1,stream,model,seq=0,clock,playing=false,manual=false,lastTime,seg,face='user',started,restTo=0,done=[],voice=false,sessionKey,raf
const name=()=>plans[id][0],mine=()=>store.logs.filter(x=>x.who===store.who),key=()=>JSON.stringify([store.who,id])
function stop(){clearInterval(clipTimer);if(shareKey){fetch('/api/live',{method:'DELETE',headers:{'x-live':shareKey}}).catch(()=>{});shareKey=null}
 seq++;clearInterval(clock);cancelAnimationFrame(raf);stream?.getTracks().forEach(t=>t.stop());stream=null;playing=false
 if($('vid'))$('vid').srcObject=null
}
function tab(i){
 stop();frames=[];pendingFrames=[];$('nav').hidden=false;$('nav').style.display='flex';$('lab').disabled=false
 $('nav').innerHTML=['训练','动作库','表现','我的'].map((x,j)=>'<button class="'+(i===j?'on':'')+'">'+icon(j)+x+'</button>').join('')
 ;[...$('nav').children].forEach((b,j)=>b.onclick=()=>tab(j))
 if(i===0)home();if(i===1)library();if(i===2)progressPage();if(i===3)history()
}
click('lab',()=>{stop();root.querySelector('main').hidden=true;host.style.pointerEvents='none';$('return').hidden=false;$('return').style.pointerEvents='auto'})
click('return',()=>{if(document.getElementById('cVideo')?.srcObject)document.getElementById('cStop')?.click();host.style.pointerEvents='auto';$('return').hidden=true;root.querySelector('main').hidden=false;tab(0)})
function choose(i){id=store.id=i;save();tab(0)}
const photo=(i,j=1)=>Trained.pics[2*i+j]
const icons=['M3 9v6m3-9v12M18 6v12m3-9v6M6 12h12','M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z','M3 12h5l3-8 3 16 3-8h4','M4 20v-5m7 5V4m8 16V9']
function icon(i){return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"><path d="'+icons[i]+'"/></svg>'}
function bars(values,at=-1){
 const mx=Math.max(...values,1)
 return '<div class="chart">'+values.map((v,j)=>'<i title="'+Number(v)+'" style="height:'+Math.max(2,95*v/mx)+'%;background:'+(j===at?'#ee8639':j>at&&at>=0?'#d8e2fb':'#3263ef')+'"></i>').join('')+'</div>'
}
function stats(logs){
 const week=logs.filter(x=>Date.now()-x.time<604800000)
 return '<div class="summary">'+[['近 7 天训练',new Set(week.map(x=>x.sessionKey)).size+' 次'],['完成组数',week.length+' 组'],['累计动作',week.reduce((a,x)=>a+x.n,0)+' 次']].map(([k,v])=>'<div><small>'+k+'</small><strong>'+v+'</strong></div>').join('')+'</div>'
}
function library(){
 html('<h1>动作库</h1><small>5 个动作　·　实拍分解与视觉计数</small>'+plans.map(([n,m],i)=>`<button class="item" id="pick${i}"><img class="thumb" src="${photo(i)}"><span><b>${n}</b><small>${m}</small><small>${i===1||i===2?'自重':'哑铃'}　·　${i>=3?'正面':'侧面'}拍摄</small></span> 〉</button>`).join('')+'<small>实拍图来自 Free Exercise DB · yuhonas</small><details style="overflow-wrap:anywhere"><summary>视频与授权</summary>'+lessonCredits()+'</details>')
 plans.forEach((_,i)=>click('pick'+i,()=>choose(i)))
}
function progressPage(selected=id,days=30){
 html('<small>'+esc(store.who)+' · 本机档案</small>'+ProgressPanel(mine(),store.who,selected,days,plans,figure,bars))
 $('period34').onchange=()=>progressPage(selected,+$('period34').value)
 $('move34').onchange=()=>progressPage(+$('move34').value,days)
 root.querySelectorAll('[data-muscle]').forEach(b=>b.onclick=()=>progressPage(+b.dataset.muscle,days))
 click('train34',()=>choose(selected))
}
function portable(){
 return {schema:'sm2',logs:mine().map(({clipId,...x})=>x)}
}
function restore(data){
 if(data.schema!=='sm2'||!Array.isArray(data.logs)||data.logs.length>10000)throw Error()
 const ok=(n,a,b)=>typeof n==='number'&&n>=a&&n<=b
 const restored=data.logs.map(x=>{
 if(!Number.isInteger(x.id)||!ok(x.id,0,4)||!ok(x.n,1,50)||!ok(x.goal,1,50)||!ok(x.kg,0,300)||!ok(x.time,0,Date.now()+86400000)||!ok(x.sessionKey,0,1e15)||!(x.index==null||ok(x.index,0,100))||!(x.rpe==null||ok(x.rpe,6,20))||!ok(x.set,1,12)||!Array.isArray(x.rows)||x.rows.length>50||x.rows.some(r=>r.trace!=null&&(!Array.isArray(r.trace)||r.trace.length>165||r.trace.some(v=>!Array.isArray(v)||v.length!==5||!ok(v[0],0,16000)||!ok(v[1],0,180)||v.some(z=>z!==null&&!Number.isFinite(z)))))||x.rows.some(r=>!ok(r.up,0,16)||!ok(r.down,0,16)||!ok(r.rom,0,180)))throw Error()
 return {...x,clipId:undefined,imported:true,who:store.who}
 })
 let seen=new Set(mine().map(x=>x.time))
 if(!confirm('将 '+restored.length+' 组记录合并到 '+store.who+'？同时间记录跳过。'))return
 const old=store.logs
 store.logs=old.concat(restored.filter(x=>{if(seen.has(x.time))return false;seen.add(x.time);return true})).sort((a,b)=>b.time-a.time)
 if(!save()){store.logs=old;return}tab(3)
}
function syncButtons(){
 const web=location.hostname==='127.0.0.1'&&!window.MobileHost
 $('dataTools').innerHTML='<div class="line"><button id="backup">导出记录</button><button id="restore">导入记录</button></div><input hidden type="file" accept=".json" id="localFile" style="display:none">'+(web?'<details><summary>本机 SQLite 备份</summary><div class="line"><button id="put">保存</button><button id="get">合并</button><button id="drop">清除</button></div>仅限本浏览器及当前昵称，清除站点数据将丢失访问凭据。</details>':'')+'<small>JSON 文件含个人训练数据，请妥善保管。</small>'
 click('backup',()=>saveFile('Training-'+Date.now()+'.json',JSON.stringify(portable())))
 click('restore',()=>$('localFile').click())
 $('localFile').onchange=async e=>{try{let f=e.target.files[0];if(!f||f.size>4000000)throw Error();restore(JSON.parse(await f.text()))}catch{alert('请选择本应用导出的有效 JSON（4 MB 内）')}}
 if(web)for(const [k,method] of [['get','GET'],['put','PUT'],['drop','DELETE']])click(k,async()=>{
 try{
 const key='archive-'+store.who
 if(k!=='get'&&!confirm(k==='drop'?'删除本机后端副本？':'以当前记录替换后端副本？'))return
 const token=localStorage.getItem(key)||Array.from(crypto.getRandomValues(new Uint8Array(24)),x=>x.toString(16).padStart(2,'0')).join('')
 localStorage.setItem(key,token)
 const res=await fetch('/api/trainer',{method,headers:{'x-training-key':token},body:k==='put'?JSON.stringify(portable()):undefined})
 if(!res.ok)throw Error()
 if(k==='get')restore(await res.json());else alert('已完成')
 }catch{alert('没有可用备份或本机服务不可用')}})
}
function diagram(){
 const pt=(p,l,d)=>[p[0]+l*Math.cos(d*Math.PI/180),p[1]+l*Math.sin(d*Math.PI/180)]
 const frames=Array.from({length:41},(_,k)=>{
 const a=(1-Math.cos(k*Math.PI/20))/2
 let shoulder=[61,33],hip=[61,82],knee=[98,82],foot=[98,120],elbow=pt(shoulder,31,85),hand=pt(elbow,30,78-133*a),head=[61,17]
 if(id===1){
 foot=[151,114];shoulder=[32,55+31*a];hip=[(shoulder[0]+151)/2,(shoulder[1]+114)/2];head=pt(shoulder,17,202-10*a);hand=[32,114];elbow=[32+Math.sqrt(900-((114-shoulder[1])/2)**2),(114+shoulder[1])/2]
 }
 if(id===2){
 foot=[78,121];knee=pt(foot,37,-90+24*a);hip=pt(knee,39,-90-94*a);shoulder=pt(hip,48,-90+30*a);head=pt(shoulder,16,-90+20*a);elbow=pt(shoulder,30,70-70*a);hand=pt(elbow,30,75-75*a)
 }
 if(id===3){shoulder=[61,70];head=[61,54];hip=[61,115];knee=[100,115];foot=[100,149];elbow=pt(shoulder,31,-78*a);hand=pt(elbow,29,-90)}
 if(id===4){elbow=pt(shoulder,31,85-85*a);hand=pt(elbow,31,90-84*a);knee=[61,104];foot=[61,124]}
 return [ [shoulder,hip,knee,foot],[shoulder,elbow,hand],head,hand,elbow ]
 })
 const anim=(attr,vals)=>'<animate attributeName="'+attr+'" values="'+vals.join(';')+'" dur="4s" repeatCount="indefinite"/>'
 const dot=(i,r,color)=>'<circle r="'+r+'" fill="'+color+'">'+[0,1].map(j=>anim(['cx','cy'][j],frames.map(f=>f[i][j].toFixed(1)))).join('')+'</circle>'
 return '<svg width="100%" height="128" viewBox="0 0 170 '+(id===3?155:132)+'"><path d="M8 128H162" stroke="#6896cc" stroke-dasharray="3 5"/>'+[0,1].map(j=>'<polyline fill="none" stroke="'+(j?'#96f6cb':'#a9c9fb')+'" stroke-width="9" stroke-linejoin="round" stroke-linecap="round">'+anim('points',frames.map(f=>f[j].map(p=>p.map(n=>n.toFixed(1)).join(',')).join(' ')))+'</polyline>').join('')+dot(2,11,'#fff')+dot(3,[0,3,4].includes(id)?8:5,'#fff')+dot(4,4,'#0b506a')+'</svg>'
}
let keepPictures=false,frames=[],pendingFrames=[],pictureAt=0,cachePromise
function frameDb(){
 return cachePromise??=new Promise((resolve,reject)=>{
 const req=indexedDB.open('SMPrivateClips',1)
 req.onupgradeneeded=()=>req.result.createObjectStore('frames')
 req.onerror=()=>reject(req.error)
 req.onsuccess=()=>resolve(req.result)
 })
}
async function clipsDB(method,key,body){
 const db=await frameDb()
 return new Promise((resolve,reject)=>{
 const tx=db.transaction('frames',method==='get'?'readonly':'readwrite'),s=tx.objectStore('frames')
 const req=method==='put'?s.put(body,key):s[method](key)
 tx.oncomplete=()=>resolve(req.result);tx.onabort=()=>reject(tx.error)
 })
}
function grab(t,v){
 if(!keepPictures||t-pictureAt<.2||!v.videoWidth)return
 pictureAt=t
 const c=document.createElement('canvas')
 c.width=288;c.height=Math.round(288*v.videoHeight/v.videoWidth)
 const ctx=c.getContext('2d')
 ctx.drawImage(v,0,0,c.width,c.height)
 ctx.drawImage($('bones'),0,0,c.width,c.height)
 try{frames.push([Math.round(1000*t),c.toDataURL('image/jpeg',.68)]);if(frames.length>80)frames.shift()}catch{keepPictures=false;$('notice').textContent='关键帧不可用，仅保存轨迹。'}
}
function comparison(rows,id){
 const a=MotionLab.inspect(rows,id)
 if(!a)return ''
 const labels=['发力','下放']
 return a.drift.every(x=>x==null)?'轨迹对照待采集':a.drift.map((x,i)=>labels[i]+' '+(x==null?'—':x+'°')).join('　')
}
function report32(rows,id){
 const a=MotionLab.inspect(rows,id)
 if(!a)return ''
 const valid=rows.filter(x=>x.down>=.8&&x.rom>=.8*rows.slice(0,3).map(y=>y.rom).sort((x,y)=>x-y)[1]).length
 return '<section class="insight32"><small>本组分析　/　'+rows.length+' 次</small><h3>'+(a.cue||'观察动作节奏与幅度')+'</h3>'+
 (rows.length>=3?'<p>幅度与下放时长达标　<b>'+valid+' / '+rows.length+'</b></p><small>幅度至少为前三次中位数的 80%，下放至少 0.8 秒。仅作组内对照。</small>':'')+
 '<p>末次轨迹偏差　<b>'+comparison(rows,id)+'</b></p><small>DTW 分别对齐两阶段，与本组前三次比较。偏差小仅表示轨迹相似。</small>'+
 '<p>肌电 · '+a.emg+'</p><div class="channels32">'+a.coverage.map((v,i)=>'<span class="'+(v&&!(i===0&&a.emg==='接触异常')?'ok32':'')+'">'+['肌电','惯性','形变'][i]+' '+(i===0&&a.emg==='接触异常'?'异常':v?'已采集':'不足')+'</span>').join('')+'</div></section>'
}
let phaseStream=new PhaseNet.Stream(),samples=[],clipTimer,trace=[],lastUi=0,shareKey=null,posting=false,lastWall=0,showReplay=null
function figure(k){
 const muscles=[['BICEPS'],['CHEST','TRICEPS'],['QUADRICEPS'],['FRONT_DELTOIDS','TRICEPS'],['FRONT_DELTOIDS']][k]
 return '<div class="skeleton"><svg viewBox="0 0 100 200">'+Object.entries(MusclePaths).map(([m,ar])=>ar.map(a=>'<polygon '+(muscles.includes(m)?'class="muscle" fill="#cffb73"':'fill="#689387"')+' points="'+a+'"/>').join('')).join('')+'</svg><span>目标肌群示意</span></div>'
}
function light(a){
 root.querySelectorAll('.muscle').forEach(m=>m.setAttribute('fill',a==null?'#84a99e':'hsl('+(88-60*Math.min(1,Math.max(0,a)))+',94%,66%)'))
}
function spark(a,c,j=a.length-1){
 const valid=a.filter(Number.isFinite)
 if(!valid.length)return '<div class="hint">暂无有效数据</div>'
 const high=Math.max(...valid),low=Math.min(...valid),x=i=>i*280/Math.max(1,a.length-1),y=v=>47-40*(v-low)/Math.max(.01,high-low)
 let line=a.map((v,i)=>Number.isFinite(v)?(Number.isFinite(a[i-1])?'L':'M')+x(i).toFixed(1)+' '+y(v).toFixed(1):'').join('')
 return '<svg class="spark" viewBox="0 0 280 54" preserveAspectRatio="none"><path d="M0 12H280M0 28H280M0 44H280" stroke="#ffffff17"/><path d="'+line+'" fill="none" stroke="'+c+'" stroke-width="2" stroke-linejoin="round"/><path d="M'+x(j)+' 0v54" stroke="#ffffff88" stroke-dasharray="3 3"/>'+(Number.isFinite(a[j])?'<circle cx="'+x(j)+'" cy="'+y(a[j])+'" r="3.4" fill="'+c+'"/>':'')+'</svg>'
}
function graph(label,a,color,unit,i=a.length-1){
 return '<div class="trace"><div class="flex"><span>'+label+'</span><b style="color:'+color+'">'+(Number.isFinite(a[i])?a[i].toFixed(unit==='°'?0:1):'—')+' '+unit+'</b></div>'+spark(a,color,i)+'</div>'
}
function week(){
 const logs=mine()
 return '<div class="week">'+Array.from({length:7},(_,j)=>{
 const z=new Date();z.setDate(z.getDate()+j-6)
 return '<div>'+'日一二三四五六'[z.getDay()]+'<b class="'+(j===6?'here ':'')+(logs.some(x=>new Date(x.time).toDateString()===z.toDateString())?'hit':'')+'">'+z.getDate()+'</b></div>'
 }).join('')+'</div>'
}
function charts(a,k,personal){
 const q=$('chartView'),dr=a[k],d=dr.data
 if(!d.length)return
 clearInterval(clipTimer)
 let n=0,playing=false
 q.innerHTML='<div class="flex"><h3>'+esc(dr.title)+'</h3><span class="phaseTag" id="segName"></span></div><p class="desc">'+(personal?'个人轨迹 · '+esc(dr.source):'研究记录　/　'+esc(dr.source))+'</p><div class="rowspan"><div id="graphs"></div>'+figure(dr.id)+'</div><div id="phaseNet" class="desc"></div><div class="rail" id="rail"></div><div class="flex"><small id="elapsed"></small><small id="length"></small></div><input type="range" aria-label="回放位置" id="scrub" min="0" value="0" max="'+(d.length-1)+'"><div class="line"><button id="backRep">上一次</button><button class="go" id="playRep">播放</button><button id="nextRep">下一次</button></div><p class="desc" id="explain"></p>'
 if(dr.pictures?.length)$('graphs').insertAdjacentHTML('beforebegin','<img id="past" style="grid-column:1/-1;width:100%;height:146px;background:#0a221c;border-radius:10px;object-fit:contain" alt="本机关键帧">')
 const time=i=>d[i][0],ph=i=>time(i)<dr.turn?0:time(i)<dr.end?1:2
 const tags=dr.id===1||dr.id===2?['下放','发力','间歇']:['发力','下放','间歇']
 const fields=personal?[[1,'关节角','#cefb79','°'],[2,'肌电 RMS','#7ee4ea','μV'],[3,'角速度','#ffbc75','°/s'],[4,'形变','#c1b4fa','ADC']]:[[1,'肌电 RMS','#d2ff79','μV'],[2,'角速度','#89e8ee','°/s'],[3,'形变','#ffbe7d','ADC']]
 const channels=fields.filter(([c])=>d.some(r=>Number.isFinite(r[c])))
 const peak=Math.max(...d.map(r=>r[1]||0),1)
 $('rail').innerHTML=tags.map((t,j)=>{const l=d.filter((_,i)=>ph(i)===j).length;return l?'<button data-s="'+j+'" style="flex:'+l+'">'+t+'</button>':''}).join('')
 $('length').textContent=(time(d.length-1)/1000).toFixed(2)+' s'
 $('explain').textContent=dr.note
 function draw(){
 if($('past'))$('past').src=dr.pictures.reduce((best,f)=>Math.abs(f[0]-time(n))<Math.abs(best[0]-time(n))?f:best)[1]
 $('graphs').innerHTML=channels.map(([c,label,color,u])=>graph(label,d.map(r=>r[c]),color,u,n)).join('')
 $('segName').textContent=tags[ph(n)]
 $('elapsed').textContent=(time(n)/1000).toFixed(2)+' s'
 $('phaseNet').textContent=personal?'颜色随动作行程变化 · 不代表肌力':'TCN 折外预测　'+['间歇','发力','下放'][d[n][4]]+'　/　上方为计划分段'
 $('scrub').value=n
 for(let b of $('rail').children)b.classList.toggle('hot',+b.dataset.s===ph(n))
 light(personal?(dr.id>=3?d[n][1]/180:1-d[n][1]/180):d[n][1]/peak)
 }
 function halt(){clearInterval(clipTimer);playing=false;$('playRep').textContent='播放'}
 for(let b of $('rail').children)b.onclick=()=>{halt();n=d.findIndex((_,i)=>ph(i)===+b.dataset.s);draw()}
 $('scrub').oninput=()=>{halt();n=+$('scrub').value;draw()}
 click('playRep',()=>{
 if(playing){halt();return}
 if(n===d.length-1)n=0
 let start=performance.now()-time(n);playing=true;$('playRep').textContent='暂停'
 clipTimer=setInterval(()=>{while(n<d.length-1&&time(n+1)<=performance.now()-start)n++;draw();if(n===d.length-1)halt()},40)
 })
 $('backRep').disabled=k===0;$('nextRep').disabled=k===a.length-1
 click('backRep',()=>charts(a,k-1,personal));click('nextRep',()=>charts(a,k+1,personal))
 draw()
}
async function replay(x){
 let pics=[];if(x?.clipId)try{pics=(await clipsDB("get",x.clipId))||[]}catch{}
 stop();$('nav').style.display='flex'
 const clips=x.rows.map((r,i)=>({title:plans[x.id][0]+' · 第 '+(i+1)+' 次',pictures:pics[i],source:recordTitle(x),turn:Math.round((x.id===1||x.id===2?r.down:r.up)*1000),end:1e8,id:x.id,data:r.trace||[],note:'发力 '+r.up.toFixed(2)+' s　下放 '+r.down.toFixed(2)+' s　幅度 '+Math.round(r.rom)+'° · 轨迹对照 '+comparison(x.rows.slice(0,i+1),x.id)})).filter(a=>a.data.length)
 html('<div class="flex"><h3>分段回放</h3><button class="chip" id="backData">返回</button></div><section class="panel3" id="chartView"></section><small>点击阶段跳转，拖动时间轴复查。各通道独立缩放。</small>')
 click('backData',()=>tab(3))
 if(clips.length)charts(clips,0,true)
}
function emit(a,device){
 if(!shareKey||posting)return
 posting=true
 fetch('/api/live',{method:'POST',headers:{'x-live':shareKey},body:JSON.stringify([id,seg.state,a,rows.length,trend(rows)?.index??null,device?.rms,device?.speed,device?.flex,id===0?device?.phase:null])}).catch(()=>{}).finally(()=>posting=false)
}
let qualityAt=-Infinity,qualityNow=null
let collectPose=false,poseRows=[],poseStart=0
function live(a,t,p){
 if(t-lastUi<.095)return
 lastUi=t
 let d=null
 try{d=phaseStream.update(typeof recording!=='undefined'&&recording?session:null)}catch{phaseStream.reset()}
 a=Number.isFinite(a)?Math.round(a):null
 const z=[Math.round(t*1000),a,d?.rms??null,d?.speed??null,d?.flex??null]
 trace.push(z);if(trace.length>165)trace.shift()
 if(!$('tele'))return
 let chunk=trace.slice(-55)
 const phases=['间歇','发力','下放']
 const vision=Number.isFinite(a)?phases.indexOf(seg.label):-1
 if(!d){qualityAt=-Infinity;qualityNow=null}
 else if(t-qualityAt>=.5){
  qualityAt=t;qualityNow=null
  try{qualityNow=SMQuality.read(session,1)}catch{}
 }
 const gate=Coaching.gate(d,qualityNow)
 const sensorPhase=[0,3,4].includes(id)?gate.phase:null
 const fusion=MotionLab.combine(vision,sensorPhase)
 if(collectPose&&poseRows.length<3600&&p.length===33){
  poseRows.push({ms:Math.round((t-poseStart)*1000),joints:p.map(k=>[k.x,k.y,k.z,k.visibility]),
   sensor:d?[d.ms,d.rms,d.speed,d.flex]:null,vision,sensorPhase})
 }
 // Push-ups and squats have no corresponding training sessions.
 const research=gate.text?' · '+gate.text:Number.isInteger(sensorPhase)?' · 臂带 '+phases[sensorPhase]:''
 $('tele').innerHTML=graph('关节轨迹',chunk.map(v=>v[1]),'#cef977','°')+(d?graph('肌电 RMS',chunk.map(v=>v[2]),'#7ae8e8','μV')+'<small>角速度 '+d.speed+'°/s · 形变 '+d.flex+' ADC '+research+'</small>':'<small>视觉模式 · 三路臂带数据未就绪</small>')
 if($('fusion'))$('fusion').textContent=fusion
 light(a==null?null:(id>=3?a/180:1-a/180));emit(a,gate.text?null:d)
}
function lesson(){
 const li=[5,null,null,6,7][id],panel=$('lesson')
 if(!panel.hidden){panel.hidden=true;panel.innerHTML='';return}
 panel.hidden=false
 panel.innerHTML='<div class="flex"><h3>'+name()+' · 教学</h3><button id="closeLesson" class="chip">收起</button></div><video controls playsinline muted loop id="tutorial"></video><div class="line"><button class="chip" id="guide">动作节奏</button>'+(li?'<button id="real" class="chip">真人参考</button>':'')+'<button id="offline" class="chip">保存离线课</button></div><p>'+plans[id][2]+'</p><div class="pair"><img src="'+photo(id,0)+'"><img src="'+photo(id)+'"></div><small id="credits"></small>'
 const video=$('tutorial')
 function change(k){video.src=Lessons[k];video.play().catch(()=>{});$('credits').textContent=(k>=5?'真人参考 · '+(id===0?'站姿哑铃弯举，仅参考肘部轨迹。':'')+'Goulart / wger · CC BY-SA 4.0 · 已缩放、转码。':'节奏示意 · 发力和下放各约 2 秒。')+' 图片来自 Free Exercise DB。'}
 click('guide',()=>change(id));if(li)click('real',()=>change(li))
 click('closeLesson',lesson)
 click('offline',()=>{
 const k=video.src===Lessons[id]?id:li
 saveFile('SmartMuscle-'+id+'-lesson.html','<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><h2>'+name()+'</h2><video style="width:100%" controls loop playsinline src="'+Lessons[k]+'"></video><p>'+plans[id][2]+'</p>'+lessonCredits(),'text/html')
 })
 change(li??id)
}
function lessonCredits(){return '<p>Goulart / wger · CC BY-SA 4.0 · 缩放转码 · https://creativecommons.org/licenses/by-sa/4.0/</p>'+VideoCredits.map(v=>'<p>'+v.video+'</p>').join('')}

function home(){
 const suggestion=Coaching.plan(mine(),store.who,id)
 const recentReplay=mine().find(x=>x.id===id&&x.rows.some(r=>r.trace?.length))
 cfg=store.configs[key()]||{sets:2,reps:8,kg:0,rest:120,side:2}
 
 html(`${week()}<div class="flex"><h3>今日训练</h3><button id="change">切换动作　↗</button></div>
 <div class="cover"><img src="${photo(id)}"><span class="tag">●　${id===1||id===2?'自重':'哑铃'}训练</span><h1>${name()}</h1><small>${plans[id][1]}</small><br><small id="estimate"></small><button class="startBtn" id="start">开始视觉训练 <span aria-hidden="true">→</span></button><button class="watch" id="teach">▷　教学</button></div>
 <section id="lesson" hidden></section>
 <div class="line2"><button id="demo" class="quick"><span>${recentReplay?'上次回放':'个人表现'}<small>${recentReplay?plans[recentReplay.id][0]+' · '+recentReplay.n+' 次':'肌群分布与体能变化'}</small></span>${icon(2)}</button><button id="toProfile" class="quick"><span>训练档案<small>${esc(store.who.slice(0,7))} · ${mine().length} 组</small></span>${icon(3)}</button></div>
 <div id="guide34"><small>${esc(store.who)} · 今日建议</small>
 ${suggestion.blocked?'':`<h3>${suggestion.sets} 组 × ${suggestion.reps} 次　·　${suggestion.kg?suggestion.kg+' kg':id===1||id===2?'自重':'轻负荷起步'}</h3><small>发力 2 秒　下放 2 秒　组间 ${suggestion.rest} 秒</small>`}
 <p>${suggestion.reason}</p>${suggestion.blocked?'':'<button id="use34" class="full">采用建议并检查计划</button>'}</div>
 <section class="planbox"><div class="flex"><h3>本次计划</h3><span class="pill" id="duration"></span></div>
 <div class="line" style="margin:12px 0">${[['sets','组数',1,12],['reps','每组次数',1,50],['kg','负重 kg',0,300],['rest','休息 秒',15,600]].map(([k,l,min,max])=>`<label>${l}<input type="number" id="${k}" value="${cfg[k]}" min="${min}" max="${max}" step="${k==='kg'?0.1:1}"></label>`).join('')}</div>
 <label class="opt"><input type="checkbox" id="collectPose">可选数据导出 · 33 点骨架与臂带摘要（每组最多 3600 帧，需在保存前自行导出）</label><details><summary>拍摄设置 · 侧别与镜头</summary><div class="line"><label>入镜侧<select id="side"><option>左侧</option><option>右侧</option><option>自动识别</option></select></label><label>摄像头<select id="face"><option>前置</option><option>后置</option></select></label></div><label class="opt"><input type="checkbox" id="captureFrames">保存本次训练关键帧（本机）</label><small>默认关闭。开启后每秒最多保留 5 张画面，与训练档案同时删除，不进入 JSON 备份。共用本机的用户可见。</small></details>
 <div class="cue" id="plan"></div>
 <button class="full" id="manual">手动记录 · 无摄像头</button></section>
 ${stats(mine())}<details><summary>训练安全与设备说明</summary><small>默认计划仅作参考，按舒适能力调整。疼痛、眩晕或失控立即停止。相机在本机分析，默认不保存画面。臂带请先在连接设备中开始采集并建立同负荷参考，训练结束后返回该页停止采集。</small></details>`)
 $('side').selectedIndex=cfg.side;$('face').selectedIndex=face==='user'?0:1
 function plan(){
 const count=+$('sets').value,reps=+$('reps').value
 $('estimate').textContent=count+' 组 × '+reps+' 次'
 $('duration').textContent='预计 '+format(Math.max(0,count*reps*4+(count-1)*Number($('rest').value)))+' '
 
 const match=mine().find(x=>x.id===id&&x.kg===Number($('kg').value))
 $('plan').textContent=match?'同负重上次完成 '+match.n+' 次 · '+recommend(match):'当前负重暂无记录，优先保证舒适幅度，预留余力。'
 }
 for(let k of ['kg','sets','reps','rest'])$(k).oninput=plan;plan()
 if($('use34'))click('use34',()=>{
  for(const k of ['sets','reps','kg','rest'])$(k).value=suggestion[k]
  plan();$('use34').textContent='已应用，可继续调整';$('sets').scrollIntoView({block:'center'})
 })
 click('change',()=>tab(1));click('teach',lesson);click('demo',()=>recentReplay?replay(recentReplay):tab(2));click('toProfile',()=>tab(3))
  for(const k of ['start','manual'])click(k,()=>{
 const next={}
 for(const f of ['kg','sets','reps','rest']){if(!$(f).value||!$(f).checkValidity()){$('notice').textContent='请检查训练参数及范围';return}next[f]=Number($(f).value)}
 $('notice').textContent='';next.side=$('side').selectedIndex;face=$('face').selectedIndex?'environment':'user';store.configs[key()]=cfg=next;save()
 collectPose=k!=='manual'&&$('collectPose').checked
 keepPictures=k!=='manual'&&$('captureFrames').checked;manual=k==='manual';set=1;done=[];sessionKey=Date.now();begin()
 })
}
function recommend(x){
 if(x.recovery==='pain')return '本次训练停止。若不适持续或加重，请及时就医。'
 if(x.recovery==='tired')return '尚未恢复，先休息。下一次训练前重新评估状态。'
 if(x.backfill&&!x.rpe)return '已记录完成量，未填写用力感。'
 if(x.rpe<17&&x.rows?.slice(-3).filter(r=>r.emg===true).length>=2)return '多次出现肌电疲劳线索，请延长休息，恢复后再评估。'
 
 return x.rpe>=17?'用力感很高，先恢复，下一次考虑减少负荷。':x.n<x.goal||x.index>=20?'先保持或降低难度，检查动作幅度与节奏。':'优先保持动作稳定，有余力再调整次数。'
}
function sensor(){
 try{
 if(!recording||!Number.isFinite(session.last.emg?.arrival_wall)||session.source!=='device'||!session.last.emg||Date.now()-session.last.emg.arrival_wall>1200)return null
 const w=session.windows.at(-1)
 if(!w||session.cursor-w.t1>750||!session.baseline||session.config.fatigueEnabled===false)return null
 return !!session.fatigueEvent&&session.cursor-session.fatigueEvent.t1<900
 }catch{return null}
}
const visionCoach=new Coaching.Vision()
 let formAlerts=0,lastAlert=-Infinity,latencies=[],actualRest=null
 const coach=new MotionLab.PoseCoach()
function begin(){
 qualityAt=-Infinity;qualityNow=null;coach.reset();visionCoach.reset();formAlerts=0;lastAlert=-Infinity;latencies=[]
 actualRest=done.length?Math.round((Date.now()-done.at(-1).time)/1000):null
 poseRows=[];poseStart=performance.now()/1000
 stop();frames=[];pendingFrames=[];pictureAt=0;trace=[];phaseStream.reset();lastUi=0;rows=[];sideLock=null;seg=new Segment(id);started=Date.now();$('nav').style.display='none';$('lab').disabled=true
 html(`<div class="line"><h3>${name()}</h3><small>第 ${set} / ${cfg.sets} 组 · ${cfg.kg} kg</small></div>
 <section class="hero liveBox"><div class="line"><div>完成<strong id="count">0 / ${cfg.reps}</strong></div><div>本组<strong id="timer">0:00</strong></div><div>疲劳线索<strong id="idx">—</strong></div></div>
 ${manual?'':'<div class="poseBox"><div id="view"><video muted playsinline id="vid"></video><canvas id="bones"></canvas></div>'+figure(id)+'</div><div id="angle">准备相机…</div><div id="posture"></div><div id="vision34"></div><div id="fusion"></div><div>目标肌群 · '+plans[id][1]+'（颜色随关节角变化，非实测肌力）</div><div id="tele"></div>'}</section>
 <div class="cue" id="cue" aria-live="polite">${manual?'按实际完成次数记录。':'请让关节完整入镜，保持起始姿势。'}</div>
 <div class="line tools">${manual?'<button id="minus">撤销一次</button><button class="go" id="plus">完成一次</button>':'<button id="pause">暂停</button><button id="speak">语音关</button>'}<button class="go" id="finish">结束本组</button></div>
 <button class="full" id="quit">放弃本组</button>
 ${!manual&&location.hostname==='127.0.0.1'&&!window.MobileHost?'<button class="full" id="mirror">在本机打开实时观察端</button>':''}
 <section id="stats">${manual?'手动模式只记录组数、次数和用力感。':'前 3 次建立本组参考，第 6 次起显示角速度与幅度变化。'}</section>
 <small>人体图颜色随关节行程变化，不是肌力。疲劳线索分 0–100 反映发力角速度与幅度下降，主动放慢也会升高。肌电另列，仅作疲劳线索，不能代表肌力或疲劳百分比。</small>`)
 if($('mirror'))click('mirror',async()=>{
 const target=window.open('about:blank','smView','popup,width=850,height=660')
 try{
 if(!target)throw Error()
 const r=await fetch('/api/live/new',{method:'POST',headers:{'x-local':'yes'}})
 const key=await r.text()
 if(!r.ok||!/^[0-9a-f]{48}$/.test(key)||!$('mirror'))throw Error()
 shareKey=key;target.location.replace('/dashboard.html#'+key)
 $('mirror').textContent='观察端已打开 · 请将训练页保持在前台';$('mirror').disabled=true
 }catch{target?.close();alert('需要本机 Node 服务与弹窗权限')}})
 click('quit',()=>{if(!rows.length||confirm('放弃本组未保存的数据？'))tab(0)})
 click('finish',()=>{if(rows.length)review();else $('cue').textContent='还没有完成动作，可放弃本组切换手动模式。'})
 if(manual){
 click('plus',()=>add({}));click('minus',()=>{rows.pop();update()});playing=true
 }else{
 $('speak').textContent=voice?'语音开':'语音关'
 click('speak',()=>{voice=!voice;$('speak').textContent=voice?'语音开':'语音关';if(voice)say('语音开启');else window.speechSynthesis?.cancel()})
 click('pause',()=>{if(playing){stop();seg.reset();$('pause').textContent='继续';$('angle').textContent='已暂停'}else openCam()})
 openCam()
 }
 tick()
}
function tick(){clearInterval(clock);clock=setInterval(()=>{if($('timer'))$('timer').textContent=format((Date.now()-started)/1000)},500)}
function format(s){return Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0')}
function say(s){if(voice&&window.speechSynthesis){speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(s);u.lang='zh-CN';speechSynthesis.speak(u)}else if(voice&&$('speak'))$('speak').textContent='设备无语音'}
async function openCam(){
 const run=++seq,v=$('vid');$('pause').disabled=true
 try{
 const cam=await navigator.mediaDevices.getUserMedia({video:{facingMode:face,width:{ideal:640},height:{ideal:480}},audio:false})
 if(run!==seq){cam.getTracks().forEach(x=>x.stop());return}
 stream=cam;v.srcObject=cam;await v.play()
 if(run!==seq)return
 $('angle').textContent='加载离线姿态模型…'
 if(!model){
 const {PoseLandmarker,FilesetResolver}=await import('./vision_bundle.mjs')
 model=await PoseLandmarker.createFromOptions(await FilesetResolver.forVisionTasks('wasm'),{baseOptions:{modelAssetPath:'pose.task'},runningMode:'VIDEO',numPoses:1})
 }
 if(run!==seq)return
 playing=true;lastTime=-1;$('pause').disabled=false;$('pause').textContent='暂停';tick()
 function loop(){
 if(run!==seq)return
 try{if(v.readyState>=2&&lastTime!==v.currentTime){lastTime=v.currentTime;const t0=performance.now();frame(model.detectForVideo(v,t0).landmarks[0]||[],v);latencies.push(performance.now()-t0)}}
 catch(e){fail(e);return}
 if(run===seq)raf=requestAnimationFrame(loop)
 }
 loop()
 }catch(e){if(run===seq)fail(e)}
}
function fail(e){stop();$('angle').textContent='相机或模型不可用 · '+e.message;$('pause').disabled=false;$('pause').textContent='重试';$('cue').textContent='检查相机权限和系统 WebView，或返回选择手动记录。'}
let sideLock=null
function frame(p,v){
 let joints=[[11,13,15],[11,13,15],[23,25,27],[11,13,15],[23,11,13]][id]
 const conf=k=>Math.min(...joints.map(i=>p[i+k]?.visibility||0))
 if(cfg.side===2&&seg.state===0&&(!rows.length||sideLock===null))sideLock=conf(1)>conf(0)?1:0
 const side=cfg.side===2?sideLock:cfg.side,ids=joints.map(i=>i+side)
 const c=$('bones'),ctx=c.getContext('2d');c.width=v.videoWidth;c.height=v.videoHeight
 const ok=ids.every(i=>p[i]?.visibility>=.65&&p[i].x>=0&&p[i].x<=1&&p[i].y>=0&&p[i].y<=1)
 const pts=ids.map(i=>[p[i]?.x*c.width,p[i]?.y*c.height])
 const a=ok?joint(...pts):NaN,r=seg.step(a,performance.now()/1000)
 live(a,performance.now()/1000,p);if(!Number.isFinite(a)){coach.reset();visionCoach.reset();$('vision34').textContent='';$('posture').textContent='';$('angle').textContent='关节不可见 · 调整入镜侧或机位';return}
 const feedback=coach.step(id,p,side,c.width,c.height,performance.now())
 const message=visionCoach.step(id,p,performance.now())
 $('vision34').textContent=message
 const warning=feedback.marks?feedback.text:message.includes('后仰')?message:null
 if(warning&&performance.now()-lastAlert>6000){
  lastAlert=performance.now();formAlerts++;say(warning)
 }
 $('posture').textContent='视觉估计 · '+feedback.text
 for(let pair of [[11,12],[23,24],[11,23],[12,24],[11,13],[13,15],[12,14],[14,16],[23,25],[25,27],[24,26],[26,28]]){
 if(pair.every(i=>p[i]?.visibility>=.65)){ctx.beginPath();ctx.strokeStyle='#fff9';ctx.lineWidth=2;pair.forEach(i=>ctx.lineTo(p[i].x*c.width,p[i].y*c.height));ctx.stroke()}
 }
 ctx.strokeStyle='#56ffd2';ctx.lineWidth=5;ctx.beginPath();pts.forEach(x=>ctx.lineTo(...x));ctx.stroke()
 for(let x of pts){ctx.fillStyle='white';ctx.beginPath();ctx.arc(...x,6,0,7);ctx.fill()}
 for(const [x,y] of feedback.marks||[]){
  ctx.strokeStyle='#ff9b38';ctx.lineWidth=5;ctx.beginPath();ctx.arc(x,y,Math.max(14,c.width*.025),0,Math.PI*2);ctx.stroke()
 }
 $('angle').textContent=(side?'右':'左')+['肘','肘','膝','肘','肩'][id]+'角 '+Math.round(a)+'°　'+seg.label
 grab(performance.now()/1000,v)
 if(r){
 let q=null
 try{if(typeof recording!=='undefined'&&recording)q=SMQuality.read(session,r.up+r.down)}catch{}
 const start=Math.round((r.t-r.up-r.down)*1000)
 const clip=trace.filter(v=>v[0]>=start&&v[1]!=null).map(([ms,...v])=>[ms-start,...v])
 pendingFrames.push(frames.filter(([m])=>m>=start).map(([m,f])=>[m-start,f]))
 frames=[]
 let mdf=null
 try{const w=session.windows.at(-1);if(recording&&session.source==='device'&&q?.score<.5&&session.cursor-w.t1<750&&Number.isFinite(w.mdf))mdf=w.mdf}catch{}
 add({...r,mdf,trace:clip,emg:q?.score<.5?sensor():null,q})
 }
}
function add(r){rows.push(r);update();if(rows.length>=cfg.reps){say('本组完成，请休息');review()}}
function update(){
 $('count').textContent=rows.length+' / '+cfg.reps
 if(manual)return
 const r=rows.at(-1),t=trend(rows)
 $('idx').textContent=t?t.index+' / 100':rows.length+'/6 次'
 const result=MotionLab.inspect(rows,id)
 const delta=Coaching.feedback(rows)
 const cue=(r.q?.score>=.5?'请检查电极，暂停肌电判断。':delta?.cue)||result.cue||(result.emg==='单次提示'?'肌电出现变化，请确认用力感。':'保持舒适幅度，平稳呼吸。')
 $('cue').textContent=cue;say(rows.length+'次。'+cue)
 $('stats').innerHTML='发力 '+r.up.toFixed(1)+' s　下放 '+r.down.toFixed(1)+' s　幅度 '+Math.round(r.rom)+'°<br>'+(t?'角速度下降 '+Math.round(t.speed*100)+'% · 幅度下降 '+Math.round(t.rom*100)+'%':'第 6 次起显示趋势')+'<br>肌电 · '+(result.emg)+(r.q?'<br>三路同步窗 · 峰值 '+r.q.peak.toFixed(1)+' rad/s · 形变差 '+Math.round(r.q.flex)+' ADC<br>接触异常评分 '+r.q.score.toFixed(2):'<br>未取得完整三路数据') 
 if(delta)$('stats').innerHTML+='<p>最近两次 / 前三次 · 幅度保持 '+(delta.rom??'—')+'% · 速度保持 '+(delta.speed??'—')+'%'+(delta.mdf==null?'':' · MDF 变化 '+(delta.mdf-100)+'%')+'</p>'
 const personal=Coaching.compare(mine(),store.who,id,cfg.kg,sessionKey,r)
 if(personal)$('stats').innerHTML+='<p>'+personal+'</p>'
 $('stats').innerHTML+='<p>轨迹偏差 · '+comparison(rows,id)+'</p><small>与本组前三次分阶段对齐 · 第四次起显示</small>'
}
function detail(x){
 return '<details><summary>'+x.n+' 次 · '+x.kg+' kg · '+(x.manual?'手动记录':'视觉趋势 '+(x.index??'样本不足'))+'</summary>'+x.rows.map((r,i)=>'<p>'+(i+1)+'　'+r.up.toFixed(2)+' s 发力 / '+r.down.toFixed(2)+' s 下放 / '+Math.round(r.rom)+'°'+(r.q?.score>=.5?' · 接触异常':r.emg?' · 肌电提示':'')+(Number.isFinite(r.q?.rms)?'<br>肌电 '+r.q.rms.toFixed(1)+' μV · 形变差 '+Math.round(r.q.flex)+' ADC · 峰速 '+Number(r.q.peak).toFixed(1)+' rad/s':'')+'</p>').join('')+'</details>'
}
function review(){
 stop()
 const x={id,who:store.who,sessionKey,set,plannedSets:cfg.sets,restActual:actualRest,formAlerts,p95:latencies.length?Math.round(latencies.sort((a,b)=>a-b)[Math.ceil(.95*latencies.length)-1]):null,n:rows.length,goal:cfg.reps,kg:cfg.kg,manual,time:Date.now(),duration:Date.now()-started,rows:manual?[]:rows,index:manual?null:trend(rows)?.index??null}
 html(`<section class="hero"><small>${name()} · 第 ${set} 组</small><h1>${x.n} 次完成</h1>${detail(x)}</section>
 ${manual?'':'<section><h3>运动表现趋势</h3><p>疲劳线索 · '+(x.index==null?'少于 6 次，暂不评分':x.index+' / 100')+'</p><small>以发力角速度和幅度相对变化计分，主动控速也会影响结果。肌电单独判断。</small></section>'}
 ${manual?'':report32(rows,id)}
 ${x.p95==null?'':`<small>姿态处理 P95 · ${x.p95} ms（不含相机采集和屏幕刷新）　姿态提醒 ${formAlerts} 次</small>`}
 <section><h3>这组感觉如何？</h3><label>Borg 用力感 6–20<select id="rpe"><option value="">暂不填写</option>${Array.from({length:15},(_,i)=>'<option value="'+(6+i)+'">'+(i+6)+(['几乎不费力','','','','','','','有些吃力','','吃力','','非常吃力','','','极度用力'][i]||'')+'</option>').join('')}</select></label>
 <label>当前感受<select id="recovery"><option value="">未记录</option><option value="ok">状态舒适</option><option value="tired">尚未恢复</option><option value="pain">疼痛、胸闷或头晕</option></select></label>
 <p id="safety" role="alert"></p>
 ${poseRows.length?'<button class="full" id="exportPose">导出本组骨架和臂带记录 · '+poseRows.length+' 帧</button>':''}
 <button class="go full" id="saveSet">保存本组</button><button class="full" id="discard">不保存并返回</button></section>`)
 $('recovery').onchange=()=>{$('safety').textContent=$('recovery').value==='pain'?'立即停止运动，胸痛、严重呼吸困难或晕厥请立即呼叫急救。':''}
 if(poseRows.length)click('exportPose',()=>saveFile('pose-'+x.time+'.json',JSON.stringify({
  schema:'pose1',exercise:id,subject:null,visit:null,quality:null,frames:poseRows
 })))
 click('discard',()=>tab(0))
 click('saveSet',async()=>{
 $('saveSet').disabled=true;$('discard').disabled=true
 x.rpe=Number($('rpe').value)||null
 x.recovery=$('recovery').value
 poseRows=[]
 if(pendingFrames.some(a=>a.length)){
 const key='clip-'+x.time+'-'+Math.random().toString(36).slice(2)
 try{await clipsDB('put',key,pendingFrames);x.clipId=key}catch{$('notice').textContent='关键帧保存失败，仅保留数值轨迹。'}
 }
 frames=[];pendingFrames=[]
 store.logs.unshift(x);if(!save()){
 store.logs.shift();if(x.clipId)await clipsDB('delete',x.clipId).catch(()=>{})
 $('saveSet').disabled=false;$('discard').disabled=false;saveFile('training-recovery.json',JSON.stringify({schema:'sm2',logs:[{...x,clipId:undefined}]}));return
 }
 done.push(x)
 const more=set<cfg.sets&&x.rpe<17&&!['pain','tired'].includes(x.recovery)
 const ease=formAlerts>=2||x.rpe>=15||x.index>=20||x.n<x.goal||x.rows.slice(-3).filter(r=>r.emg===true).length>=2
 const nextGoal=Math.max(1,Math.min(x.n,cfg.reps)-1)
 restTo=x.time+(cfg.rest+(ease?30:0))*1000
 html(`<section class="hero"><small>${more?'组间休息':'本次训练结束'}</small><h1 id="left">${more?format(cfg.rest+(ease?30:0)):done.length+' 组 · '+done.reduce((a,b)=>a+b.n,0)+' 次'}</h1>${recommend(x)}<p>${esc(MotionLab.personalCue(x,mine()))}</p>出现疼痛、头晕或胸闷时立即停止训练。</section>
 ${more&&ease?'<section><h3>下一组调整</h3><p>本组未达目标、用力较高或出现表现下降。休息已增加 30 秒，恢复后再决定是否继续。</p><button id="ease" class="full">下一组改为 '+nextGoal+' 次</button></section>':''}
 ${more?'<button class="full go" id="again" >准备好后开始下一组</button>':''}<button class="full" id="over">结束并查看档案</button>`)
 click('over',()=>tab(3))
 if(more&&ease)click('ease',()=>{cfg={...cfg,reps:nextGoal};$('ease').textContent='已调整至 '+nextGoal+' 次';$('ease').disabled=true});if(more){click('again',()=>{set++;begin()});clock=setInterval(()=>{const s=Math.max(0,(restTo-Date.now())/1000);$('left').textContent=format(s);if(!s){clearInterval(clock);say('休息计时结束')}},300)}
 })
}
function program(logs){
 const a=logs.filter(x=>x.id===id)
 if(!a.length)return '<section><h3>'+name()+'</h3><p>尚无该动作的记录。下一次保存训练后，这里会显示同负重变化。</p></section>'
 const x=a[0],m=a.filter(r=>r.kg===x.kg),prev=m.find(r=>r.sessionKey!==x.sessionKey)
 const next=Coaching.plan(logs,store.who,id)
 return '<section><h3>'+name()+' · 下次安排</h3><p>最近一组 '+x.n+' 次　'+(prev?'上次同负重末组 '+prev.n+' 次':'等待第二次记录')+'</p><div class="cue">'+next.reason+(next.blocked?'':' 建议 '+next.sets+' 组 × '+next.reps+' 次，外加负重 '+next.kg+' kg，休息 '+next.rest+' 秒。')+'</div></section>'
}
function recordTitle(x){
 return x.imported?'导入记录':x.backfill?'手动补记':x.manual?'手动记录':'视觉训练'
}
function dayStamp(ms){
 const d=new Date(ms)
 return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')
}
function backfill(){
 const now=new Date(),max=dayStamp(+now)+'T'+now.toTimeString().slice(0,5)
 html(`<div class="flex"><h1>补记训练</h1><button id="cancelLog">返回</button></div>
 <section><h3>${esc(store.who)}</h3><p>按实际训练时间和完成量填写。补记不生成角度、肌电或疲劳分。</p>
 <form id="entry"><label>训练时间<input id="when" type="datetime-local" min="2000-01-01T00:00" max="${max}" value="${max}" required></label>
 <label>动作<select id="exerciseLog">${plans.map(([n],j)=>'<option '+(j===id?'selected':'')+'>'+n+'</option>').join('')}</select></label>
 <div class="line"><label>组数<input type="number" id="logSets" min="1" max="12" value="1" required></label><label>每组次数<input id="logReps" type="number" min="1" max="50" required></label></div>
 <div class="line"><label>外加重量 kg<input id="loadLog" type="number" min="0" max="300" step="0.1" required></label><label>用力感 RPE<input id="effortLog" type="number" min="6" max="20" placeholder="选填"></label></div>
 <p class="hint">同一次补记的各组共享次数、负重及用力感。自重训练填 0 kg。</p><div id="warning" role="alert"></div><button class="go full" type="submit">保存到我的训练</button></form></section>`)
 click('cancelLog',()=>tab(3))
 $('entry').onsubmit=e=>{
 e.preventDefault()
 const time=new Date($('when').value).getTime(),exercise=$('exerciseLog').selectedIndex
 if(!Number.isFinite(time)||time>Date.now())return $('warning').textContent='请填写有效的过往时间'
 const n=+$('logReps').value,kg=+$('loadLog').value,num=+$('logSets').value,rpe=+$('effortLog').value||null
 if(mine().some(x=>x.time>=time&&x.time<time+60000&&x.id===exercise&&x.backfill))return $('warning').textContent='该时间已有此动作的补记，请检查记录。'
 const used=new Set(mine().map(x=>x.time))
 let start=time
 while(Array.from({length:num},(_,j)=>used.has(start+j)).some(Boolean))start+=num
 const sessionKey=Date.now(),original=store.logs
 store.logs=original.concat(Array.from({length:num},(_,j)=>({who:store.who,sessionKey,time:start+j,id:exercise,kg,n,goal:n,set:j+1,rpe,backfill:true,manual:true,rows:[],index:null}))).sort((a,b)=>b.time-a.time)
 if(!save()){store.logs=original;return}
 tab(3)
 }
}
function history(){
 const logs=mine(),names=[...new Set([store.who,...store.logs.map(x=>x.who)])]
 html(`<div class="flex"><h1>我的训练</h1><button id="addLog" class="chip">＋ 补记训练</button></div>
 <details class="person"><summary>${esc(store.who)}　·　切换档案</summary><label>选择或填写昵称<input maxlength="24" list="people" id="who" value="${esc(store.who)}"></label><datalist id="people">${names.map(x=>'<option value="'+esc(x)+'"></option>').join('')}</datalist><button class="full" id="switch">使用此档案</button></details>
 ${stats(logs)}
 <section class="hero"><small>全部训练　/　${new Set(logs.map(x=>dayStamp(x.time))).size} 天</small><h1>${logs.length} 组　${logs.reduce((s,x)=>s+x.n,0)} 次</h1>${logs.length?bars(logs.slice(0,12).reverse().map(x=>x.n))+'<small>最近 '+Math.min(logs.length,12)+' 组 · 每组完成次数</small>':'<small>保存第一组后，就能查看训练变化。</small>'}</section>
 <div class="flex"><h3>过往记录</h3><select id="activityFilter" aria-label="按动作筛选" style="width:140px"><option>全部动作</option>${plans.map(([n])=>'<option>'+n+'</option>').join('')}</select></div><div id="timeline"></div>
 ${logs.length?program(logs):''}<details><summary>导入、备份与恢复</summary><section id="dataTools"></section><small>本机记录会随清除应用数据或卸载而删除，请提前导出。</small></details>`)
 click('addLog',backfill)
 function show(){
 const f=$('activityFilter').selectedIndex-1,box=$('timeline')
 let day='',out=''
 logs.forEach((x,i)=>{
 if(f>=0&&x.id!==f)return
 const tag=dayStamp(x.time)
 if(tag!==day){day=tag;out+='<h4 class="day">'+day+'</h4>'}
 out+=`<section class="entry"><div class="flex"><small>${new Date(x.time).toTimeString().slice(0,5)}　·　第 ${x.set} 组</small><span class="pill">${recordTitle(x)}</span></div><h3>${plans[x.id][0]}　${x.n} 次</h3><small>${x.kg?x.kg+' kg':'自重'}　·　RPE ${x.rpe??'未填'}</small>${x.manual?'':detail(x)}<p>${recommend(x)}</p><div class="flex">${x.rows.some(r=>r.trace?.length)?'<button class="go chip" id="watch'+i+'">分段回放</button>':''}<button class="chip" id="del${i}">删除本组</button></div></section>`
 })
 box.innerHTML=out||'<section>暂无记录。开始一次训练，或补记已经完成的动作。</section>'
 logs.forEach((x,i)=>{
 if($('watch'+i))click('watch'+i,()=>replay(x))
 if($('del'+i))click('del'+i,async()=>{
 if(!confirm('删除这组记录及本机关键帧？'))return
 const old=store.logs;store.logs=old.filter(r=>r!==x)
 if(!save()){store.logs=old;return}
 if(x.clipId)try{await clipsDB('delete',x.clipId)}catch{alert('本地关键帧未能删除')}
 tab(3)
 })
 })
 }
 $('activityFilter').onchange=show;show()
 syncButtons();click('switch',()=>{store.who=$('who').value.trim()||store.who;save();tab(3)})
}
document.addEventListener('visibilitychange',()=>{if(document.hidden&&$('pause')){stop();seg.reset();$('pause').disabled=false;$('pause').textContent='继续';$('angle').textContent='已暂停'}})
tab(0)
})()
