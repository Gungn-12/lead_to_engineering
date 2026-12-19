import fs from "node:fs";
import {
  AlignmentType,
  Document,
  Footer,
  Header,
  HeadingLevel,
  ImportedXmlComponent,
  LevelFormat,
  Packer,
  PageNumber,
  Paragraph,
  TextRun,
  convertInchesToTwip,
} from "docx";

const outputPath = process.argv[2];
if (!outputPath) throw new Error("Usage: node make_qa_doc.js /absolute/path/output.docx");

const T = String.raw;
const title = T`开题报告模拟评审提问`;

const font = {
  ascii: "Times New Roman",
  hAnsi: "Times New Roman",
  cs: "Times New Roman",
  eastAsia: "SimSun",
};

const run = (text, options = {}) => new TextRun({ text, font, size: 24, ...options });
const para = (children, options = {}) => new Paragraph({
  spacing: { after: 140, line: 300 },
  ...options,
  children: Array.isArray(children) ? children : [children],
});
const body = (text) => para(run(text), { indent: { firstLine: convertInchesToTwip(0.33) } });
const h1 = (text) => para(run(text, { bold: true, size: 30 }), {
  heading: HeadingLevel.HEADING_1, spacing: { before: 320, after: 140 },
});
const h2 = (text) => para(run(text, { bold: true, size: 26 }), {
  heading: HeadingLevel.HEADING_2, spacing: { before: 240, after: 120 },
});

// 模拟提问条目：q 为评委原话，note 为考察重点 / 应答准备提示
let qNo = 0;
const Q = (q, note) => {
  qNo += 1;
  return [
    para([run(`模拟提问 ${qNo}：`, { bold: true }), run(q, { bold: true })], { spacing: { before: 120, after: 60 } }),
    para([run(T`考察重点：`, { italics: true, color: "555555" }), run(note, { italics: true, color: "555555" })], { indent: { left: convertInchesToTwip(0.33) }, spacing: { after: 140 } }),
  ];
};

const xmlEscape = (v) => String(v)
  .replaceAll("&", "&amp;").replaceAll("<", "&lt;")
  .replaceAll(">", "&gt;").replaceAll('"', "&quot;");

const toc = (entries) => {
  const cached = entries.map(({ title: t, page }) =>
    `<w:p><w:pPr><w:pStyle w:val="TOC1"/>
      <w:tabs><w:tab w:val="right" w:leader="dot" w:pos="9000"/></w:tabs></w:pPr>
      <w:r><w:t>${xmlEscape(t)}</w:t></w:r><w:r><w:tab/></w:r><w:r><w:t>${page}</w:t></w:r></w:p>`).join("");
  return ImportedXmlComponent.fromXmlString(`<w:sdt xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
    <w:sdtPr><w:alias w:val="目录"/></w:sdtPr>
    <w:sdtContent>
      <w:p><w:r><w:fldChar w:fldCharType="begin" w:dirty="true"/>
        <w:instrText xml:space="preserve"> TOC \\o "1-3" \\h \\z \\u </w:instrText>
        <w:fldChar w:fldCharType="separate"/></w:r></w:p>
      ${cached}
      <w:p><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>
    </w:sdtContent>
  </w:sdt>`).root[0];
};

// ---------------- 正文内容 ----------------

const chapters = [];

chapters.push([h1(T`一、使用说明`),
  body(T`本文档依据项目《智慧增肌——基于多模态生理信号的肌肉状态监测系统》的开题报告内容，模拟开题答辩评委可能提出的问题，供答辩前自查与演练使用。问题覆盖项目背景、硬件方案、软件实现机制、信号处理与算法、实验设计、进度可行性等维度，并附"考察重点"提示应答准备方向。建议答辩组同学针对每一问准备 1~2 分钟口头作答，并对硬件参数、采样率、带宽等关键数字做到脱口而出。`),
]);

