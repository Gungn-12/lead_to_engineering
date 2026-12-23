'use strict';
fetch('research-results.json').then(r=>r.json()).then(data=>{
 const root=$('newResearch');root.replaceChildren();
 for(const study of data.studies){const panel=document.createElement('article');panel.className='panel';const title=document.createElement('h2');title.textContent=study.name;const text=document.createElement('p');text.textContent=study.description;panel.append(title,text);
 const table=document.createElement('table');for(const line of [study.columns,...study.rows]){const row=table.insertRow();for(const value of line)row.insertCell().textContent=value}panel.append(table);const note=document.createElement('p');note.textContent=study.limits;panel.append(note);for(const f of study.figures||[]){const figure=document.createElement('figure'),img=document.createElement('img'),caption=document.createElement('figcaption');img.src=f.file;img.alt=f.caption;img.loading='lazy';img.style.maxWidth='100%';caption.textContent=f.caption;figure.append(img,caption);panel.append(figure)}root.append(panel)}
}).catch(e=>{$('newResearch').textContent='研究结果读取失败：'+e.message});
