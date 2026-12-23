'use strict';
let socket=null,serialConnection=null,selectedBleDevice=null,bleDevice=null,bleWrite=null,pingTimer=null,lineBuffer='',discardLine=false,connectionEpoch=0,pingCounter=0;
function uuid(value){const s=value.trim();if(/^[a-f\d]{4}$/i.test(s))return '0000'+s.toLowerCase()+'-0000-1000-8000-00805f9b34fb';if(!/^[a-f\d]{8}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{12}$/i.test(s))throw Error('请输入完整 UUID，或 4 位标准服务编号');return s.toLowerCase()}
for(let id of ['svc','ntf','wrt','wsUrl','baud']){const v=localStorage.getItem('sm05-'+id);if(v)$(id).value=v;$(id).onchange=()=>localStorage.setItem('sm05-'+id,$(id).value)}
function diagnostic(text){$('globalStatus').textContent=text;$('bleStatus').textContent=text}
function normalizeSource(){
 lineBuffer=''; discardLine=false;
 link.device=null; link.deviceHasImu=false; link.publicSource=null; link.inputs={}; link.protocolErrors=0; link.lastArrival=null;
}
function boardConfigIssue(){
 if(session.protocol.boardClockRewound)return '板端时间已回退。请保留当前报告并新建场次，再开始采集。';
 const c=session.config;
 if(c.emgUnit!=='uV'||c.accUnit!=='m/s2'||c.gyroUnit!=='rad/s'||c.flexUnit!=='adc')
   return 'SMB1 输入单位需设为 μV、m/s²、rad/s 和原始 ADC。请在设备页保存采样参数。';
 for(const [kind,input] of Object.entries(link.inputs||{})){
   if(input.rate!==c[kind+'Fs'])return '板端 '+kind.toUpperCase()+' 为 '+input.rate+' Hz，请核对设备页采样率。';
 }
 return '';
}
function observeBlock(block){
 link.device=block.diagnostics;
 link.deviceHasImu=block.packets.some(p=>p.stream==='imu');
 link.inputs??={};
 for(const p of block.packets)link.inputs[p.stream]={rate:p.fs_hz,arrival:performance.now()};
}
function transportLost(message){
 window.linkStability?.disconnected(message);
 const active=recording;
 transportName='未连接'; clearInterval(pingTimer);
 if(active)finishCapture(message);
 diagnostic(message);
 render();
}
function parseTextPacket(text) {
 try { return JSON.parse(text); }
 catch {
   const fields=$('csvHeader').value.trim().split(',').map(x=>x.trim());
   const values=text.split(',').map(x=>x.trim());
   if(values.includes('seq')){$('csvHeader').value=text;return null;}
   if(fields.length<3 || values.length!==fields.length || !fields.includes('seq') ||
      !(fields.includes('t_ms') || fields.includes('t_us')))throw Error('未识别的报文格式');
   if(values.some(v=>!v || !Number.isFinite(Number(v))))throw Error('CSV 字段缺失或数值无效');
   return Object.fromEntries(fields.map((key,i)=>[key,Number(values[i])]));
 }
}
function captureBlockStats(){
 return session.protocol.boardCapture??={blocks:0,nonNineAxis:0,errors:0,transport:transportName};
}
function line(text){
 if(!text.trim())return;
 if(window.SmartMuscleProtocol?.isDiagnosticLine(text)){link.deviceLog=text;return;}
 const pong=/^PONG\s+(\d+)\s*$/.exec(text);
 if(pong){
   window.linkStability?.pong(pong[1]);
   const sent=link.pending.get(pong[1]);
   if(sent!==undefined){link.rtt.push(performance.now()-sent);link.pending.delete(pong[1]);link.pong++;}
   return;
 }
 let decoded=false;
 try{
   const block=window.SmartMuscleProtocol?.decodeLine(text);
   if(block)observeBlock(block);
   const packet=block ? block.packets : parseTextPacket(text);
   if(packet===null)return;
   decoded=true;
   window.linkStability?.packet(packet);
   if(packet?.type==='source' && packet.kind==='public'){
     link.publicSource=packet.dataset||'公开记录';
     if(session.cursor===null)session.source='public';
     else if(recording && session.source!=='public')finishCapture('数据源已切换为公开记录');
     diagnostic('公开记录经网关传输 · '+link.publicSource);
     return;
   }
   link.messages+=Array.isArray(packet)?packet.length:1;
   if(!recording)return;
   if(block){
     if(session.cursor !== null && block.diagnostics.t0Us / 1000 < session.cursor - 1000){
       session.protocol.boardClockRewound=true;
       finishCapture(boardConfigIssue());
       return;
     }
     const issue=boardConfigIssue();
     if(issue)throw Error(issue);
   }
   const count=session.stats.emg.accepted+session.stats.imu.accepted+session.stats.flex.accepted;
   const incoming=block ? block.packets.reduce((sum,p)=>sum+p.samples.length,0) : 1;
   if(count+incoming>2000000){finishCapture('已达本场采集上限，请新建场次');return;}
   Muscle.packet(packet,session);
   if(block){
     const summary=captureBlockStats();
     summary.blocks++;
     if(link.deviceHasImu && block.diagnostics.imuAxes===6)summary.nonNineAxis++;
   }
 }catch(e){
   if(!decoded)window.linkStability?.invalid(text);
   link.invalid++;
   if(text.startsWith('SMB1:')){
     link.protocolErrors=(link.protocolErrors||0)+1;
     if(recording)captureBlockStats().errors++;
   }
   diagnostic('报文未解析：'+e.message+'；可查看原始日志');
 }
}
function bytes(data,isText=false){window.linkStability?.arrival(data,isText);const now=performance.now();if(link.lastArrival!==null)link.maxGap=Math.max(link.maxGap,now-link.lastArrival);link.lastArrival=now;link.notifications++;link.bytes+=data.length;
 if(link.rawBytes<20e6){
   const retained=data.subarray(0,20e6-link.rawBytes);
   let bin='';
   for(let i=0;i<retained.length;i++)bin+=String.fromCharCode(retained[i]);
   link.raw.push({wall_ms:Date.now(),transport:transportName,base64:btoa(bin)});
   link.rawBytes+=retained.length;
 }
 const ascii=new TextDecoder().decode(data);$('rawLog').textContent=(Array.from(data.slice(0,64),v=>v.toString(16).padStart(2,'0')).join(' ')+'\n'+ascii.slice(0,400)+'\n'+$('rawLog').textContent).slice(0,4500);
 for(let i=0;i<data.length;i++){const char=String.fromCharCode(data[i]);if(char==='\n'){if(!discardLine)line(lineBuffer.trim());lineBuffer='';discardLine=false}else if(!discardLine){lineBuffer+=char;if(lineBuffer.length>2000000){discardLine=true;lineBuffer='';link.invalid++;window.linkStability?.invalid('单条报文超过 2 MB');diagnostic('单条报文超过 2 MB，丢弃到下一个换行')}}}
}
window.mobileEvent=(type,value)=>{
 if(type==='device'){const [address,name,rssi]=JSON.parse(value);let option=Array.from($('bleDevices').options).find(o=>o.value===address);if(!option){option=new Option('',address);$('bleDevices').add(option)}option.textContent=name+' · '+rssi+' dBm';return}
 if(type==='scanStart'){$('bleDevices').replaceChildren();return}
 if(type==='bytes'){const s=atob(value);bytes(Uint8Array.from(s,c=>c.charCodeAt(0)));return}
 if(type==='ready'){transportName='安卓 BLE';normalizeSource();diagnostic(value);return}
 if(type==='closed'){if(transportName==='安卓 BLE')transportLost(value);return}
 if(type==='sendError'){link.failed++;link.pending.delete(value);return}
 diagnostic(value)
};
function renderLink(){const seconds=(performance.now()-link.start)/1000,sorted=link.rtt.slice().sort((a,b)=>a-b),device=link.device;const rows=[['当前通道',transportName],['字节 / 通知',link.bytes.toLocaleString()+' / '+link.notifications],['平均吞吐',format(link.bytes/Math.max(1,seconds),0)+' B/s'],['已解析 / 解析错误',link.messages+' / '+link.invalid],['最长接收间隔',format(link.maxGap,0)+' ms']];if(device)rows.push(['板端协议 / IMU',device.protocol+' / '+device.imuAxes+' 轴'],['板端 SPI / IMU 错误',device.spiErrors+' / '+device.imuErrors],['板端丢弃块',device.droppedBlocks]);rows.push(['发送 / 回显 / 超时',link.ping+' / '+link.pong+' / '+link.timeouts],['写入失败',link.failed],['RTT 中位数 / P95',sorted.length?format(sorted[Math.floor(sorted.length*.5)])+' / '+format(sorted[Math.min(sorted.length-1,Math.floor(sorted.length*.95))])+' ms':'等待固件回显'],['原始日志保留',format(link.rawBytes/1e6,2)+' / 20 MB']);dl($('linkStats'),rows);}
async function disconnectAll(){
 const epoch=++connectionEpoch;
 clearInterval(pingTimer);
 if(transportName!=='未连接'||recording)transportLost('连接已结束');
 const serial=serialConnection;
 socket?.close();socket=null;
 if(bleDevice?.gatt?.connected)bleDevice.gatt.disconnect();
 bleDevice=null;bleWrite=null;
 window.MobileHost?.disconnect();
 normalizeSource();
 if(serial){
   try{await serial.reader?.cancel()}catch{}
   await serial.done;
 }
 return epoch;
}
$('disconnect').onclick=disconnectAll;
$('bleScan').onclick=async()=>{try{
 if(window.MobileHost){MobileHost.scan();return}
 if(!navigator.bluetooth)throw Error('此浏览器没有 Web Bluetooth。安卓请用 App，电脑可用 USB 串口');const svc=uuid($('svc').value);selectedBleDevice=await navigator.bluetooth.requestDevice({acceptAllDevices:true,optionalServices:[svc]});$('bleDevices').replaceChildren(new Option(selectedBleDevice.name||'选中的设备',selectedBleDevice.id));diagnostic('已选择，点击连接订阅');
 }catch(e){diagnostic(e.message)}};