chapters.push([h1(T`二、项目背景与选题类问题`),
  ...Q(T`市面上已有消费级肌电臂带和健身房体测设备，你们这套系统与它们的本质区别是什么？`,
    T`考察选题创新性。需从"多模态同步采集（EMG+IMU+柔性形变）+ 疲劳进程与动作质量分析"的完整链条回答，而非仅罗列硬件参数。`),
  ...Q(T`你们宣称监测"肌肉状态"，请明确系统的最终输出到底是什么——是疲劳等级、动作质量评分，还是异常片段提示？`,
    T`考察目标是否聚焦。应给出明确的输出定义与展示形式（可视化曲线、提示标签等），避免目标泛化。`),
  ...Q(T`你们的开题材料中提到"解释能力的边界"，具体哪些结论是这套系统给不出来的？`,
    T`考察对项目边界的认识。需答出：不能直接等价于肌纤维横截面积、绝对肌力、深部肌肉活动；受皮下脂肪厚度、皮肤阻抗等个体差异影响。`),
  ...Q(T`为什么选择居家/健身/康复这一场景？相比于医院肌电设备，你们的精度取舍是什么？`,
    T`考察需求分析是否真实。应说明场景对便携、无线、成本的需求，以及对临床诊断级精度没有要求的理由。`),
  ...Q(T`这个项目对你们工程能力训练的体现是什么？哪些工作是课程内学生能独立完成的？`,
    T`考察选题与课程目标匹配度。可从硬件原型搭建、嵌入式开发、信号处理、实验设计四个层面作答。`),
]);

