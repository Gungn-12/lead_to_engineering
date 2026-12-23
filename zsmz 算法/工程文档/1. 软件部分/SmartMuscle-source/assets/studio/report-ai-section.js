'use strict';

(function (root) {
  const focusNames = Object.freeze({overview:'整体复盘',technique:'动作姿态与节律',effort:'发力与疲劳线索'});
  const data = () => root.SmartReportAIData || (typeof require === 'function' && require('./report-ai-evidence.js'));
  const esc = v => String(v).replace(/[&<>"']/g,c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));

  const references={
    source:['protocol','数据来源'],task:['protocol','任务协议'],duration_s:['feedback','记录时长'],
    emg:['stages','肌电输入'],imu:['protocol','惯性通道'],shape:['stages','形变标定'],
    rpe:['evolution','本人用力评分'],posture:['feedback','姿态证据'],
    reps:['stages','完整动作数'],mean_period_s:['stages','动作节律'],
    rpe_first:['evolution','首次用力评分'],rpe_last:['evolution','末次用力评分'],
    rms_mean_uv:['stages','肌电幅度均值'],mdf_mean_hz:['stages','中值频率均值'],
    rms_delta_uv:['evolution','分段肌电幅度'],mdf_delta_hz:['evolution','分段中值频率'],
    posture_checked:['feedback','已评动作数'],posture_passed:['feedback','姿态符合数'],
    mean_shape_mm:['stages','逐次局部形变']
  };
  function scope(s,evidence) {
    return JSON.stringify([s.id,s.source,evidence]);
  }
  function read(s,evidence) {
    const record=s.protocol?.aiInsight;
    if (!record || record.version!==1 || s.source==='bench' || s.benchEvidence ||
        !Object.hasOwn(focusNames,record.focus)) return null;
    const api=data();
    const current=evidence || api.build(s);
    if (record.scope!==scope(s,current) || !api.validateNarrative(record.narrative,current)) return null;
    return {focus:record.focus,narrative:record.narrative,evidence:current};
  }
  function create(s,evidence,narrative,focus) {
    if (!Object.hasOwn(focusNames,focus) || !data().validateNarrative(narrative,evidence)) return null;
    return {version:1,scope:scope(s,evidence),focus,narrative};
  }
  function html(s) {
    if (!s.protocol?.aiInsight || s.source==='bench' || s.benchEvidence) return '';
    // Imported archives may contain a result created by a different evidence schema.
    try {
      const valid=read(s);
      if (!valid) return '';
      const {narrative,evidence,focus}=valid, api=data();
      const byId=new Map(evidence.facts.map(f=>[f.id,f]));
      const paragraphs=narrative.paragraphs.map(p=>{
        const links=p.refs.map(id=>{
          const ref=references[id];
          if(!ref) return esc(api.describeFact(byId.get(id)));
          const target=ref[0]==='feedback'?'training-feedback':'chapter-'+ref[0];
          return '<a href="#'+target+'">'+esc(ref[1])+'</a>';
        });
        return '<div class="ai-report-paragraph"><p>'+esc(api.expand(p.text,evidence))+'</p><small>本段依据　'+links.join(' · ')+'</small></div>';
      }).join('');
      return '<section class="report-section ai-report-insight" id="ai-insight"><h2>AI 训练解读</h2><p class="caption">'+
        esc(focusNames[focus])+' · 由模型根据本场指标生成</p>'+paragraphs+'</section>';
    } catch {
      return '';
    }
  }
  root.SmartReportAISection={focusNames,read,scope,create,html};
  if (typeof module!=='undefined' && module.exports) module.exports=root.SmartReportAISection;
})(typeof globalThis==='undefined'?window:globalThis);
