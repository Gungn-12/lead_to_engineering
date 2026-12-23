const test=require('node:test'),assert=require('node:assert/strict')
require('../assets/studio/temporal.js')
require('../assets/studio/phase-net.js')
test('TCN JavaScript logits match PyTorch',()=>{
 const [input,z]=Temporal.test
 const js=PhaseNet.infer(input)
 js.forEach((v,i)=>assert.ok(Math.abs(z[i]-v)<1e-4))
 assert.equal(PhaseNet.infer(input.slice(1)),null)
 assert.equal(Temporal.samples.length,645)
 assert.equal(Temporal.cm.flat().reduce((a,b)=>a+b),72000)
})
test('streaming: wait for complete windows and invalidate gaps',()=>{
 const net=new PhaseNet.Stream()
 const s={id:'a',source:'device',config:{imuFs:100,emgFs:500,flexFs:50,flexUnit:'adc'},last:{},clean:()=>true,range(k,t,h){let n=k==='emg'?50:k==='imu'?10:5;return Array.from({length:n},(_,j)=>({t_ms:t+j*100/n,value:4,gx:1,gy:0,gz:0}))}}
 for(let t=100;t<=3100;t+=100){
 for(let k of ['emg','imu','flex'])s.last[k]={arrival_wall:t,t_ms:t}
 let d=net.update(s,t)
 if(t<3100)assert.equal(d.phase,null);else assert.ok([0,1,2].includes(d.phase))
 }
 assert.equal(net.update(s,4000),null)
 assert.equal(net.x.length,0)
})
test('observation channel accepts metrics only and expires on deletion',async()=>{
 const {createLive}=await import('../live.mjs'),http=require('node:http')
 const live=createLive()
 const srv=http.createServer((q,r)=>live(q,r,new URL(q.url,'http://localhost')))
 await new Promise(r=>srv.listen(0,'127.0.0.1',r))
 const url='http://127.0.0.1:'+srv.address().port+'/api/live'
 try{
 const key=await (await fetch(url+'/new',{method:'POST',headers:{'x-local':'yes'}})).text()
 const send=body=>fetch(url,{method:'POST',body,headers:{'x-live':key}})
 const conn=await fetch(url+'?key='+key)
 const reader=conn.body.getReader()
 await reader.read()
 assert.equal((await send('["profile"]')).status,422)
 const packet='[0,1,154,2,null,null,null,null,null]'
 await send(packet)
 assert.ok(new TextDecoder().decode((await reader.read()).value).includes(packet))
 await fetch(url,{method:'DELETE',headers:{'x-live':key}})
 assert.equal((await send(packet)).status,404)
 }finally{srv.closeAllConnections();srv.close()}
})