chapters.push([h1(T`三、硬件方案类问题`),
  h2(T`3.1 采集前端与传感器`),
  ...Q(T`EMG 信号幅度通常在 μV 到 mV 级，你们为什么选择 ADS1294 这类专用 24 位生物电采集前端，而不用 MCU 自带的 ADC 加外置放大器？`,
    T`考察模拟前端选型依据。需答出：PGA 可编程增益（1~24 倍）、高 CMRR、内置右腿驱动参考（RLD）回路、24 位 Σ-Δ 架构保证微弱信号分辨率等。`),
  ...Q(T`ADS1294 标称 24 位，实际有效位数（ENOB）是多少？你们计算过系统能分辨的最小肌电幅度吗？`,
    T`考察对"24 位"这个数字的清醒认识。Σ-Δ ADC 实际 ENOB 约 19~21 位量级，结合 PGA 增益可算出输入参考噪声，应能给出估算过程。`),
  ...Q(T`你们准备把 ADS1294 的 PGA 增益设在哪一档？依据是什么？`,
    T`考察链路预算能力。需结合电极接触电位（可达数百 mV）、差分信号幅度、ADC 满量程（VREF/PGA）权衡直流偏移与放大倍数。`),
  ...Q(T`50 Hz 工频干扰是表面肌电的最大噪声源，你们硬件上有哪些抑制手段？RLD 驱动电极接了吗？`,
    T`考察对实际采集痛点的理解。应答：提高 CMRR、共模参考电极（RLD）、屏蔽与导线缩短、输入 RC 滤波，软件再叠 50 Hz 陷波。`),
  ...Q(T`采样率定多少？EMG 有效频带上限约 450~500 Hz，抗混叠滤波怎么做？`,
    T`考察奈奎斯特采样定理的应用。需答出采样率（如 1 kSPS/通道）、Σ-Δ ADC 本身带数字低通特性，仍需确认 -3dB 带宽覆盖 10~500 Hz 信号频带。`),
  ...Q(T`你们原理图上 ADS1294 只接了 1 路差分输入，其余通道空着，为什么不选单通道型号？后续会扩展吗？`,
    T`考察原理图阅读与前瞻性。ADS1294 为四通道，预留多通道可扩展双侧或多肌群对比采集，这正是左右对称性分析的硬件基础。`),
  ...Q(T`九轴传感器 ICM-20948 通过什么总线与主控相连？你们原理图上的 PCA9306 电平转换器是干什么用的？`,
    T`考察是否读懂自己的原理图。ICM-20948 内核为 1.8 V，PCA9306 完成 1.8 V 与 3.3 V I²C 电平转换（也可答走 SPI 通道的情况）。`),
  ...Q(T`柔性形变传感器输出的是什么物理量？如何从 ADC 读数换算成肌肉围度或形变量？标定怎么做？`,
    T`考察柔性传感器这一模态的落地程度。需答出：其多为电阻/电容式，输出经分压或 RC 充放电转换为电压，由 ADS1294 单端通道采集；标定需用已知位移/围度量做线性或分段拟合，并说明迟滞非线性的处理。`),
  ...Q(T`三模态的时间同步怎么做？EMG、IMU、柔性传感器各自有自己的时钟，系统级同步精度是多少？`,
    T`考察多传感器同步这一核心工程问题。应答：统一由主控时间戳、DRDY 中断驱动采样节拍、IMU 与 ADC 在同一任务节拍内读取，给出量化目标（如毫秒级）。`),
  h2(T`3.2 无线链路与主控`),
  ...Q(T`为什么选用海思 WS63 星闪模组而不是更常见的 BLE 方案？星闪（SLE）相对 BLE 的优势你们真正用到了吗？`,
    T`考察选型理由。SLE 星闪具备更低时延、更高吞吐与抗干扰能力；需结合本项目多通道高采样率数据回传的吞吐与实时性需求作答，而非泛泛说"国产""先进"。`),
  ...Q(T`算一笔账：多通道 24 位 EMG 加 IMU 数据，无线链路需要多少带宽？SLE 能稳定承载吗？`,
    T`考察数据链路预算。例如 4 通道 × 1 kSPS × 24 bit ≈ 96 kbps，加 IMU 与协议开销后给出总吞吐需求，与 SLE 标称速率对比并留余量。`),
  ...Q(T`无线传输出现丢包或断连怎么办？重传还是丢弃？时间轴上的空洞如何在上位机处理？`,
    T`考察对不可靠链路的工程应对。应答：帧序号+时间戳标记、允许丢帧但保时间轴（插值或留空）、上位机统计丢包率、关键控制信息走确认重传。`),
  ...Q(T`采集板上 USB 转串口用的是 CH340K，接收板用的是 CH9111L，为什么两颗芯片不一样？`,
    T`考察对两套板卡差异的了解。CH340K 为单路 USB-UART 用于采集板调试与有线传输；CH9111L 为多串口芯片，满足接收板多路数据转发需求。`),
  ...Q(T`你们原理图上有电池充电管理与 4.2 V 电池供电，整套系统续航估计多少？充电安全如何保障？`,
    T`考察电源方案完整性。需估算各模块功耗（WS63、ADS1294、IMU）× 电池容量，并说明充电管理芯片的截止电压、过充保护与佩戴安全（低压、无 mains 直连）。`),
  ...Q(T`接收板上的三位拨码开关标注"ON:UART+SPI / OFF:UART"，它的作用是什么？什么场景下用到 SPI？`,
    T`考察对接收板功能配置的掌握。拨码用于切换与上位机的通信方式/工作模式，SPI 模式可用于高速数据导出或外挂存储等扩展场景。`),
  ...Q(T`佩戴在人体上的设备，电气安全方面考虑过什么？电极脱落或接触不良时系统如何表现？`,
    T`考察安全与鲁棒性意识。应答：电池低压供电、无市电回路、限流设计；导联脱落检测（ADS1294 支持）并在上位机给出电极状态提示。`),
]);

