const test=require('node:test'),assert=require('node:assert/strict')
require('../assets/studio/trained.js')
const {predict,read}=require('../assets/studio/quality-model.js')
test('模型导出与 sklearn 一致',()=>{
 const [v,p]=Trained.test
 assert.ok(Math.abs(predict(v,Trained.forest)-p)<1e-5)
 assert.equal(Trained.forest.length,48)
 assert.equal(Trained.clips.length,645)
 assert.equal(Trained.table.length,7)
 assert.equal(Trained.boundaries.length,7)
})
test('质量模型拒绝无效信号、非设备来源和丢包',()=>{
 assert.equal(predict([NaN],Trained.forest),null)
 assert.equal(read({source:'replay'},2),null)
 let s={source:'device',config:{imuFs:100,emgFs:500,flexFs:50,flexUnit:'adc'},cursor:3000,last:Object.fromEntries(['imu','emg','flex'].map(k=>[k,{arrival_wall:3000,t_ms:3000}])),range:k=>Array.from({length:200},(_,i)=>({value:i%20,ax:0,ay:0,az:0,gx:0,gy:0,gz:0})),clean:()=>true}
 assert.equal(read(s,2,4000),null)
 assert.ok(read(s,2,3100).score>=0)
 s.clean=()=>false;assert.equal(read(s,2,3100),null)
})
test('SQLite 本地归档保存、隔离、校验及删除',async()=>{
 const {archive}=await import('../archive.mjs'),http=require('node:http'),fs=require('node:fs')
 const temp=fs.mkdtempSync(require('node:path').join(require('node:os').tmpdir(),'sm-test-'))
 const server=http.createServer(archive(temp))
 await new Promise(r=>server.listen(0,'127.0.0.1',r))
 try{
 const url='http://127.0.0.1:'+server.address().port+'/api/trainer'
 const call=(method,body,k='a')=>fetch(url,{method,body,headers:{'x-training-key':k.repeat(48)}})
 assert.equal((await call('PUT','{}')).status,422)
 const v={schema:'sm2',logs:[{id:2,rows:[]}]}
 assert.ok((await call('PUT',JSON.stringify(v))).ok)
 assert.deepEqual(await (await call('GET')).json(),v)
 assert.equal((await call('GET',undefined,'b')).status,404)
 await call('DELETE');assert.equal((await call('GET')).status,404)
 }finally{server.close()}
})