$('bleConnect').onclick=async()=>{try{const svc=uuid($('svc').value),ntf=uuid($('ntf').value),wrt=$('wrt').value.trim()?uuid($('wrt').value):'';
 if(window.MobileHost){MobileHost.connect($('bleDevices').value,svc,ntf,wrt);return}
 if(!selectedBleDevice)throw Error('先扫描并选择设备');
 const dev=selectedBleDevice;
 $('bleConnect').disabled=true;
 const epoch=await disconnectAll();
 if(epoch!==connectionEpoch)return;
 bleDevice=dev;
 const server=await dev.gatt.connect();
 try{
   if(epoch!==connectionEpoch)return;
   const service=await server.getPrimaryService(svc);
   const notify=await service.getCharacteristic(ntf);
   const writer=wrt?await service.getCharacteristic(wrt):null;
   await notify.startNotifications();
   if(epoch!==connectionEpoch)return;
   bleWrite=writer;
   notify.addEventListener('characteristicvaluechanged',e=>{
     if(epoch===connectionEpoch)bytes(new Uint8Array(e.target.value.buffer,e.target.value.byteOffset,e.target.value.byteLength))
   });
   dev.addEventListener('gattserverdisconnected',()=>{
     if(epoch===connectionEpoch){bleWrite=null;transportLost('BLE 已断开')}
   },{once:true});
   transportName='电脑 BLE';diagnostic('BLE 已订阅，点击开始记录');render();
 }finally{
   if((epoch!==connectionEpoch||transportName!=='电脑 BLE')&&dev.gatt.connected)dev.gatt.disconnect();
 }
 }catch(e){diagnostic('连接失败：'+e.message)}finally{$('bleConnect').disabled=false}};
