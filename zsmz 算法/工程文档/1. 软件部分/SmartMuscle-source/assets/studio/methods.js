'use strict';
/* 算法与方法库页：把“用了什么方法、出处、当前处于哪一档”讲清楚。
   每一个方法都对应到代码、测试或可引用的文献；没有实现的不写成已实现。 */
const METHOD_LIBRARY = [
  {
    group: '采集与质控',
    items: [
      { id: 'unit', name: '单位换算与零点/增益矫正', status: 'live', code: 'engine.js add()', cite: '—', note: 'V/mV/ADC→μV；IMU g→m/s²、deg/s→rad/s；柔性 ADC→mm 需标定斜率。' },
      { id: 'gap', name: '缺口检测与滤波重预热', status: 'live', code: 'engine.js add()/restartFilter()', cite: '—', note: '序号跳变或时间间隔 >30% 判为缺口；缺口后 250ms 预热不参与特征。' },
      { id: 'clip', name: '削顶/无效样本剔除', status: 'live', code: 'engine.js maybeWindow()', cite: '—', note: '达到满量程的样本不进特征窗，避免把饱和当疲劳。' },
      { id: 'sync', name: '共同时间范围与序号校验', status: 'live', code: 'monitor.js summary()', cite: '—', note: '只取三路时间交集；不插值、不补点。' }
    ]
  },
  {
    group: '时域与频域特征',
    items: [
      { id: 'rms', name: 'RMS / MAV / iEMG / 方差', status: 'live', code: 'engine.js features()、features.js bank()', cite: 'Phinyomark et al. 2012 (sEMG feature review)', note: '2 秒窗、0.5 秒更新；iEMG 与 WL 用于长时趋势。' },
      { id: 'zc', name: 'ZC / SSC / 波形长度 WL', status: 'live', code: 'engine.js features()', cite: 'Phinyomark et al. 2012', note: 'ZC/SSC 带 1μV 门槛，抑制噪声翻转。' },
      { id: 'freq', name: 'MDF / MNF / 谱质心 / 带宽 / 95% 边缘频率', status: 'live', code: 'engine.js features()、features.js spectralFeatures()', cite: 'De Luca 1984; Phinyomark et al. 2012', note: '512 点 Hann、50% 重叠、20–450Hz 频带。' },
      { id: 'mftr', name: 'MFTR（中值/均值频率比）', status: 'live', code: 'features.js spectralFeatures()', cite: 'Dimitrov et al. 2006 (fatigue index)', note: '疲劳时功率向低频集中，MFTR 下降；对整体频率平移不敏感。' },
      { id: 'entropy', name: '谱熵 / 样本熵', status: 'live', code: 'features.js spectralFeatures()/sampleEntropy()', cite: 'Richman & Moorman 2000 (SampEn)', note: '谱熵描述功率分散程度；样本熵只在点数≥80时计算，报告里按次算。' },
      { id: 'shape', name: '峰值 / 波峰因数 / 偏度 / 峰度', status: 'live', code: 'features.js bank()', cite: '—', note: '用于区分伪迹尖峰与真实肌电活动，不单独作为疲劳指标。' }
    ]
  },
  {
    group: '动作与事件',
    items: [
      { id: 'seg', name: 'IMU 迟滞状态机（向心/保持/离心/间歇）', status: 'live', code: 'engine.js updateMotion()', cite: '—', note: '进入 >10°/s、退出 <5°/s、最短 100ms；单 IMU 为节段相对转动。' },
      { id: 'cv', name: '周期/向心/离心/间歇的变异系数 CV', status: 'live', code: 'engine.js finishRep()', cite: '—', note: '最近 4 次的 CV；至少 3 次才计算。' },
      { id: 'act', name: '100ms 因果 RMS 活动检测（滞回）', status: 'live', code: 'engine.js updateActivation()', cite: 'Hodges & Bui 1996 (EMG onset)', note: '进入 >max(3×静息, +2μV)，退出 <max(2×静息, +1μV)，持续 200ms。' },
      { id: 'recovery', name: '返回基线带时间（带缺口拒识）', status: 'live', code: 'monitor.js recovery()', cite: '—', note: '基线取静息中位数，带宽 max(前5秒幅度10%, 3×静息波动)，持续 1 秒。' },
      { id: 'pose', name: '2D 姿态四项规则（肘角/躯干/深度比/节拍）', status: 'live', code: 'camera.js FORM_RULES', cite: 'MediaPipe Pose (BlazePose)', note: '二维关键点误差在遮挡/机位变化下 10°–20°，只作参考。' }
    ]
  },
  {
    group: '疲劳与融合',
    items: [
      { id: 'fatigue', name: '连续 3 窗 RMS↑ + MDF↓ 规则', status: 'live', code: 'engine.js maybeWindow()', cite: '—', note: '需要同负荷参考；给出的是"需要复核的片段"，不是疲劳等级。' },
      { id: 'mftrscore', name: '三指标方向一致的疲劳倾向分', status: 'live', code: 'features.js fatigueScore()', cite: '—', note: 'RMS↑、MDF↓、MFTR↓ 三者正向才加分；0–1 只用于排序复核。' },
      { id: 'loso', name: '按人留一（LOSO）+ 训练折标准化', status: 'live', code: 'study.js、analysis/evaluate_sessions.py', cite: 'Saeb et al. 2017 (subject-wise validation)', note: '同一人所有场次同一折；标准化只用训练折。' },
      { id: 'fusion', name: '七组模态 + 特征级融合', status: 'live', code: 'study.js、analysis/evaluate_sessions.py', cite: '—', note: '同一批完整样本，缺模态不填零；最近类中心 / Ridge λ=1。' },
      { id: 'event', name: '事件检测 500ms 容差匹配', status: 'live', code: 'study.js', cite: '—', note: '一对一匹配，P/R/F1 + 起止 MAE；需整场真值声明。' },
      { id: 'icc', name: '重复测量 ICC(2,1) 与偏差', status: 'live', code: 'study.js', cite: 'Shrout & Fleiss 1979', note: '同条件门控后计算，样本少时只作描述。' },
      { id: 'sym', name: '双侧近似对称指数', status: 'live', code: 'insights.js bilateral()', cite: '—', note: '2×min/(min+max)；左右来自两场独立记录，不是同步采集。' }
    ]
  },
  {
    group: '候选方法（有出处，未上线）',
    items: [
      { id: 'openhdemg', name: 'HD-EMG 运动单位分解 / 传导速度', status: 'candidate', code: '—', cite: 'openhdemg（GiacomoValliPhD）', note: '需要高密度电极阵列；不是本课题单通道设备能做的，列为扩展方向。' },
      { id: 'tddnet', name: 'TDD-Net 类时域/频域双分支疲劳识别', status: 'candidate', code: '—', cite: 'sEMG 疲劳识别相关论文（2022–2025）', note: '需要独立疲劳真值与更大样本；先冻结评估协议再谈。' },
      { id: 'transformer', name: 'PatchTST / 小 Transformer 分块建模', status: 'offline', code: 'analysis/（BMFD 对照）', cite: 'Nie et al. ICLR 2023 (PatchTST)', note: '已做小规模对照（6001 参数），未上线；时长基线更强。' },
      { id: 'lstm', name: 'LSTM / 因果 TCN 序列模型', status: 'offline', code: 'analysis/（BMFD 对照）', cite: '—', note: '5449 / 4153 参数，留一人测试；F1 低于特征+逻辑回归。' },
      { id: 'ninapro', name: 'Ninapro 数据集迁移预训练', status: 'candidate', code: '—', cite: 'Ninapro DB5（Atzori et al.）', note: '公开手部动作 sEMG；可作为预训练/对照，但任务与臂带不同，不能直接当本项目模型。' },
      { id: 'swifties', name: 'SWIFTIES 疲劳任务数据对照', status: 'live', code: 'web/data/Sub*.json.gz', cite: 'SWIFTIES v5（Zenodo）', note: '已内置 8 场真实抗阻记录（EMG+IMU+RPE），用于流程与界面验证。' },
      { id: 'bmfd', name: 'BMFD 等长疲劳公开数据', status: 'offline', code: 'analysis/', cite: 'Garofalo et al. 2025（Mendeley Data）', note: '12 人 192 条等长记录，已跑留一人对照。' },
      { id: 'myoki', name: 'MyoKi 三模态公开数据', status: 'live', code: 'web/data/MyoKi-P2*.json.gz', cite: 'Andreas et al. Scientific Data 2025', note: 'EMG+IMU+FMG 同步；FMG 是压力，不是围度。' }
    ]
  },
  {
    group: '工程方法（不只是算法）',
    items: [
      { id: 'atomic', name: '原子写入 + sha256 回读校验', status: 'live', code: 'start.py save_session()', cite: '—', note: '写临时文件→fsync→改名→回读哈希比对；失败即报错。' },
      { id: 'link', name: '链路稳定性测试（间隔分布/断流/序号跳变）', status: 'live', code: 'stability.js', cite: '—', note: '区分"采集段丢"与"传输段丢"的前提是固件带 seq 与时间戳。' },
      { id: 'quality', name: '三层提醒分级 + 时间归因', status: 'live', code: 'quality.js', cite: '—', note: '严重/需复核/信息；前后段 RMS、MDF 与提醒集中度。' },
      { id: 'compare', name: '需求覆盖矩阵与同类对比页', status: 'live', code: 'compare.js', cite: '—', note: '27 项任务要求逐条对应证据与缺口，答辩时可现场打开。' }
    ]
  }
];

