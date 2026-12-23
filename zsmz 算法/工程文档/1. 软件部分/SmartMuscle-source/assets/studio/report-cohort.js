'use strict';

(function (root) {
  // Rounded public summaries kept in the standalone report. Tests cross-check the source JSON files.
  const models = [
    ['EMG', 'EMG', 'EMG', '0.227'],
    ['IMU', 'IMU', 'IMU', '0.303'],
    ['柔性', '柔性形变', 'FMG', '0.046'],
    ['EMG+IMU', 'EMG＋IMU', 'EMG+IMU', '0.263'],
    ['EMG+柔性', 'EMG＋柔性', 'EMG+FMG', '0.096'],
    ['IMU+柔性', 'IMU＋柔性', 'IMU+FMG', '0.058'],
    ['三模态', 'EMG＋IMU＋柔性', 'EMG+IMU+FMG', '0.104']
  ];
  const decimal = (x, digits = 3) => Number.isFinite(x) ? x.toFixed(digits) : '—';

  function sensorComparison(study, table, escape) {
    const classification = study?.classification?.models || [];
    const regression = study?.rpe?.models || [];
    const target = study?.target === 'exertion' ? '用力程度' : '动作质量';
    const score = (name, set, key) => decimal(set.find(m => m.name === name)?.[key]);
    const rows = models.map(([key, input, publicInput, f1]) => [input, score(key, classification,'macro_f1'), score(key,regression,'mae'),publicInput,f1]);
    let local = study ? '本机实验评估纳入 '+study.subjects.length+' 人、'+study.sessions+' 场，完整分类样本 '+study.eligible_classification_rows+' 条、RPE 配对 '+study.eligible_rpe_rows+' 条。' : '本场尚未关联本机多人实验结果，表中「—」表示缺少对应评估。';
    if (study) {
      const clsBase=classification.find(m=>m.name==='仅时长'), regBase=regression.find(m=>m.name==='仅时长');
      if(clsBase || regBase) local+='同一批样本的仅时长基线：分类宏 F1 为 '+decimal(clsBase?.macro_f1)+'，RPE 平均绝对误差为 '+decimal(regBase?.mae)+' 分。';
    }
    const singleNames = ['EMG','IMU','柔性'];
    const fullClass = classification.find(m=>m.name==='三模态');
    const singles = classification.filter(m=>singleNames.includes(m.name) && Number.isFinite(m.macro_f1));
    if (fullClass && Number.isFinite(fullClass.macro_f1) && singles.length === 3) {
      const best = singles.reduce((a,b)=>a.macro_f1>=b.macro_f1?a:b);
      const delta = fullClass.macro_f1-best.macro_f1;
      local += '三模态较本批最佳单模态（'+best.name+'）的宏 F1 '+(delta>0?'高 '+decimal(delta):delta<0?'低 '+decimal(-delta):'相同')+'。';
    }
    const fullReg = regression.find(m=>m.name==='三模态');
    if(fullReg && Number.isFinite(fullReg.bias) && fullReg.loa?.every(Number.isFinite))
      local+='三模态预测减本人评分的平均偏差为 '+decimal(fullReg.bias,2)+' 分，描述性一致性界限为 '+fullReg.loa.map(v=>decimal(v,2)).join(' 至 ')+' 分。';
    const description = '<p>'+escape(local)+'</p><p>本项目用局部形变传感器。MyoKi 公开抓握实验的机械通道测量 FMG 压力。两列各自使用同一批窗口比较输入组合。宏 F1 越高表示各类动作的平均识别表现越好，RPE 平均绝对误差（MAE）越低表示越接近本人评分。</p>';
    const publicStudy='<p>公开抓握实验选取 3 人各自前 180 秒，共 197 个有效窗口，每轮留出一人的全部片段。IMU 单独使用的宏 F1 为 0.303，加入 EMG 和压力后的三通道结果为 0.104。该任务中增加通道没有改善识别。<a href="https://doi.org/10.6084/m9.figshare.28696778">MyoKi 原始数据</a></p>';
    let experiment='<p>本机分类与回归都按受试者划分训练集和测试集，标准化只使用训练人群。各组合在相同的完整三模态样本上做特征级融合。分类需要独立标签，回归需要同场本人 RPE 评分；可在「更多 → 实验评估」导入记录并运行。</p>';
    const events=study?.events;
    if(events?.sessions?.length){
      const totals=key=>events.sessions.reduce((total,row)=>total+row[key],0);
      experiment+='<p>'+escape('同批次有 '+events.sessions.length+' 场完成整场人工事件核对。按起点 '+events.matching_tolerance_ms+' ms 匹配，正确检出 '+totals('tp')+' 次、额外检出 '+totals('fp')+' 次、漏检 '+totals('fn')+' 次，事件 F1 为 '+decimal(events.f1)+'。')+'</p>';
    }
    return description+table(['本项目输入','本机'+target+'宏 F1','本机 RPE MAE（分）','公开抓握输入','公开抓握宏 F1'],rows)+publicStudy+experiment;
  }

  function publicDifferences() {
    return '<h3>同一任务下，记录之间相差多少</h3><p>SWIFTIES 的 4 名公开受试者均完成 25% MVC 的动态肘屈伸。按各通道首末时刻计，4 场记录长 77.3–155.8 秒，算法识别到 31–62 次完整动作。时长和动作数量均不相同，不能直接用次数给训练者排名。</p>'+
      '<p>在该数据集的全肘任务中，30 人共提供 1,189 个有效评分窗口。将每人依次留出后，按人等权平均，EMG、IMU、EMG＋IMU 的 RPE 平均绝对误差分别为 3.239、3.397、3.161 分。双模态模型在各留出人上的误差范围为 2.505–4.073 分。任务、负荷和已进行时长组成的基线为 1.689 分，加入双模态后为 1.703 分。<a href="https://doi.org/10.5281/zenodo.15172815">SWIFTIES v5 原始数据</a></p>';
  }

  function repeatability(study, table) {
    const repeats=study?.repeated||[];
    if(!repeats.length)return '<h3>重复测量一致性</h3><p>当前缺少可估计群体一致性的同条件配对场次。每人需在不同场次重复同一任务，记录相同负荷、侧别、设备、标定和佩戴配置；至少 3 名受试者完成配对后，可报告 RMS 和 MDF 的 ICC(2,1) 及两场均值差。</p>';
    const rows=repeats.map(r=>[r.feature==='rms'?'肌电 RMS（μV）':'中值频率 MDF（Hz）',r.visits.join(' → '),r.subjects,r.units,decimal(r.icc_2_1),decimal(r.bias,2)]);
    return '<h3>重复测量一致性</h3>'+table(['特征','配对场次','参与人数','匹配条件数','ICC(2,1)','后场减前场均值差'],rows)+'<p>ICC(2,1) 衡量同条件不同场次读数的绝对一致性。末列保留特征原单位，显示两场是否有系统性高低差。</p>';
  }

  function html(s,{section,table,escape},study) {
    const linked=s.source==='device' && !s.benchEvidence && study?.schema==='smartmuscle.study.v1' && study.quality?.some(r=>r.id===s.id && r.subject===s.protocol?.subject);
    const local=linked?study:null;
    return section('单、双与三模态的效果比较',sensorComparison(local,table,escape))+
      section('个体差异与重复测量',publicDifferences()+repeatability(local,table));
  }
  root.SmartReportCohort={html};
  if(typeof module!=='undefined' && module.exports)module.exports=root.SmartReportCohort;
})(typeof globalThis!=='undefined'?globalThis:window);
