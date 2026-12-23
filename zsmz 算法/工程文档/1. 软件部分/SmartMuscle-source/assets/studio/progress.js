(function(root){
function panel(logs,who,id,days,plans,figure,bars){
 const m=Coaching.summary(logs,who,id,days)
 const fmt=(v,unit)=>Number.isFinite(v)?Number(v.toFixed(1))+' '+unit:'—'
 const tiles=values=>'<div class="metrics34">'+values.map(([label,value])=>'<div><small>'+label+'</small><strong>'+value+'</strong></div>').join('')+'</div>'
 const max=Math.max(...m.sets,1)
 const pick=plans.map(([name],i)=>'<option value="'+i+'" '+(i===id?'selected':'')+'>'+name+'</option>').join('')
 const part=m.sets.map((n,i)=>'<button data-muscle="'+i+'" class="part34 '+(i===id?'active':'')+'"><span>'+plans[i][0]+' · '+n+' 组</span><i><b style="width:'+100*n/max+'%"></b></i></button>').join('')
 const intro='<div class="flex"><h1>我的表现</h1><select id="period34" aria-label="统计周期">'+[7,30,90].map(n=>'<option '+(days===n?'selected':'')+' value="'+n+'">近 '+n+' 天</option>').join('')+'</select></div>'
 const muscles='<section><h3>目标肌群与训练分布</h3><div class="map34">'+figure(id)+'<div>'+part+'</div></div><small>选择动作查看目标肌群。条形长度按完成组数计算，不代表肌力或肌肉大小。</small></section>'
 const select='<div class="flex"><h3>'+plans[id][1]+'</h3><select id="move34" aria-label="分析动作">'+pick+'</select></div>'
 const train='<section>'+select+tiles([['完成组数',m.count+' 组'],['动作总数',m.total+' 次'],['外加负重总量',fmt(m.volume,'kg·次')]])+'<small>外加负重按每组填写的重量乘以次数，不计体重。</small></section>'
 const body=m.count?'<section><h3>同负重表现 · '+m.kg+' kg</h3><small>最近 '+m.counts.length+' 场完成次数，按训练时间排列</small>'+bars(m.counts,m.counts.length-1)+'<div class="count34">'+m.counts.map(n=>'<span>'+n+'</span>').join('')+'</div>'+
 tiles([['用力感中位数',fmt(m.effort,'RPE')],['组间休息',fmt(m.rest,'秒')],['关节幅度',fmt(m.rom,'°')],['下放时长',fmt(m.down,'秒')],['发力角速度',fmt(m.speed,'°/s')],['臂带峰速',fmt(m.peak,'rad/s')]])+
 '<small>按最近一次负重比较。角度、速度和时间取有效记录中位数。</small></section>'+
 '<section><h3>佩戴点信号</h3>'+tiles([['肌电 RMS',fmt(m.rms,'μV')],['中值频率',fmt(m.mdf,'Hz')],['形变差',fmt(m.flex,'ADC')]])+
 '<small>仅汇总通过接触质量检查的测量。缺测显示 —。请保持佩戴位置一致，避免跨位置比较。</small></section>':
 '<section><h3>这段时间还没有该动作记录</h3><p>可开始一次训练，或在“我的”补记已完成的组数。</p></section>'
 return intro+muscles+train+body+'<button id="train34" class="go full">规划'+plans[id][0]+'</button>'
}
root.ProgressPanel=panel
})(globalThis)