const STATUS_TEXT = { live: ['已运行', 'info'], offline: ['离线验证', 'warn'], candidate: ['候选/未上线', 'severe'] };

function renderMethods() {
  const host = $('methodLibrary');
  if (!host) return;
  host.replaceChildren();
  const counts = { live: 0, offline: 0, candidate: 0 };
  for (const g of METHOD_LIBRARY) for (const it of g.items) counts[it.status] += 1;
  const total = counts.live + counts.offline + counts.candidate;
  if ($('methodSummary')) $('methodSummary').textContent = '共 ' + total + ' 个方法：已运行 ' + counts.live + '，离线验证 ' + counts.offline + '，候选未上线 ' + counts.candidate + '。表格里的代码位置可以直接跳去看实现。';
  for (const g of METHOD_LIBRARY) {
    const panel = document.createElement('article');
    panel.className = 'panel';
    panel.append(textNode('h2', g.group));
    const table = document.createElement('table');
    const head = table.insertRow();
    for (const h of ['方法', '状态', '落在哪段代码', '出处', '一句说明']) head.append(textNode('th', h));
    for (const it of g.items) {
      const tr = table.insertRow();
      tr.append(textNode('td', it.name));
      const td = document.createElement('td');
      const badge = document.createElement('span');
      const st = STATUS_TEXT[it.status] || ['—', 'warn'];
      badge.className = 'severity ' + (it.status === 'live' ? 'info' : it.status === 'offline' ? 'warn' : 'severe');
      badge.textContent = st[0];
      td.append(badge);
      tr.append(td, textNode('td', it.code), textNode('td', it.cite), textNode('td', it.note));
      panel.append(tr);
    }
    panel.append(table);
    host.append(panel);
  }
  if ($('methodCount')) $('methodCount').textContent = total + ' 个方法 / ' + counts.live + ' 已运行';
}

$('methodRefresh').onclick = () => { renderMethods(); toast('已按当前代码重新统计'); };
renderMethods();
const methodPage = page;
page = function (id) { methodPage(id); if (id === 'methods') renderMethods(); };