chapters.push([h1(T`四、软件与实现机制类问题`),
  ...Q(T`你们的固件基于 HiSpark Studio 的 fbb_ws63 SDK，底层运行的是什么系统？软件任务如何划分？`,
    T`考察嵌入式软件架构。需答出 RTOS（如 LiteOS-M/FreeRTOS 类）及任务划分：采样任务（SPI 读 ADS1294）、IMU 任务（I²C）、无线发送任务、日志/调试任务，以及任务间通信与缓冲区设计。`),
  ...Q(T`从 ADS1294 到上位机屏幕，完整的数据链路画一下，每一跳的数据格式是什么？`,
    T`考察端到端数据流理解。链路：ADC（SPI 原始补码）→ WS63 打包（帧头+序号+时间戳+校验）→ SLE 空口 → 接收板（CH9111L）→ 上位机解析；应能画出帧结构并说明校验方式。`),
  ...Q(T`烧录固件时需要短接星闪模组 PIN12 与金属外壳复位进入烧录态，这个机制的原理是什么？量产后怎么避免这种繁琐操作？`,
    T`考察对开发流程细节的掌握。PIN12 控制 Boot/下载模式；量产可通过 USB 自动下载电路（DTR/RTS 控制 EN 与 BOOT）免手动短接。`),
  ...Q(T`上位机软件用什么平台开发？实时显示三模态波形时，如何保证界面不卡顿、数据不堆积？`,
    T`考察上位机工程实现。常见应答：Python（PyQtgraph/PyQt 或 Matplotlib 动画）或自研界面；关键为生产者-消费者队列解耦、按固定帧率刷新显示、数据环形缓冲。`),
  ...Q(T`系统的端到端延迟（肌肉收缩发生到上位机曲线刷新）大概是多少？对实时性要求高的场景够不够？`,
    T`考察延迟预算。需分解：ADC 转换窗口 + 打包 + 无线 + 上位机渲染，给出毫秒级估计（如几十毫秒），并说明对"事后分析为主"的场景该延迟可接受。`),
  ...Q(T`采集到的原始数据怎么存储？文件格式是什么？后续特征提取和建模直接读这个格式吗？`,
    T`考察数据工程完整性。应答：上位机落盘（CSV/Bin/自定义格式 + 元信息如采样率、增益、电极位置、受试者、动作标签），并预留与处理脚本对接的接口。`),
]);

chapters.push([h1(T`五、信号处理与算法类问题`),
  ...Q(T`EMG 特征 RMS、MAV、ZC、SSC、中值频率 MDF 各自的定义是什么？滑动窗口多长、步进多少？`,
    T`考察特征工程基本功。应能写出或口述特征定义式，并说明窗长（如 250~500 ms）与动作节律的匹配关系。`),
  ...Q(T`用"MDF 下降、RMS 先升后降"判疲劳的生理依据是什么？这些规律在所有受试者、所有肌群上都稳定吗？`,
    T`考察对疲劳指标的批判性认识。肌肉疲劳时运动单位募集与传导速度变化导致频谱左移；但个体差异大，开题中"个体差异与重复测量一致性分析"正是为此设置。`),
  ...Q(T`IMU 数据怎么做姿态与动作节律解算？用四元数互补滤波还是卡尔曼滤波？磁力计在室内受干扰怎么办？`,
    T`考察运动学处理方案。可答：加速度/角速度积分 + 四元数姿态解算（Mahony/Madgwick），动作分割靠角速度峰值与阈值；磁力计漂移大时可降权或仅用于初始对准。`),
  ...Q(T`动作分割（向心、离心、组间休息切分）你们打算用什么方法？阈值法在疲劳后期动作变形时会失效吗？`,
    T`考察算法鲁棒性。应答：先用 IMU 幅值/角速度阈值 + 峰值检测做分割，再对变异性做统计分析；阈值自适应或结合 EMG 包络双判据是加分项。`),
  ...Q(T`三模态融合在特征级还是决策级做？为什么？你们预期哪个模态贡献最大？`,
    T`考察融合策略的设计思考。特征级融合保留时序相关性、决策级可解释性强；需结合数据规模（自采小规模数据）说明选择理由，并给出"融合是否带来实际收益"的对比验证设计。`),
  ...Q(T`疲劳等级判定用规则阈值还是机器学习分类器？训练数据从哪来、多少量才够？`,
    T`考察建模可行性。开题拟"规则或简单分类/回归模型"，应答：先规则基线（阈值+趋势），数据量允许时对比 SVM/随机森林等小样本友好模型；按受试者划分训练/测试集避免泄漏。`),
  ...Q(T`你们计划做左右侧对称性分析，对称性指标怎么定义？双侧数据如何同步采集？`,
    T`考察对扩展目标的落实。对称性可用左右特征比值或差值随时间变化表示；硬件上需双通道组或两套采集端，这正是 ADS1294 多通道的用武之地。`),
]);

