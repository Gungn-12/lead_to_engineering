'use strict';

(function (root) {
  const node = typeof module !== 'undefined' && module.exports;
  const monitor = node ? require('./monitor.js') : root.SmartMonitor;
  const insights = node ? require('./insights.js') : root.SmartInsights;
  const segments = node ? require('./report-segments.js') : root.SmartReportSegments;
  const reviews = node ? require('./report-review-points.js') : root.SmartReportReviewPoints;
  const evaluation = node ? require('./report-evaluation.js') : root.SmartReportEvaluation;
  const associations = node ? require('./report-associations.js') : root.SmartReportAssociations;
  const traces = node ? require('./report-traces.js') : root.SmartReportTraces;
  const protocol = node ? require('./report-protocol.js') : root.SmartReportProtocol;
  const evolution = node ? require('./report-evolution.js') : root.SmartReportEvolution;
  const context = node ? require('./report-context.js') : root.SmartReportContext;
  const cohort = node ? require('./report-cohort.js') : root.SmartReportCohort;
  const pairs = node ? require('./report-pairs.js') : root.SmartReportPairs;
  const escape = value => String(value ?? '—').replace(/[&<>"']/g, char => (
    {'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[char]
  ));
  const format = (n, digits = 1) => Number.isFinite(n) ? Number(n.toFixed(digits)).toLocaleString('zh-CN') : '—';
  function table(headers, rows) {
    return '<div class="detail-table"><table><thead><tr>' + headers.map(h=>'<th scope="col">'+escape(h)+'</th>').join('') +
      '</tr></thead><tbody>' + rows.map(row=>'<tr>'+row.map((v,i)=>i===0 ? '<th scope="row">'+escape(v)+'</th>' : '<td>'+escape(v)+'</td>').join('')+'</tr>').join('') + '</tbody></table></div>';
  }
  function section(title, body) {
    return '<section class="detail-chapter"><h2>'+escape(title)+'</h2>'+body+'</section>';
  }
  function jointChange(rows) {
    // Equal-duration thirds of an unmarked record can be compared without treating rest as a set.
    if (rows.length !== 3 || rows[0].label !== '前段' || rows[2].label !== '后段') return '';
    const first=rows[0], last=rows[2];
    if (Math.min(first.windows,last.windows,first.mdfWindows,last.mdfWindows)<3 || ![first.rms,last.rms,first.mdf,last.mdf].every(Number.isFinite)) return '';
    const deltaText=(a,b,unit)=>Math.abs(b-a)<0.05?'相近':(b>a?'增加 ':'降低 ')+format(Math.abs(b-a))+' '+unit;
    const rpe=first.rpe.length && last.rpe.length
      ? '两段的末次自评分别为 '+first.rpe.at(-1)+' 和 '+last.rpe.at(-1)+' 分。' : '';
    const reading=last.rms>first.rms && last.mdf<first.mdf
      ? '后段出现了幅度升高、频谱中点降低的组合，值得回看当时的动作速度、负荷和佩戴状态。'
      : '可用同一时段的动作节律和原始信号，复核肌电读数是否随着动作方式改变。';
    return '<p><strong>前后段合起来看</strong>　'+escape('后段相较前段，RMS 中位数'+deltaText(first.rms,last.rms,'μV')+
      '，MDF 中位数'+deltaText(first.mdf,last.mdf,'Hz')+'。'+rpe+reading)+'</p>';
  }
  function segmentChapter(phases) {
    const rows = phases.rows.map(r=>[r.label,format(r.start_s)+'–'+format(r.end_s),r.windows,format(r.rms),format(r.mdf),r.reps,r.rpe.join('、') || '—']);
    const chart = rows.length ? table(['阶段','距开始（秒）','完整肌电窗','RMS（μV）','MDF（Hz）','完成动作（次）','本人 RPE'],rows) : '';
    return section('训练过程逐段复盘','<p>'+escape(phases.basis)+'</p>'+chart+jointChange(phases.rows)+'<p>'+escape(phases.interpretation)+'</p>'+
      (rows.length ? '<p class="caption">表中肌电值是完全落入该段的有效滑动窗中位数。首页的前后变化选用互不重叠的窗，两处读数可能略有差异。动作按完成时刻归段，评分按实际填写时刻归段。</p>' : ''));
  }
  function summary(values, unit, includeVariation = false) {
    const valid = values.filter(Number.isFinite);
    if (!valid.length) return '缺少有效测量';
    const mean = valid.reduce((sum,value)=>sum+value,0) / valid.length;
    let result = '平均 '+format(mean,2)+' '+unit+'（'+valid.length+' 个值）';
    if (includeVariation && valid.length>=3 && mean>0) {
      const squared = valid.reduce((sum,v)=>sum+(v-mean)**2,0);
      result += '，变异系数 '+format(100*Math.sqrt(squared/valid.length)/mean)+'%';
    }
    return result;
  }
  function movementAndShape(s, phases, reps, start) {
    const c=s.config||{}, flex=s.raw?.flex||[];
    const rows=[];
    const dynamic = monitor.mode(s)==='dynamic';
    const active=dynamic && c.motionEnabled!==false;
    const movement=active && s.raw?.imu?.length ? reps : [];
    const why=!active?'本场任务不按动态重复评估':!s.raw?.imu?.length?'本场缺少 IMU 采样':'未识别完整重复';
    const span=movement.length ? (movement.at(-1).t1-movement[0].t0)/1000 : 0;
    rows.push(['动作频率',span>0?format(60*movement.length/span)+' 次/分钟':why,'从首次动作开始至末次完成，包含中间停顿。']);
    for(const [label,key,unit,variation,explanation] of [
      ['向心用时','concentric_s','秒',true,'主轴在设定向心方向持续运动的时长。'],
      ['离心用时','eccentric_s','秒',true,'回程时长。变异系数反映同组各次的离散程度。'],
      ['单次角度行程','rom_deg','°',false,'臂带所在节段沿主轴的相对角度范围。'],
      ['单次峰值角速度','peak_dps','°/秒',false,'先取每个动作主轴角速度的最大绝对值，再跨动作求平均。']
    ]) rows.push([label,movement.length?summary(movement.map(r=>r[key]),unit,variation):why,explanation]);
    const rests=phases.rows.filter(p=>p.label==='组间休息');
    rows.push(['组间休息',rests.length?summary(rests.map(p=>p.end_s-p.start_s),'秒',true):'未标记组间休息','仅计入明确标为组间休息的区间。']);
    if (!flex.length || c.mechanicalKind==='fmg' || !monitor.calibratedFlex(c)) {
      const status = !flex.length?'缺少柔性通道':c.mechanicalKind==='fmg'?'本场记录了 FMG 压力':'仅有未标定的原始读数';
      rows.push(['形变与恢复',status,'形变幅度（mm）、上升时间、形变与肌电峰值时差、恢复时间均需同场连续、经标定的局部形变。']);
    } else {
      const measures=movement.map(r=>r.flex).filter(Boolean);
      if (movement.length) rows.push(['逐次局部形变幅度',summary(measures.map(f=>f.amplitude_mm),'mm'),'每次完整动作内取局部形变的最大值与最小值之差。'],
        ['形变上升时间',summary(measures.map(f=>f.rise_s),'秒'),'从该次幅度的 10% 上升至 90% 所需时间。'],
        ['形变与肌电峰值时差',summary(measures.map(f=>f.lag_s),'秒'),'正值表示形变峰晚于同次动作的肌电包络峰；佩戴松紧和材料迟滞也会改变时差。']);
      else {
        for (const phase of phases.rows) {
          const {flex: shape}=monitor.segmentFeatures(s,start+phase.start_s*1000,start+phase.end_s*1000);
          rows.push([phase.label+'局部形变',shape ? '峰谷差 '+format(shape.amplitude_mm,2)+' mm' : '缺少覆盖整段的连续标定读数',
            '比较同一佩戴位置在该段内的变化。']);
        }
      }
      const recovery=monitor.recovery(s);
      if (!recovery.rows.length) rows.push(['恢复期局部读数','证据待补',recovery.reason]);
      for (const [i,r] of recovery.rows.entries()) rows.push(['恢复段 '+(i+1),Number.isFinite(r.return_s)?format(r.return_s)+' 秒后回到基线带':'未确认返回',r.reason]);
    }
    return section('动作节律与局部形变',table(['观察项','本场读数','怎样理解'],rows));
  }
  function muscleFeatures(windows) {
    const features=[
      ['均方根 RMS','rms','μV','反映电极附近这段时间的肌电幅度。'],
      ['平均绝对值 MAV','mav','μV','取肌电绝对值的平均，可与 RMS 对照观察幅度。'],
      ['过零数 ZC','zc','次/窗','信号跨过零线且变化超过门槛的次数。'],
      ['斜率符号变化 SSC','ssc','次/窗','超过门槛的局部转折次数，噪声也会影响它。'],
      ['中值频率 MDF','mdf','Hz','将功率谱分为相等两半的频率。'],
      ['平均频率 MNF','mnf','Hz','按频谱功率加权的平均频率。']
    ];
    return features.map(([name,key,unit,explanation])=>[name,summary(windows.map(w=>w[key]),unit),explanation]);
  }
  function muscleAndQuality(s, quality) {
    const windows=s.windows||[], c=s.config||{};
    const fatigue=(s.events||[]).filter(e=>e.kind==='fatigue_trend').length;
    let finding='缺少本场同负荷肌电参考，无法按相对参考规则评估疲劳相关变化。';
    if (c.fatigueEnabled===false) finding='本场任务关闭了疲劳提示。';
    else if (!windows.length) finding='尚无可用于疲劳比较的连续有效肌电窗。';
    else if (Number.isFinite(s.baseline?.rms)&&s.baseline.rms>0&&Number.isFinite(s.baseline?.mdf)&&s.baseline.mdf>0)
      finding='相对同负荷参考，记录到 '+fatigue+' 段 RMS 升高、MDF 下降的联合提示。规则要求连续 3 个有效窗满足 RMS 超过参考的 110%、MDF 低于参考的 90%。';
    return section('肌肉激活与疲劳线索','<p>'+escape(finding)+' 单次幅度或频率变化还会受到负荷、发力角度和电极接触的影响。</p>'+
      table(['肌电特征','全场有效窗均值','读法'],muscleFeatures(windows))+
      '<p class="caption">肌电窗覆盖 '+format(quality.covered_s)+' 秒。滑动窗彼此重叠，覆盖时长已合并重叠部分。表面肌电描述电极附近的活动，无法直接推算绝对肌力、深部肌肉活动或肌纤维横截面积。</p>');
  }
  const helpers={section,table,escape};
  // One layout drives navigation, required content and ordering for all individual reports.
  const chapters=[
    {id:'protocol',label:'设备与协议',topics:['task','hardware','sampling']},
    {id:'stages',label:'动作与肌电',topics:['phases','motion','muscle','detection']},
    {id:'evolution',label:'疲劳进程与用力感',topics:['evolution','rpe']},
    {id:'replay',label:'信号与片段回看',topics:['traces','review']},
    {id:'quality',label:'异常与解释边界',topics:['context']},
    {id:'study',label:'跨人评估与重复测量',topics:['events','cohort','pairs']}
  ];
  function renderChapters(content) {
    const navigation=chapters.map(({id,label})=>'<a href="#chapter-'+id+'">'+label+'</a>').join('');
    const groups=chapters.map(({id,label,topics})=>{
      const blocks=topics.map(key=>{
        const body=content[key];
        if(typeof body!=='string' || !body.trim()) throw Error('报告模板缺少「'+label+'」的必备内容');
        return '<div data-report-topic="'+key+'">'+body+'</div>';
      });
      return '<div id="chapter-'+id+'" class="report-group">'+blocks.join('')+'</div>';
    });
    return '<div class="training-detail" data-report-template="smartmuscle.project.v1"><nav class="report-contents" aria-label="报告章节"><strong>报告目录</strong>'+
      navigation+'</nav>'+groups.join('')+'</div>';
  }
  function verifyDocument(html,bench) {
    if(typeof html!=='string') throw Error('报告文档未生成');
    const bodyStart=html.indexOf('<body>');
    const appendix=html.indexOf('<details class="session-evidence">',bodyStart);
    const body=html.slice(bodyStart,appendix<0?undefined:appendix);
    if(bodyStart<0 || !body.includes('data-report-template="smartmuscle.project.v1"')) throw Error('完整报告模板未载入');
    const header=bench?'台架链路验证报告':'本次训练反馈报告';
    if(!body.includes('<h1>'+header+'</h1>')) throw Error('报告类型与本场记录不一致');
    if(!bench){
      const feedback=body.slice(0,body.indexOf('data-report-template='));
      for(const label of ['训练用力程度','训练姿态符合度','肌肉激活程度','前后段表现']){
        if(!feedback.includes('<h3>'+label+'</h3>')) throw Error('训练者反馈缺少「'+label+'」');
      }
    }
    const matches=[...body.matchAll(/id="chapter-([^"]+)" class="report-group"|data-report-topic="([^"]+)"/g)]
      .map(match=>match[1]?'chapter-'+match[1]:match[2]);
    let cursor=0;
    for(const {id,label,topics} of chapters){
      for(const expected of ['chapter-'+id,...topics]){
        if(matches[cursor++]!==expected) throw Error('报告的「'+label+'」栏目不完整');
      }
    }
    if(cursor!==matches.length) throw Error('报告含有重复栏目');
  }
  function eventMethod(s) {
    const conf=s.config||{}, events=s.events||[];
    const dynamic=monitor.mode(s)==='dynamic' && conf.motionEnabled!==false;
    const counts=kind=>events.filter(e=>e.kind===kind).length;
    const hasIMU=Boolean(s.raw?.imu?.length);
    const rows=[
      ['动作分割',dynamic && hasIMU ? (s.reps||[]).length+' 次完整动作':'本场缺少适用的动态 IMU 记录',
        '动作分割沿 IMU 主轴识别向心、保持和离心；周期须在 0.8–15 秒内'+(Number.isFinite(conf.minRom)?'，角度行程至少 '+conf.minRom+'°':'')+'。'],
      ['姿态与节律变化提示',dynamic && hasIMU && (s.reps||[]).length>=4?counts('quality')+' 段参考偏离':'待建立动作参考',
        '第四次起与前三次的中位数比较：行程低于参考的 80% 或单次用时超过参考的 140% 时标记。可结合录像和人工标注复核动作质量。'],
      ['肌肉状态事件',s.restBaseline && s.raw?.emg?.length?counts('activation')+' 段肌电活动':'待静息参考与有效肌电输入',
        '相对静息水平识别活动起止，可用于等长保持和握力任务。疲劳相关提示另用同负荷肌电参考。']
    ];
    return section('动作分割、肌肉状态事件与规则提示',table(['检测项','本场结果','检测依据'],rows)+
      '<p>采集中，「实时监测」随新采样更新肌电、角速度和机械读数。结束后，可在报告工具栏选取重点片段，打开原始曲线。当前记录可核对网页提示；板端声光或振动提示的触发与延迟需另有固件日志或现场测量。</p>');
  }
  function html(s, related={}) {
    const quality=insights.quality(s);
    const coupling=associations.summarize(s);
    const review=reviews.summarize(s);
    const reasons=review.points.map(x=>'<li><strong>'+escape(x.time)+' · '+escape(x.title)+'</strong><p>'+escape(x.detail)+'</p></li>').join('');
    const startTimes=quality.streams.filter(r=>r.n).map(r=>s.raw[r.stream][0].t_ms);
    const endTimes=quality.streams.filter(r=>r.n).map(r=>s.raw[r.stream].at(-1).t_ms);
    const overlap=startTimes.length>=2?Math.max(0,Math.min(...endTimes)-Math.max(...startTimes))/1000:null;
    const names={emg:'表面肌电',imu:'惯性运动',flex:s.config?.mechanicalKind==='fmg'?'FMG 压力':'柔性形变'};
    const c=s.config||{};
    const inputUnits={uV:'μV',mV:'mV',V:'V',adc:'ADC 码'};
    const units={
      emg:c.emgUnit && c.emgUnit!=='uV' ? (inputUnits[c.emgUnit]||c.emgUnit)+' 输入，统一为 μV' : 'μV',
      imu:'加速度 m/s²、角速度 rad/s；主轴曲线 °/秒',
      flex:Number.isFinite(c.flexSlope)&&monitor.calibratedFlex(c)&&c.mechanicalKind!=='fmg'?(c.flexUnit||'原始值')+'，局部标定后为 mm':c.flexUnit||'未记录'
    };
    const rows=quality.streams.map(r=>[names[r.stream],r.n?units[r.stream]:'—',r.n,format(r.observed_hz,2),r.n?s.stats?.[r.stream]?.missing??'未记录':'—',r.n?s.stats?.[r.stream]?.gaps??'未记录':'—']);
    const evidence=section('本场数据的质量与时间对齐',table(['通道','记录单位','采样点','时轴估算 Hz','缺号点','时间缺口'],rows)+
      '<p>'+(overlap===null?'缺少两路可比较的时间范围。':'已接入通道的记录时轴交集为 '+format(overlap)+' 秒。交集反映时间覆盖，物理同步精度仍需用板端时钟和标定记录核验。')+'</p>');
    const phases=segments.summarize(s);
    const rpe=section('本人用力感与传感器读数','<p>'+escape(coupling.headline)+'</p>'+
      table(['与 RPE 配对的指标','配对评分数','Pearson r','解读'],coupling.rows)+'<p class="caption">'+escape(coupling.evidence)+'</p>');
    const highlights=section('优先回看与下次记录',(reasons?'<ol class="review-list">'+reasons+'</ol>':'<p>本场记录没有可定位的重点事件。</p>')+
      '<h3>下次记录时</h3><ul>'+review.next.map(x=>'<li>'+escape(x)+'</li>').join('')+'</ul>');
    return renderChapters({
      task:protocol.protocol(s,phases,helpers), hardware:protocol.hardware(s,helpers), sampling:evidence,
      phases:segmentChapter(phases), motion:movementAndShape(s,phases,s.reps||[],Math.min(...startTimes)),
      muscle:muscleAndQuality(s,quality), detection:eventMethod(s), evolution:evolution.html(s,phases), rpe,
      traces:traces.html(s), review:highlights, context:context.html(s,helpers,phases),
      events:section('本场动作事件的独立验证',table(['验证项','结果与依据'],evaluation.detectorRows(s))),
      cohort:cohort.html(s,helpers,related.study), pairs:pairs.html(s,helpers,related.pair)
    });
  }
  function benchProject(s,{sampling,plots,continuity,provenance}) {
    return renderChapters({
      task:section('台架采集协议','<p>本场为非人体台架记录，用于检查输入、传输与分析。人体训练协议中的负荷、向心与离心、组间休息及终止条件在佩戴采集时记录。</p>'),
      hardware:protocol.hardware(s,helpers),sampling:section('各通道实际收到多少数据',sampling),
      phases:section('采集阶段','<p>本场检查板端采样时间和数据连续性。人体训练分段需要同场的任务起止标记。</p>'),
      motion:section('动作节律与局部形变','<p>IMU 可核对主轴角速度。CH4 保留 ADC 原始输入。训练动作次数、向心和离心用时、幅度及节律变异需人体动作记录；局部形变、上升时间和滞后还需柔性元件及标定。</p>'),
      muscle:section('肌电输入的特征计算',table(['电输入特征','台架有效窗均值','特征含义'],muscleFeatures(s.windows||[]))+'<p>这些读数用于复核信号处理，训练者激活程度需结合人体佩戴数据。</p>'),
      detection:section('动作姿态与状态检测','<p>台架缺少训练动作、同步录像和独立姿态标注，本场姿态符合度不适用。</p>'),
      evolution:section('疲劳进程与恢复','<p>肌电频谱、动作节律和标定形变的训练趋势需在同负荷的人体训练及恢复阶段进行比较。</p>'),
      rpe:section('本人用力感与传感器读数','<p>台架没有训练者，本场 RPE 及其与肌电、节律、局部形变的关联均不适用。</p>'),
      traces:section('抽样曲线预览',plots),review:section('优先回看的链路问题','<p>'+escape(continuity)+'</p>'),
      context:section('异常与多模态解释边界','<p>通道缺失、序号跳变与时间间断见本场采集表。运动伪迹、休息或静止、体位切换、转身和传感器位移需人体任务标记；汗液和皮肤阻抗需佩戴记录，柔性传感器迟滞需实际加载、卸载标定。</p>'),
      events:section('链路验证依据',provenance),
      cohort:section('七种模态的识别与用力感预测','<p>EMG、IMU、柔性形变、EMG＋IMU、EMG＋柔性、IMU＋柔性和三模态需要在同批有人体标签的记录上按受试者划分训练集与测试集。本场无法计算动作分类 F1、RPE 预测误差或融合收益。</p>'),
      pairs:section('左右侧节律、个体差异与重复测量','<p>台架记录没有人体侧别或受试者配对。双侧时间对称性需同一人同任务的左右侧动作，重复测量一致性（ICC）需多名受试者的同条件复测。</p>')
    });
  }
  root.SmartReportDetail={html,benchProject,verifyDocument};
  if(node) module.exports=root.SmartReportDetail;
})(typeof globalThis!=='undefined'?globalThis:window);
