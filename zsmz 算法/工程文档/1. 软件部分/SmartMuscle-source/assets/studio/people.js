'use strict';
(function(root){
const FIELDS=['profileNick','trainingGoal','experience','targetMuscle'];
const validId=id=>typeof id==='string'&&/^[A-Za-z0-9_-]{1,32}$/.test(id)&&!['__proto__','constructor','prototype'].includes(id);
function clean(p){return Object.fromEntries(FIELDS.map(k=>[k,typeof p?.[k]==='string'?p[k].trim().slice(0,160):'']));}
function read(storage){const out=Object.create(null);try{const obj=JSON.parse(storage.getItem('sm-profiles')||'{}');if(obj&&typeof obj==='object'&&!Array.isArray(obj))for(const [id,p] of Object.entries(obj))if(validId(id)&&p&&typeof p==='object')out[id]=clean(p);}catch{}return out;}
function save(storage,id,profile){if(!validId(id))throw Error('代号请用1–32位字母、数字、下划线或短横线，如P01');const all=read(storage);all[id]=clean(profile);storage.setItem('sm-profiles',JSON.stringify(all));return all[id];}
function merge(storage,items){if(!Array.isArray(items)||items.length>500)throw Error('档案格式或数量无效');const all=read(storage);let added=0,skipped=0;for(const p of items){if(!validId(p?.id)||Object.hasOwn(all,p.id)){skipped++;continue;}all[p.id]=clean(p);added++;}storage.setItem('sm-profiles',JSON.stringify(all));return {added,skipped};}
root.SmartPeople={FIELDS,validId,clean,read,save,merge};if(typeof module!=='undefined')module.exports=root.SmartPeople;
})(typeof globalThis!=='undefined'?globalThis:window);