chapters.push([h1(T`六、实验设计与数据类问题`),
  ...Q(T`采集协议具体怎么设计？向心、离心、组间休息、疲劳诱导各用什么动作、什么负荷？`,
    T`考察实验可操作性。需给出具体动作（如肘屈伸、股四头肌等长收缩、握力）、负荷（自重/小负荷/时长）与组数安排，并说明安全预案。`),
  ...Q(T`受试者招多少人？样本量对你们要做的统计分析够吗？`,
    T`考察统计常识。小规模自采（如同一受试者重复测量或多个受试者）能做趋势分析但不足以做群体结论，应如实说明并设计重复测量一致性分析。`),
  ...Q(T`主观疲劳 RPE 怎么采集？和你们的客观指标怎么对齐、怎么验证相关性？`,
    T`考察主客观结合的设计。应答：每个动作组结束后即刻记录 RPE，与同期 EMG/IMU 特征做相关分析，用原始曲线支撑结论。`),
  ...Q(T`运动伪迹（出汗、传感器位移、体位切换）在数据中如何识别和剔除？`,
    T`考察数据质量控制。应答：IMU 突变 + EMG 基线漂移联合判伪迹，休息/静止片段与非目标片段单独分析（开题中已列，应能展开）。`),
  ...Q(T`如何评价你们的疲劳检测/动作质量提示是"准"的？评价指标是什么？`,
    T`考察验证闭环。事件检测误差（分割点时间差）、分类准确率/F1、回归误差，按受试者独立测试集报告。`),
]);

chapters.push([h1(T`七、进度、可行性与风险类问题`),
  ...Q(T`把你们的开发计划按周展开，哪个环节是瓶颈？如果某一环延期，压缩哪里？`,
    T`考察项目管理。合理顺序：环境搭建与板卡点亮 → 单模态采集 → 三模态同步 → 无线链路 → 上位机 → 特征与算法 → 实验采集与建模；瓶颈通常在无线链路与实验采集。`),
  ...Q(T`这个项目最大的技术风险是什么？星闪链路不稳定或 SLE 吞吐不达标时，Plan B 是什么？`,
    T`考察风险预案。应答：降级为有损压缩/降采样传输、或 USB 有线直连兜底；算法侧规则基线先行，保证最低可交付。`),
  ...Q(T`小组成员分工如何？谁负责硬件、谁负责嵌入式、谁负责算法与实验？`,
    T`考察团队协作与工作量均衡。分工应与上述任务分解对应，并说明交叉备份。`),
  ...Q(T`经费与物料情况？电极是消耗品，实验阶段用量估过吗？`,
    T`考察落地细节。Ag/AgCl 一次性电极按受试者×次数估算，柔性传感器重复使用寿命有限需备份。`),
]);

