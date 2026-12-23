import {DatabaseSync} from 'node:sqlite'
import {mkdirSync} from 'node:fs'
import {join} from 'node:path'
export function archive(dir){
 mkdirSync(dir,{recursive:true})
 const db=new DatabaseSync(join(dir,'trainer.sqlite'))
 db.exec('CREATE TABLE IF NOT EXISTS archives(id TEXT PRIMARY KEY, saved INTEGER, body TEXT)')
 return async(req,res)=>{
 const send=(code,v)=>{res.writeHead(code,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify(v))}
 const id=req.headers['x-training-key']
 if(!/^([a-f0-9]{48})$/.test(id||'')||!/^127\.0\.0\.1:\d+$/.test(req.headers.host)||req.headers.origin&&req.headers.origin!=='http://'+req.headers.host)return send(403,{})
 if(req.method==='GET'){
 const r=db.prepare('SELECT body FROM archives WHERE id=?').get(id)
 return send(r?200:404,r?JSON.parse(r.body):{})
 }
 if(req.method==='DELETE'){db.prepare('DELETE FROM archives WHERE id=?').run(id);return send(200,{ok:true})}
 if(req.method!=='PUT')return send(405,{})
 let chunks=[],n=0
 for await(const b of req){n+=b.length;if(n>4000000)return send(413,{});chunks.push(b)}
 try{
 const s=JSON.parse(Buffer.concat(chunks).toString())
 if(s.schema!=='sm2'||!Array.isArray(s.logs)||s.logs.some(x=>!Number.isInteger(x.id)||x.id<0||x.id>4||!Array.isArray(x.rows)))return send(422,{})
 db.prepare('INSERT OR REPLACE INTO archives VALUES(?,?,?)').run(id,Date.now(),JSON.stringify(s))
 return send(200,{ok:true})
 }catch{return send(400,{})}
 }
}
