'use strict';

(function (root) {
  const node = typeof module !== 'undefined' && module.exports;
  const monitor = node ? require('./monitor.js') : root.SmartMonitor;
  const taskNames = {dynamic:'动态抗阻', isometric:'等长收缩', grip:'握力练习', observation:'静息与恢复观察'};
  const checks = [
    ['checkSafety','人体连接的安全供电或隔离'],
    ['checkClock','时钟同步'],
    ['checkPlacement','佩戴固定与 IMU 主轴'],
    ['checkProtocol','负荷、休息及终止条件']
  ];
  function hardware(s, helpers) {
    const {section,table,escape} = helpers;
    const config=s.config||{}, profile=s.device_profile||{}, wire=s.protocol?.boardCapture;
    const fmg=config.mechanicalKind==='fmg';
    const shape = fmg ? '本场机械量为 FMG 压力电压。' :
      Number.isFinite(config.flexSlope) && monitor.calibratedFlex(config)
        ? '按本场线性标定换算局部形变（mm）= 原始值 × '+config.flexSlope+' + ('+(config.flexIntercept??0)+')。'
        : config.flexUnit==='mm' && config.flexSlope==null ? '记录直接提供局部形变（mm）。' : '保留原始 ADC 或电压，换算 mm 需同一安装方式下的加载、卸载标定。';
    const rows=[
      ['表面肌电 EMG','ADS1294 CH1，板端配置 500 Hz','电极附近的激活幅度与频谱；以 μV 分析。'],
      ['惯性测量 IMU','ICM-20948，板端配置 100 Hz','节段加速度 m/s²、角速度 rad/s；沿所选主轴计算相对行程（°）。'],
      ['柔性形变','ADS1294 CH4，板端配置 50 Hz','测局部表面形变；要估计整圈围度，还需独立的周长参照及佩戴几何标定。']
    ];
    const bound = [['设备',profile.deviceId],['固件',profile.firmwareVersion],['佩戴位置',profile.devicePlacement],['标定号',profile.calibrationId],['同步方法',profile.syncMethod]].filter(([,v])=>v);
    const source = s.source==='public' ? '本场数据来自 '+(s.protocol?.dataset||'公开受试者记录')+'。' :
      (s.source==='bench' || s.benchEvidence) ? '本场为实板台架回放。' : wire ? '本场通过 '+(wire.transport||'设备链路')+' 接收 SMB1。' :
      '本场'+(s.source==='device'?'标记为设备采集':'为导入记录')+'，原记录未提供 SMB1 链路统计。';
    return section('三模态采集原型、标定与传输',
      '<p>项目原型由 WS63 汇集三路输入，经 USB 串口发送带序号、板端时间及 CRC 的 SMB1 数据包。使用无线网关时，可由网关经 WebSocket 转发同一种包。</p>'+
      table(['设计通道','原型硬件与标称频率','可以观察什么'],rows)+
      '<p><strong>已有实板证据</strong>　随站的 12 秒节选取自 verify_20261119_100942.log，包含 150 个 SMB1 包。该台架实验当时未接柔性元件，CH4 验证到原始 ADC 码。</p>'+
      '<p><strong>本场记录</strong>　'+escape(source+' '+(bound.length?bound.map(([k,v])=>k+' '+v).join('，')+'。':'记录未附设备与标定档案。')+
        (s.raw?.flex?.length?' '+shape:' 本场未收到机械通道读数。'))+'</p>');
  }
  function protocol(s, phases, helpers) {
    const {section,table,escape} = helpers, p=s.protocol||{};
    const unique = [...new Set((s.events||[]).filter(e=>e.kind==='protocol_phase' && e.t1>=e.t0).map(e=>e.phase||e.detail).filter(Boolean))];
    const isPublic=s.source==='public';
    const knownRelativeLoad=isPublic && /^SWIFTIES v5(?: |$)/.test(p.dataset||'') && /^(DyEl25|StEl25)$/.test(p.visit||'');
    const load=Number.isFinite(p.load_kg)?p.load_kg+' kg':knownRelativeLoad?'25% MVC（最大随意收缩的 25%，未提供 kg）':'负荷未注明';
    const begins=Object.values(s.raw||{}).map(data=>data[0]?.t_ms).filter(Number.isFinite);
    const ends=Object.values(s.raw||{}).map(data=>data.at(-1)?.t_ms).filter(Number.isFinite);
    const start=Math.min(...begins), end=Math.max(...ends);
    const stops=(s.events||[]).filter(e=>e.kind==='termination' && e.t0>=start && e.t0<=end);
    const stop=stops.at(-1);
    const stopText=stop ? '距开始 '+Number(((stop.t0-start)/1000).toFixed(2))+' 秒，'+(stop.reason||stop.detail||'原因未注明')+
      (Number.isInteger(stop.rpe)&&stop.rpe>=6&&stop.rpe<=20?'；随终止标记保存的 RPE 为 '+stop.rpe+' 分。':'。') : '未记录带原因的终止标记；记录结束时间无法单独说明是否达到力竭。';
    const rows=[
      ['任务与条件',[p.exercise||'任务未注明',taskNames[monitor.mode(s)],p.scenario||'场景未注明',load].join(' · ')],
      ['佩戴与测次',[p.targetMuscle||'目标肌肉未注明',p.side ? '侧别 '+p.side : '侧别未注明',p.visit?'测次 '+p.visit:'测次未注明'].join(' · ')],
      ['参考与阶段',[s.restBaseline?'已有静息肌电参考':'缺少静息参考',s.baseline?'已有同负荷参考':'缺少同负荷参考',unique.length?'已标记 '+unique.join('、'):phases.basis].join('。')],
      ['终止与疲劳诱导',stopText],
      ['采集前的现场确认',checks.map(([key,name])=>name+'（'+(isPublic?'来源未提供':p.preflight?.[key]===true?'操作者已确认':p.preflight?.[key]===false?'未勾选':'未记录')+'）').join('、')]
    ];
    if(p.notes) rows.push(['场次备注',p.notes]);
    return section('训练任务与采集协议',
      '<p>项目覆盖坐姿肘屈伸、小负荷抗阻、股四头肌等长收缩和握力练习。动态训练可区分向心、离心与组间休息，等长任务可标记保持及恢复。研究疲劳诱导过程时，联合记录任务终止时刻、本人用力感和对应信号。</p>'+
      table(['本场条件','实际记录'],rows)+
      '<p class="caption">'+escape('休息与终止条件以该场采集协议为准。对公开记录，仅引用原数据提供的采集信息。')+'</p>');
  }
  root.SmartReportProtocol = {hardware,protocol};
  if (node) module.exports = root.SmartReportProtocol;
})(typeof globalThis === 'undefined' ? window : globalThis);