chapters.push([h1(T`八、应答准备清单`),
  body(T`答辩前建议完成以下自查，所有数字应能不看稿回答：`),
  new Paragraph({
    numbering: { reference: "checklist", level: 0 },
    spacing: { after: 80 },
    children: [run(T`ADS1294 的通道数、位深、PGA 增益档位、计划采样率与增益设置`)],
  }),
  new Paragraph({
    numbering: { reference: "checklist", level: 0 },
    spacing: { after: 80 },
    children: [run(T`EMG 信号幅度范围、50 Hz 工频抑制手段、电极类型与贴放位置`)],
  }),
  new Paragraph({
    numbering: { reference: "checklist", level: 0 },
    spacing: { after: 80 },
    children: [run(T`链路带宽预算：各模态数据率、总吞吐、SLE 余量、丢包处理策略`)],
  }),
  new Paragraph({
    numbering: { reference: "checklist", level: 0 },
    spacing: { after: 80 },
    children: [run(T`三模态时间同步方案与系统级同步精度目标`)],
  }),
  new Paragraph({
    numbering: { reference: "checklist", level: 0 },
    spacing: { after: 80 },
    children: [run(T`数据帧格式（帧头、序号、时间戳、校验）与端到端延迟估计`)],
  }),
  new Paragraph({
    numbering: { reference: "checklist", level: 0 },
    spacing: { after: 80 },
    children: [run(T`RMS / MAV / ZC / SSC / MDF / MNF 特征定义与滑动窗口参数`)],
  }),
  new Paragraph({
    numbering: { reference: "checklist", level: 0 },
    spacing: { after: 80 },
    children: [run(T`采集协议：动作、负荷、组数、RPE 采集时点、安全预案`)],
  }),
  new Paragraph({
    numbering: { reference: "checklist", level: 0 },
    spacing: { after: 80 },
    children: [run(T`系统解释边界：哪些结论不能下，受哪些因素干扰`)],
  }),
  new Paragraph({
    numbering: { reference: "checklist", level: 0 },
    spacing: { after: 80 },
    children: [run(T`最大技术风险与 Plan B`)],
  }),
]);

const tocEntries = [
  { title: T`一、使用说明`, page: 1 },
  { title: T`二、项目背景与选题类问题`, page: 1 },
  { title: T`三、硬件方案类问题`, page: 2 },
  { title: T`四、软件与实现机制类问题`, page: 4 },
  { title: T`五、信号处理与算法类问题`, page: 4 },
  { title: T`六、实验设计与数据类问题`, page: 5 },
  { title: T`七、进度、可行性与风险类问题`, page: 5 },
  { title: T`八、应答准备清单`, page: 6 },
];

const children = [
  para(run(title, { bold: true, size: 36 }), { alignment: AlignmentType.CENTER, spacing: { after: 120 } }),
  para(run(T`《智慧增肌——基于多模态生理信号的肌肉状态监测系统》开题答辩演练材料`, { size: 24, color: "444444" }), { alignment: AlignmentType.CENTER, spacing: { after: 360 } }),
  para(run(T`目录`, { bold: true, size: 28 }), { spacing: { before: 240, after: 120 } }),
  para(run(T`右键目录，选择"更新域"可刷新页码。`, { italics: true, color: "777777" })),
  toc(tocEntries),
  ...chapters.flat(),
];

const doc = new Document({
  features: { updateFields: true },
  numbering: {
    config: [{
      reference: "checklist",
      levels: [{
        level: 0,
        format: LevelFormat.DECIMAL,
        text: "%1.",
        alignment: AlignmentType.LEFT,
        style: { paragraph: { indent: { left: convertInchesToTwip(0.33), hanging: convertInchesToTwip(0.25) } } },
      }],
    }],
  },
  styles: {
    default: {
      document: { run: { font, size: 24 } },
    },
  },
  sections: [{
    properties: {
      page: { margin: { top: 1440, bottom: 1440, left: 1440, right: 1440 } },
    },
    headers: {
      default: new Header({
        children: [para(run(T`开题报告模拟评审提问`, { color: "555555" }), { alignment: AlignmentType.CENTER })],
      }),
    },
    footers: {
      default: new Footer({
        children: [para(new TextRun({ children: [PageNumber.CURRENT] }), { alignment: AlignmentType.CENTER })],
      }),
    },
    children,
  }],
});

const buffer = await Packer.toBuffer(doc);
fs.writeFileSync(outputPath, buffer);
