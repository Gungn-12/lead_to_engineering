'use strict';
/* 需求覆盖矩阵 + 与《24/7 AI Personal Trainer》的赛道对比。
   每一行都必须能指向代码、测试或文档；没有证据的写“待采集/未做”，不写“已实现”。 */

const REQUIREMENTS = [
  { group: '采集与同步', items: [
    { req: '三模态同步采集（≥1路EMG、1路IMU、1路柔性）', state: 'impl', evidence: 'web/engine.js 三路独立序号与板端时间戳；web/transport.js BLE/串口/WS', gap: '' },
    { req: '安全供电与无线/有线传输', state: 'partial', evidence: 'BLE/USB/WebSocket 三条链路 + Android 原生 BLE', gap: '实体供电隔离与电池安全需硬件负责人验收' },
    { req: 'EMG μV/mV/ADC、IMU m/s²/rad/s/deg、柔性 ADC→mm', state: 'impl', evidence: 'web/engine.js add()/restore() 单位换算；tests/engine.test.cjs 覆盖', gap: 'ADC 位数/参考电压/增益需实板核对' },
    { req: '单位检查、时间对齐、多通道显示', state: 'impl', evidence: 'web/workspace.js 质量表；共同时间范围；缺口不插值', gap: '板端时钟漂移需实测' },
  ]},
  { group: '采集协议与数据', items: [
    { req: '肘屈伸/股四头肌等长/握力/小负荷抗阻', state: 'impl', evidence: '四种监测模式（dynamic/isometric/grip/observation）+ 阶段标记', gap: '股四头肌任务需在采集协议中补充电极位置' },
    { req: '向心/离心/组间休息/疲劳诱导', state: 'impl', evidence: 'IMU 迟滞状态机；protocol_phase 人工阶段；疲劳规则', gap: '疲劳诱导终止条件需指导者签字' },
    { req: 'EMG振幅与频率、IMU节律与角度、柔性形变、RPE', state: 'impl', evidence: '六项EMG特征、节律CV、标定后mm、Borg RPE', gap: '柔性真实迟滞未实测' },
    { req: '自采小规模数据集', state: 'pending', evidence: '分析流程与评估脚本已就绪', gap: '尚无本项目自采数据，评估显示待采集' },
  ]},
  { group: '动作分割与特征', items: [
    { req: '动作分割/肌肉状态事件检测', state: 'impl', evidence: 'engine.js 状态机 + activation/fatigue_trend/quality 事件', gap: '独立真值事件率待采集' },
    { req: '动作频率、向心/离心时长、休息时长及变异', state: 'impl', evidence: 'reps[].duration_cv/concentric_cv/eccentric_cv/rest_cv', gap: '' },
    { req: '双侧时间对称性（条件项）', state: 'partial', evidence: 'SmartInsights.bilateral() 同人同场次左右两场比较', gap: '不是同步采集，只能称分段近似对称' },
    { req: 'RMS/MAV/ZC/SSC/MDF/MNF', state: 'impl', evidence: '2秒窗0.5秒更新；与SciPy对照误差≤1e-7', gap: '' },
    { req: 'IMU幅度/角速度/节律变异', state: 'impl', evidence: '角度累积、rate、CV', gap: '单IMU为节段相对转动' },
    { req: '柔性变化幅度、上升时间、滞后', state: 'impl', evidence: 'flexFeatures()：10–90%上升、EMG包络峰滞后', gap: '标定正确性需实板' },
  ]},
  { group: '规则与模型', items: [
    { req: '规则提示节律变化/疲劳累积/动作质量下降', state: 'impl', evidence: 'rt-rules-v2：3窗持续规则、质量分、视觉四项规则', gap: '规则阈值需实采验证' },
    { req: '用户回看原始信号', state: 'impl', evidence: '片段回放 + 录像偏移联动 + 人工复核', gap: '' },
    { req: '按受试者划分训练/测试', state: 'impl', evidence: 'LOSO；同一人所有场次同一折；训练折标准化', gap: '' },
    { req: '事件检测误差/分类指标', state: 'impl', evidence: '500ms容差一对一匹配 P/R/F1 + 起止MAE；Macro-F1/AUROC', gap: '需整场真值声明' },
    { req: '缺失/丢包/伪迹/休息/体位切换单独分析', state: 'impl', evidence: '缺口/乱序/削顶统计 + non_target 标签 + 非目标片段排除', gap: '伪迹标签需人工补' },
  ]},
  { group: '融合与评估', items: [
    { req: '单/双/三模态与特征级融合比较', state: 'impl', evidence: '七组同一批完整样本；study.js 浏览器 + analysis/*.py 两套，方法名区分', gap: '自采三模态尚无结果' },
    { req: '分类/回归/疲劳等级指标', state: 'impl', evidence: 'Macro-F1、逐人结果/混淆矩阵、RPE MAE/偏差/LoA、ICC(2,1)', gap: '疲劳等级需独立真值' },
    { req: '公开数据验证', state: 'impl', evidence: '11场公开记录处理；BMFD 12人留一；MyoKi 3人七组', gap: '不能替代自采' },
  ]},
  { group: '结论与边界', items: [
    { req: '疲劳进程特征演变规律', state: 'partial', evidence: 'MDF下降/RMS升高规则、前后段归因；BMFD上已观察MDF演变', gap: 'RMS先升后降需更长场次与自采验证' },
    { req: '个体差异与重复测量一致性', state: 'impl', evidence: 'ICC(2,1) + 场次偏差；同条件门控', gap: '需≥3人重复场次' },
    { req: '形变/激活/节律/RPE 关联说明', state: 'impl', evidence: 'RPE配对与相关、个人报告原始曲线支撑', gap: '相关不等于因果' },
    { req: '实时可视化/嵌入式提示/异常回放', state: 'impl', evidence: '500ms实时更新、事件定位、录像联动', gap: '嵌入式蜂鸣/震动待固件' },
    { req: '解释边界（汗液/阻抗/位移/迟滞）', state: 'impl', evidence: 'README、报告、质量页与本文档均有边界声明', gap: '' },
  ]},
];