$('wsConnect').onclick=async()=>{try{const url=new URL($('wsUrl').value);if(!['ws:','wss:'].includes(url.protocol))throw Error('地址应以 ws:// 或 wss:// 开头');const epoch=await disconnectAll();if(epoch!==connectionEpoch)return;const s=new WebSocket(url.href);socket=s;s.binaryType='arraybuffer';s.onopen=()=>{if(epoch!==connectionEpoch)return;transportName=url.protocol==='ws:'?'Wi-Fi WS':'Wi-Fi WSS';diagnostic('已连接，点击开始记录')};s.onmessage=e=>{if(epoch!==connectionEpoch)return;if(typeof e.data==='string'){let text=e.data;bytes(new TextEncoder().encode(text.endsWith('\n')?text:text+'\n'),true)}else bytes(new Uint8Array(e.data))};s.onerror=()=>{if(epoch===connectionEpoch)diagnostic('连接失败，请核对网关地址。HTTPS 页面连接远程网关时请使用受信任的 wss:// 地址。')};s.onclose=()=>{if(epoch===connectionEpoch){transportLost('Wi-Fi 连接已断开')}};
 }catch(e){diagnostic(e.message)}};
async function readSerial(owner,baud,epoch){
 let opened=false,reason='USB 串口已断开';
 try{
   await owner.port.open({baudRate:baud});
   opened=true;
   if(epoch!==connectionEpoch)return;
   owner.reader=owner.port.readable.getReader();
   transportName='USB 串口';
   diagnostic('串口已打开，等待板端码流');render();
   while(epoch===connectionEpoch){
     const {value,done}=await owner.reader.read();
     if(done)break;
     if(value&&epoch===connectionEpoch)bytes(value);
   }
 }catch(error){
   reason=(opened?'USB 串口读取中断：':'无法打开串口，请关闭占用端口的串口助手：')+error.message;
 }finally{
   owner.reader?.releaseLock();
   owner.reader=null;
   if(epoch===connectionEpoch)transportLost(reason);
   if(opened){
     await owner.writeDone;
     try{await owner.port.close()}catch{}
   }
   if(serialConnection===owner)serialConnection=null;
 }
}
$('serialConnect').onclick=async()=>{
 const initialEpoch=connectionEpoch;
 try{
   if(!navigator.serial)throw Error('请用电脑 Chrome 或 Edge 通过 HTTPS 或 localhost 打开工作台');
   const baud=Number($('baud').value);
   if(!Number.isInteger(baud)||baud<1200)throw Error('波特率无效');
   $('serialConnect').disabled=true;
   const port=await navigator.serial.requestPort();
   if(initialEpoch!==connectionEpoch)return;
   const epoch=await disconnectAll();
   if(epoch!==connectionEpoch)return;
   const owner={port,reader:null,writeDone:null,done:null};
   serialConnection=owner;
   owner.done=readSerial(owner,baud,epoch);
   await owner.done;
 }catch(e){
   if(initialEpoch===connectionEpoch)diagnostic(e.name==='NotFoundError'?'未选择串口':e.message);
 }finally{
   $('serialConnect').disabled=false;
 }
};
async function send(text){if(window.MobileHost){MobileHost.send(text);return}const data=new TextEncoder().encode(text);if(socket?.readyState===1){socket.send(text);return}if(bleWrite){if(bleWrite.properties.write)await bleWrite.writeValueWithResponse(data);else await bleWrite.writeValueWithoutResponse(data);return}if(transportName==='USB 串口'&&serialConnection?.reader){
 const owner=serialConnection;
 const writer=owner.port.writable.getWriter();
 const write=writer.write(data).finally(()=>writer.releaseLock());
 owner.writeDone=write.catch(()=>{});
 return write;
}throw Error('当前没有可写链路')}
async function ping(){let id=String(++pingCounter);link.ping++;link.pending.set(id,performance.now());try{await send('PING '+id+'\n')}catch(e){link.failed++;link.pending.delete(id);diagnostic(e.message)}}
$('ping').onclick=ping;$('pingTest').onclick=()=>{clearInterval(pingTimer);let n=0;ping();pingTimer=setInterval(()=>{if(++n>=60){clearInterval(pingTimer);diagnostic('60 秒发送结束，正在等待最后的应答');return}ping()},1000)};$('stopPing').onclick=()=>clearInterval(pingTimer);
setInterval(()=>{const now=performance.now();for(let [id,t] of link.pending)if(now-t>2000){link.pending.delete(id);link.timeouts++}renderLink()},500);
$('exportRaw').onclick=()=>saveFile('raw-packets-'+Date.now()+'.json',JSON.stringify({schema:'smartmuscle.raw.v1',stats:{...link,pending:undefined,raw:undefined},packets:link.raw}));
renderLink();

$('sendCommand').onclick=async()=>{try{const text=$('command').value;if(!text.trim())return toast('请输入固件支持的命令');await send(text.endsWith('\n')?text:text+'\n');toast('发送请求已提交，查看原始应答')}catch(e){toast(e.message)}};
