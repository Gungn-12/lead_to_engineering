'use strict';

(function (root) {
  const categories = {
    source: {device:'本场来自项目设备记录', public:'本场来自公开受试者示例', bench:'本场来自非人体台架记录', import:'本场来自导入记录'},
    task: {dynamic:'本场为动态动作任务', isometric:'本场为等长保持任务', grip:'本场为握力练习', observation:'本场为静息或恢复观察', bench:'台架记录用于核对采集链路'},
    emg: {windows:'本场取得可分析的肌电窗', samples:'已收到肌电采样，尚无完整有效肌电窗', missing:'本场缺少肌电采样'},
    imu: {present:'本场记录了惯性传感器信号', missing:'本场缺少惯性传感器采样'},
    shape: {mm:'本场有已标定的局部形变采样', raw:'机械输入仅保留原始读数，尚无可核对的毫米形变', pressure:'本场机械通道记录 FMG 压力', missing:'本场缺少柔性形变采样'},
    rpe: {recorded:'本场包含本人填写的用力评分', missing:'本场缺少有效的本人用力评分', na:'台架记录不适用本人用力评分'},
    posture: {manual:'姿态结果来自人工逐次复核', camera:'姿态结果来自同步侧面摄像规则', missing:'本场缺少可用于逐次评价姿态的证据', na:'本场任务不适用动态姿态符合度'}
  };
  // Bounds are transport limits, not physiological thresholds. Values outside them are omitted.
  const numbers = {
    duration_s: ['记录时长为',' 秒',0,2678400],
    reps: ['IMU 识别的完整动作共 ',' 次',0,2000000,true],
    mean_period_s: ['完整动作的平均用时为',' 秒/次',0,3600],
    rpe_first: ['首次本人用力评分为 ','/20',6,20,true],
    rpe_last: ['末次本人用力评分为 ','/20',6,20,true],
    rpe_delta: ['末次本人用力评分较首次',' 分',-14,14,true],
    peak_rpe_s: ['首次达到本场最高用力评分的时刻在距开始 ',' 秒',0,2678400],
    first_deviation_s: ['IMU 首次标出动作幅度或用时偏离参考的起点在距开始 ',' 秒',0,2678400],
    period_cv_delta_pp: ['按时长三等分，后段动作周期变异系数较前段',' 个百分点',-10000,10000],
    rms_mean_uv: ['全场有效窗的平均 RMS 为 ',' μV',0,1000000],
    mdf_mean_hz: ['全场有效窗的平均 MDF 为 ',' Hz',0,10000],
    rms_delta_uv: ['按时长三等分，后段相对前段的 RMS 中位数变化为 ',' μV',-1000000,1000000],
    mdf_delta_hz: ['按时长三等分，后段相对前段的 MDF 中位数变化为 ',' Hz',-10000,10000],
    posture_checked: ['可按本场姿态参考评估的动作共 ',' 次',1,2000000,true],
    posture_passed: ['已评动作中符合本场姿态参考的有 ',' 次',0,2000000,true],
    mean_shape_mm: ['有效完整动作内的局部形变峰谷差平均为 ',' mm',0,100000]
  };
  const required = Object.keys(categories);
  const own = (object, key) => Object.prototype.hasOwnProperty.call(object,key);
  const exactKeys = (v, keys) => v !== null && typeof v === 'object' && !Array.isArray(v) &&
    Object.keys(v).length===keys.length && keys.every(k=>own(v,k));
  const isNumber = (id,n) => {
    const spec=numbers[id];
    return Number.isFinite(n) && n>=spec[2] && n<=spec[3] && (!spec[4] || Number.isInteger(n));
  };
  function validFact(fact) {
    if(!exactKeys(fact,['id','value']) || typeof fact.id!=='string') return false;
    const {id,value}=fact;
    if(own(categories,id)) return typeof value==='string' && own(categories[id],value);
    return own(numbers,id) && isNumber(id,value);
  }
  function describeFact(fact) {
    if(!validFact(fact)) return '';
    const {id,value}=fact;
    if(own(categories,id)) return categories[id][value];
    const [name,unit]=numbers[id];
    if(['rpe_delta','period_cv_delta_pp','rms_delta_uv','mdf_delta_hz'].includes(id)){
      const leading=name.replace(/变化为 $/u,'');
      if(value===0)return leading+'持平';
      return leading+(value>0?'增加 ':'降低 ')+Math.abs(value)+unit;
    }
    return name+value+unit;
  }
  function validateEvidence(evidence) {
    if(!exactKeys(evidence,['version','facts']) || evidence.version!==1 || !Array.isArray(evidence.facts) ||
        evidence.facts.length<required.length || evidence.facts.length>required.length+Object.keys(numbers).length) return false;
    const fields = new Map();
    for(const f of evidence.facts){
      if(!validFact(f) || fields.has(f.id)) return false;
      fields.set(f.id,f.value);
    }
    if(!required.every(id=>fields.has(id))) return false;
    const bench=fields.get('source')==='bench', task=fields.get('task');
    if(bench!==(task==='bench') || bench!==(fields.get('rpe')==='na')) return false;
    if(bench && [...fields.keys()].some(id=>own(numbers,id) && id!=='duration_s')) return false;
    if(task!=='dynamic' && fields.get('posture')!=='na') return false;
    if((fields.get('rpe')==='recorded')!==fields.has('rpe_last') || (fields.has('rpe_first')&&!fields.has('rpe_last'))) return false;
    if(fields.has('rpe_delta') && (!fields.has('rpe_first') || fields.get('rpe_delta')!==fields.get('rpe_last')-fields.get('rpe_first')))return false;
    for(const id of ['peak_rpe_s','first_deviation_s']){
      if(fields.has(id) && (!fields.has('duration_s') || fields.get(id)>fields.get('duration_s')))return false;
    }
    if(fields.has('peak_rpe_s') && fields.get('rpe')!=='recorded') return false;
    if((fields.has('period_cv_delta_pp') || fields.has('first_deviation_s')) && !(fields.get('reps')>0)) return false;
    const assessed=['camera','manual'].includes(fields.get('posture'));
    if(assessed!==fields.has('posture_checked') || assessed!==fields.has('posture_passed') ||
        (assessed && fields.get('posture_passed')>fields.get('posture_checked'))) return false;
    if((fields.has('reps') || fields.has('mean_period_s')) && (task!=='dynamic'||fields.get('imu')!=='present')) return false;
    if((fields.has('mean_shape_mm') || fields.has('mean_period_s')) && !(fields.get('reps')>0)) return false;
    if(fields.has('mean_shape_mm')&&fields.get('shape')!=='mm') return false;
    if([...fields.keys()].some(id=>id.startsWith('rms_')||id.startsWith('mdf_')) && fields.get('emg')!=='windows') return false;
    return true;
  }
  function measuredMean(values) {
    const valid=values.filter(v=>Number.isFinite(v)&&v>=0);
    return valid.length?valid.reduce((sum,v)=>sum+v,0)/valid.length:null;
  }
  function periodCV(reps) {
    const times=reps.map(r=>r.duration_s).filter(t=>Number.isFinite(t)&&t>0);
    if(times.length<3)return null;
    const mean=measuredMean(times);
    return Number((100*Math.sqrt(times.reduce((sum,t)=>sum+(t-mean)**2,0)/times.length)/mean).toFixed(1));
  }
  function build(session) {
    // Server-side validation imports this file alone. Session processing modules are used only in the browser/analysis engine.
    const node=typeof module!=='undefined' && module.exports;
    const monitor=node?require('./monitor.js'):root.SmartMonitor;
    const forms=node?require('./form-review.js'):root.SmartFormReview;
    const segments=node?require('./report-segments.js'):root.SmartReportSegments;
    const s=session||{}, raw=s.raw||{}, config=s.config||{};
    const bench=s.source==='bench'||Boolean(s.benchEvidence);
    const task=bench?'bench':monitor.mode(s);
    const streams=['emg','imu','flex'].map(k=>raw[k]).filter(a=>a?.length&&Number.isFinite(a[0].t_ms)&&Number.isFinite(a.at(-1).t_ms));
    const start=Math.min(...streams.map(a=>a[0].t_ms)), end=Math.max(...streams.map(a=>a.at(-1).t_ms));
    const hasSpan=(row)=>Number.isFinite(row.t0) && Number.isFinite(row.t1) && row.t0>=start && row.t1>row.t0 && row.t1<=end;
    const windows=raw.emg?.length?(s.windows||[]).filter(w=>hasSpan(w)&&Number.isFinite(w.rms)&&w.rms>=0):[];
    const ratings=(s.events||[]).filter(e=>!bench && e.kind==='rpe' && Number.isInteger(e.rpe) && e.rpe>=6 && e.rpe<=20 && e.t0>=start && e.t0<=end).sort((a,b)=>a.t0-b.t0);
    const form=!bench && task==='dynamic'?forms.summarize(s):null;
    const assessed=form && isNumber('posture_checked',form.eligible) && isNumber('posture_passed',form.passed) && form.passed<=form.eligible;
    const shape=!raw.flex?.length?'missing':config.mechanicalKind==='fmg'?'pressure':monitor.calibratedFlex(config)&&raw.flex.some(r=>Number.isFinite(r.mm))?'mm':'raw';
    const statuses={
      source:bench?'bench':s.source==='public'?'public':s.source==='device'?'device':'import', task,
      emg:windows.length?'windows':raw.emg?.length?'samples':'missing',imu:raw.imu?.length?'present':'missing',shape,
      rpe:bench?'na':ratings.length?'recorded':'missing',
      posture:task!=='dynamic'?'na':assessed?(form.source==='人工逐次复核'?'manual':'camera'):'missing'
    };
    const facts=Object.entries(statuses).map(([id,value])=>({id,value}));
    const put=(id,n,digits=2)=>{if(isNumber(id,n))facts.push({id,value:Number(n.toFixed(digits))})};
    put('duration_s',(end-start)/1000);
    if(!bench){
      const wholeSessionThirds=!(s.events||[]).some(e=>e.kind==='protocol_phase');
      if(ratings.length>1){
        put('rpe_first',ratings[0].rpe);
        put('rpe_delta',ratings.at(-1).rpe-ratings[0].rpe);
      }
      if(ratings.length){
        put('rpe_last',ratings.at(-1).rpe);
        const peak=ratings.reduce((a,b)=>b.rpe>a.rpe?b:a);
        if(isNumber('duration_s',(end-start)/1000))put('peak_rpe_s',(peak.t0-start)/1000);
      }
      if(assessed){put('posture_checked',form.eligible);put('posture_passed',form.passed);}
      if(task==='dynamic' && raw.imu?.length && config.motionEnabled!==false){
        const reps=(s.reps||[]).filter(hasSpan);
        put('reps',reps.length);
        if(reps.length){
          put('mean_period_s',measuredMean(reps.map(r=>r.duration_s)));
          const deviation=(s.events||[]).filter(e=>e.kind==='quality'&&hasSpan(e)).sort((a,b)=>a.t0-b.t0)[0];
          if(deviation && isNumber('duration_s',(end-start)/1000))put('first_deviation_s',(deviation.t0-start)/1000);
          if(wholeSessionThirds){
            const third=(end-start)/3;
            const early=periodCV(reps.filter(r=>r.t1<=start+third));
            const late=periodCV(reps.filter(r=>r.t0>=end-third));
            if(early!==null && late!==null)put('period_cv_delta_pp',late-early,1);
          }
          if(shape==='mm')put('mean_shape_mm',measuredMean(reps.map(r=>r.flex?.amplitude_mm)));
        }
      }
      if(windows.length){
        put('rms_mean_uv',measuredMean(windows.map(w=>w.rms)));
        put('mdf_mean_hz',measuredMean(windows.map(w=>w.mdf)));
        if(wholeSessionThirds){
          const rows=segments.summarize(s).rows;
          if(rows.length===3){
            const [early,,late]=rows;
            if(Math.min(early.windows,late.windows)>=3)put('rms_delta_uv',late.rms-early.rms,1);
            if(Math.min(early.mdfWindows,late.mdfWindows)>=3)put('mdf_delta_hz',late.mdf-early.mdf,1);
          }
        }
      }
    }
    return {version:1,facts};
  }

  const placeholder=/\{\{([a-z][a-z0-9_]*)\}\}/g;
  function expand(text,evidence) {
    const facts=new Map(evidence.facts.map(f=>[f.id,f]));
    return text.replace(placeholder,(_,id)=>describeFact(facts.get(id)));
  }
  function validateNarrative(draft,evidence) {
    if(!validateEvidence(evidence)||!exactKeys(draft,['paragraphs'])||!Array.isArray(draft.paragraphs)||
        draft.paragraphs.length<1||draft.paragraphs.length>4) return false;
    const available=new Set(evidence.facts.map(f=>f.id));
    return draft.paragraphs.every(p=>{
      if(!exactKeys(p,['text','refs'])||typeof p.text!=='string'||!p.text.trim()||p.text.length>400||
          !Array.isArray(p.refs)||p.refs.length<1||p.refs.length>8||new Set(p.refs).size!==p.refs.length) return false;
      const used=new Set([...p.text.matchAll(placeholder)].map(m=>m[1]));
      if(used.size!==p.refs.length || !p.refs.every(id=>available.has(id)&&used.has(id)))return false;
      const free=p.text.replace(placeholder,'').normalize('NFKC');
      // Measurements and trends are written only by the deterministic fact renderer.
      if(/[\p{N}{}<>\[\]#`%％°]|[\u0000-\u001F\u007F\u200B-\u200F\u202A-\u202E\u2066-\u2069]|https?:|www\./iu.test(free))return false;
      if(/[〇零一二两三四五六七八九十百千万半点]+\s*(?:分(?:钟)?|秒|次|千克|公斤|斤|组|毫[米秒]|厘米|微伏|赫兹|倍|成|度|个百分点)|百分之|千分之/u.test(free))return false;
      if(/诊断|确诊|疾病|损伤|受伤|危险|安全继续|治疗|药物|处方|加重|增重|加量|加练|力竭|减重|减负|增肌效果|肌肉增长|绝对肌力|必然|保证|证明|证实/u.test(free))return false;
      // A question about an observed segment (e.g. “回看动作幅度是否降低”) is a useful review cue.
      // An assertion of change must come from a validated directional fact instead.
      const claim=/姿势(?:标准|规范|准确|正确)|(?:形变|围度)(?:稳定|明显|已恢复)|升[高降]|上升|下降|降低|增加|减少|提高|变[高低大小快慢]|飙升|衰减|异常|正常|达标|完全正确|标准动作|姿态(?:标准|规范|准确)|动作(?:标准|规范|准确)|(?:形变|肌电|节律|姿态)(?:良好|平稳|合格)|负荷(?:适中|过高|过低)|无需休息|无需复核|明显疲劳|已经疲劳|已疲劳|未疲劳|过度训练|(?:很|非常|极其|明显|更加|较|更)(?:高|低|累|疲劳|稳定|规范|准确)/u;
      for(const clause of free.split(/[。，、！？；;!?]/u)){
        const finding=claim.exec(clause);
        if(finding&&!/(?:是否|有没有|有无)/u.test(clause.slice(0,finding.index)))return false;
      }
      return true;
    });
  }
  const api={build,validateEvidence,describeFact,validateNarrative,expand};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  else root.SmartReportAIData=api;
})(typeof globalThis==='undefined'?window:globalThis);
