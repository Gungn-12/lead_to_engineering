import {randomBytes} from 'node:crypto'
export function createLive(){
 const viewers=new Map()
 return (req,res,url)=>{
 const hostname=req.headers.host
 function fail(n){res.writeHead(n);res.end()}
 if(!/^127\.0\.0\.1:\d+$/.test(hostname)||req.headers.origin&&req.headers.origin!=='http://'+hostname||req.headers['sec-fetch-site']==='cross-site')return fail(403)
 if(req.method==='POST'&&url.pathname==='/api/live/new'&&req.headers['x-local']==='yes'){
 if(viewers.size>=32)return fail(429)
 const key=randomBytes(24).toString('hex'),group=new Set()
 viewers.set(key,group)
 setTimeout(()=>{viewers.delete(key);group.forEach(r=>r.end())},3600000).unref()
 res.setHeader('Cache-Control','no-store');return res.end(key)
 }
 const key=req.headers['x-live']||url.searchParams.get('key'),group=viewers.get(key)
 if(!group)return fail(404)
 if(req.method==='GET'){
 res.writeHead(200,{'Content-Type':'text/event-stream','Cache-Control':'no-store'});res.write(': live\n\n')
 group.add(res);res.on('close',()=>group.delete(res));return
 }
 if(req.method==='DELETE'){group.forEach(r=>r.end());viewers.delete(key);return res.end()}
 if(req.method!=='POST'||!req.headers['x-live'])return fail(405)
 let data=''
 req.on('data',chunk=>{if(data.length<1200)data+=chunk})
 req.on('end',()=>{try{
 if(data.length>1200)return fail(413)
 let d=JSON.parse(data)
 if(!Array.isArray(d)||d.length!==9||d.some(x=>x!==null&&!Number.isFinite(x)))return fail(422)
 group.forEach(r=>r.write('data: '+JSON.stringify(d)+'\n\n'));res.end('ok')
 }catch{fail(400)}})
 }
}