const POSTER_ROWS = [
  { dim: '感知模态', poster: '摄像头姿态 + MPU6050', ours: 'EMG + IMU + 柔性，摄像头可选', verdict: 'win', note: '多一路生理信号（肌电），这是海报没有的' },
  { dim: '动作规则库', poster: '肘角、身体直线、下沉比、风险标签', ours: '肘角75–130°、躯干165–195°、深度比0.25–0.45、节拍0.6–2s', verdict: 'tie', note: '规则项对齐；我们不出伤病风险标签' },
  { dim: '实时反馈', poster: '规则 + 蜂鸣器瞬时响', ours: '逐帧规则 + 文字提示 + 分级提醒', verdict: 'lose', note: '缺本地蜂鸣/震动，要固件配合' },
  { dim: '疲劳相关分析', poster: 'LSTM/TCN 打动作分，不是生理疲劳', ours: 'EMG频谱+振幅联合变化、静息/同负荷参考、前后段归因', verdict: 'win', note: '我们做的是生理信号，不是姿态评分' },
  { dim: '融合与统计', poster: '未给划分与验证方式', ours: 'LOSO、七组模态、ICC、事件P/R/F1、RPE LoA', verdict: 'win', note: '方法可复算，报告写清版本' },
  { dim: '数据可靠性', poster: '云数据库', ours: '原子写入 + sha256 回读校验 + 打包备份 + 回收站', verdict: 'win', note: '“存没存住”可验证' },
  { dim: '链路质量', poster: '未展示', ours: '链路稳定性测试页：间隔分布、断流、序号跳变、解析率', verdict: 'win', note: '硬件联调阶段最有用' },
  { dim: '报告', poster: '云端 LLM 生成', ours: '本场指标与可选 AI 解读，支持 HTML 和打印', verdict: 'tie', note: 'AI 段落引用经校验的本场证据' },
  { dim: '隐私与部署', poster: '公网 potatoma.me', ours: '本机 127.0.0.1，数据不出机', verdict: 'tradeoff', note: '我们重隐私；他们要可访问' },
  { dim: '3D/AR', poster: '高斯泼溅实时3D', ours: '2D关键点+录像回放', verdict: 'lose', note: '演示效果差距，功能性我们够用' },
  { dim: '多端', poster: 'Web + 硬件', ours: '电脑网页 + 安卓APK 同一套代码', verdict: 'win', note: '手机端可原生BLE+本机保存' },
];

