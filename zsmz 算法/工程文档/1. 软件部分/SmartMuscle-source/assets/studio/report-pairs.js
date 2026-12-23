'use strict';

(function(root){
  const insights=typeof module!=='undefined' && module.exports?require('./insights.js'):root.SmartInsights;
  const number=(v,d=2)=>Number.isFinite(v)?Number(v.toFixed(d)).toLocaleString('zh-CN'):'—';
  const shortSide=p=>({left:'左',right:'右','左':'左','右':'右'})[p?.side];
  function sameSelection(s,pair){
    if(!s.id||!s.protocol?.subject||s.source==='bench'||s.benchEvidence||!pair?.a||!pair.b)return false;
    const {a,b}=pair;
    if(!a.id||!b.id||a.id===b.id)return false;
    const selected=[a,b].find(r=>r.id===s.id);
    if(!selected || ![a,b].every(r=>r.schema==='smartmuscle.history.v1' && r.source===s.source && !r.benchEvidence && r.protocol?.subject===s.protocol.subject && r.metrics))return false;
    return ['dataset','visit','exercise','side','load_kg','setupId','monitorMode','targetMuscle'].every(key=>(selected.protocol[key]??null)===(s.protocol[key]??null));
  }
  function bilateralTable(a,b,table,escape){
    const result=insights.bilateral(a,b);
    if(!result.ok)return '<p>'+escape('本次无法计算左右节律对称性。'+result.reasons.join('；')+'。')+'</p>';
    const usable=result.rows.filter(r=>Number.isFinite(r.index));
    const rows=usable.map(r=>[r.name+'（'+r.unit+'）',number(r.left_value),number(r.right_value),
      (r.left_n??'未留存')+' / '+(r.right_n??'未留存'),number(r.index,1)+'%']);
    return '<p>'+escape('同一场次 '+a.protocol.visit+'，左侧共 '+result.left_reps+' 次完整动作，右侧共 '+result.right_reps+' 次。')+'</p>'+
      table(['逐次特征','左侧均值','右侧均值','有效次数（左 / 右）','对称指数'],rows)+'<p>'+escape(result.note)+'</p>';
  }
  function repeatTable(a,b,currentId,table,escape){
    const result=insights.compare(a,b);
    if(!result.ok)return '<p>'+escape('所选两场还缺少一致的复测条件。'+result.reasons.join('；')+'。')+'</p>';
    if(!a.protocol.visit || !b.protocol.visit || a.protocol.visit===b.protocol.visit)
      return '<p>所选记录缺少两个不同的场次代号。进行跨场复测需分别标记两次采集。</p>';
    const labels={reps:'完成动作（次）',mean_duration_s:'平均动作周期（秒）',rom_deg:'平均角度行程（°）',rms:'肌电 RMS（μV）',mdf:'中值频率 MDF（Hz）',flex_mm:'局部形变幅度（mm）',rpe:'末次本人 RPE（分）'};
    const rows=result.rows.filter(r=>Number.isFinite(r.before) && Number.isFinite(r.after)).map(r=>[labels[r.key],number(r.before),number(r.after),number(r.after-r.before)]);
    if(!rows.length)return '<p>两场条件已匹配，仍缺少同一指标的成对读数。</p>';
    const heading=r=>r.protocol.visit+(r.id===currentId?'（本场）':'');
    return '<p>'+escape('两场的运动任务为'+a.protocol.exercise+'，负荷均为 '+number(a.protocol.load_kg)+' kg，佩戴侧、设备和配置匹配。')+'</p>'+
      table(['复测指标',heading(a),heading(b),'后一列减前一列'],rows)+'<p>差值按所选顺序计算。单组配对可描述本人两次测量的差异，群体一致性另需多名受试者的重复记录。</p>';
  }
  function html(s,{section,table,escape},pair){
    const title='本人的左右侧节律与跨场复测';
    if(!sameSelection(s,pair))return section(title,'<p>本场尚未关联可比的历史记录。在「历史记录」选择本场与同一人的另一条记录并比较。同次左右侧记录可比较节律，另一场同侧、同负荷记录可比较复测读数。</p>');
    const {a,b}=pair;
    if(shortSide(a.protocol) && shortSide(b.protocol) && shortSide(a.protocol)!==shortSide(b.protocol))return section(title,'<h3>左右时间对称性</h3>'+bilateralTable(a,b,table,escape));
    return section(title,'<h3>本人同条件两场记录</h3>'+repeatTable(a,b,s.id,table,escape));
  }
  root.SmartReportPairs={html};
  if(typeof module!=='undefined' && module.exports)module.exports=root.SmartReportPairs;
})(typeof globalThis!=='undefined'?globalThis:window);