const STATE_TEXT = { impl: ['已实现', 'ok'], partial: ['部分实现', 'warn'], pending: ['待采集', 'bad'] };
const VERDICT_TEXT = { win: ['我们更强', 'ok'], tie: ['持平', 'warn'], lose: ['他们更强', 'bad'], tradeoff: ['路线不同', 'warn'] };

function renderRequirements() {
  const host = $('reqMatrix');
  if (!host) return;
  host.replaceChildren();
  const counts = { impl: 0, partial: 0, pending: 0 };
  for (const g of REQUIREMENTS) {
    for (const it of g.items) counts[it.state] = (counts[it.state] || 0) + 1;
  }
  const total = counts.impl + counts.partial + counts.pending;
  if ($('reqSummary')) $('reqSummary').textContent = '共 ' + total + ' 项：已实现 ' + counts.impl + '，部分实现 ' + counts.partial + '，待采集 ' + counts.pending + '。每一项都能指向代码、测试或文档；没有证据的不写成已实现。';
  for (const g of REQUIREMENTS) {
    const section = document.createElement('section');
    section.className = 'panel';
    section.append(textNode('h2', g.group));
    const table = document.createElement('table');
    const head = table.insertRow();
    for (const h of ['要求', '状态', '证据在哪', '缺口/怎么补']) head.append(textNode('th', h));
    for (const it of g.items) {
      const tr = table.insertRow();
      tr.append(textNode('td', it.req));
      const st = STATE_TEXT[it.state] || ['—', 'warn'];
      const td = document.createElement('td');
      const badge = document.createElement('span');
      badge.className = 'severity ' + (it.state === 'impl' ? 'info' : it.state === 'partial' ? 'warn' : 'severe');
      badge.textContent = st[0];
      td.append(badge);
      tr.append(td, textNode('td', it.evidence || '—'), textNode('td', it.gap || '—'));
    }
    section.append(table);
    host.append(section);
  }
}

function renderPosterCompare() {
  const host = $('posterMatrix');
  if (!host) return;
  host.replaceChildren();
  const table = document.createElement('table');
  const head = table.insertRow();
  for (const h of ['维度', '海报（张哲威等·24/7 AI Personal Trainer）', '智慧增肌 0.13/0.14', '判定', '依据']) head.append(textNode('th', h));
  for (const r of POSTER_ROWS) {
    const tr = table.insertRow();
    tr.append(textNode('td', r.dim), textNode('td', r.poster), textNode('td', r.ours));
    const td = document.createElement('td');
    const badge = document.createElement('span');
    const v = VERDICT_TEXT[r.verdict] || ['—', 'warn'];
    badge.className = 'severity ' + (r.verdict === 'win' ? 'info' : r.verdict === 'lose' ? 'severe' : 'warn');
    badge.textContent = v[0];
    td.append(badge);
    tr.append(td, textNode('td', r.note));
    table.append(tr);
  }
  host.append(table);
  if ($('posterSummary')) {
    const wins = POSTER_ROWS.filter(r => r.verdict === 'win').length, lose = POSTER_ROWS.filter(r => r.verdict === 'lose').length;
    $('posterSummary').textContent = POSTER_ROWS.length + ' 个维度里我们更强 ' + wins + ' 项、他们更强 ' + lose + ' 项，其余持平或路线不同。强在“生理信号 + 可复算 + 数据可靠”，弱在“实时报警形态 + 3D 演示”。';
  }
}

$('reqRefresh').onclick = () => { renderRequirements(); renderPosterCompare(); };
renderRequirements();
renderPosterCompare();
const comparePage = page;
page = function (id) { comparePage(id); if (id === 'compare') { renderRequirements(); renderPosterCompare(); } };
