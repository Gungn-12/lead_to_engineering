import fs from "node:fs";
import path from "node:path";
import {
  AlignmentType,
  BorderStyle,
  Document,
  Footer,
  Header,
  HeadingLevel,
  ImportedXmlComponent,
  PageBreak,
  PageNumber,
  Packer,
  Paragraph,
  ShadingType,
  Table,
  TableCell,
  TableRow,
  TextRun,
  WidthType,
} from "docx";

const outputPath = process.argv[2];
if (!outputPath) throw new Error("Usage: node create_ads1294_report.js /absolute/path/output.docx");
fs.mkdirSync(path.dirname(outputPath), { recursive: true });

const T = String.raw;
const font = {
  ascii: "Times New Roman",
  hAnsi: "Times New Roman",
  cs: "Times New Roman",
  eastAsia: "SimSun",
};
const codeFont = {
  ascii: "Consolas",
  hAnsi: "Consolas",
  cs: "Consolas",
  eastAsia: "SimSun",
};
const COLORS = {
  ink: "24332F",
  teal: "285C52",
  tealDark: "193F38",
  sage: "E8F0ED",
  sageLight: "F4F7F6",
  line: "B8C8C2",
  muted: "5D6B66",
  amber: "F5EEDD",
  white: "FFFFFF",
};
const CONTENT_WIDTH = 9000;

const run = (text, options = {}) => new TextRun({ text, font, size: 22, color: COLORS.ink, ...options });
const codeRun = (text, options = {}) => new TextRun({ text, font: codeFont, size: 18, color: COLORS.ink, ...options });
const para = (children, options = {}) => new Paragraph({
  spacing: { after: 120, line: 340 },
  ...options,
  children: Array.isArray(children) ? children : [children],
});
const body = (text) => para(run(text), { indent: { firstLine: 440 }, alignment: AlignmentType.JUSTIFIED });
const plain = (text, options = {}) => para(run(text), options);
const h1 = (text) => para(run(text, { bold: true, size: 30, color: COLORS.tealDark }), {
  heading: HeadingLevel.HEADING_1,
  spacing: { before: 120, after: 180, line: 360 },
  keepNext: true,
  border: { bottom: { style: BorderStyle.SINGLE, size: 8, color: COLORS.teal, space: 5 } },
});
const h2 = (text) => para(run(text, { bold: true, size: 25, color: COLORS.teal }), {
  heading: HeadingLevel.HEADING_2,
  spacing: { before: 180, after: 100, line: 320 },
  keepNext: true,
});
const pageBreak = () => new Paragraph({ children: [new PageBreak()] });
const spacer = (after = 120) => para(run(""), { spacing: { after } });
const note = (text, fill = COLORS.sage) => new Table({
  width: { size: CONTENT_WIDTH, type: WidthType.DXA },
  columnWidths: [CONTENT_WIDTH],
  rows: [new TableRow({ children: [new TableCell({
    width: { size: CONTENT_WIDTH, type: WidthType.DXA },
    shading: { type: ShadingType.CLEAR, fill },
    margins: { top: 150, bottom: 150, left: 180, right: 180 },
    borders: {
      top: { style: BorderStyle.SINGLE, size: 4, color: COLORS.line },
      bottom: { style: BorderStyle.SINGLE, size: 4, color: COLORS.line },
      left: { style: BorderStyle.SINGLE, size: 18, color: COLORS.teal },
      right: { style: BorderStyle.SINGLE, size: 4, color: COLORS.line },
    },
    children: [para(run(text, { bold: true, color: COLORS.tealDark }), { spacing: { after: 0, line: 320 } })],
  })] })],
});

const cell = (content, width, options = {}) => {
  const children = Array.isArray(content)
    ? content
    : [para(run(String(content), { size: 19, bold: options.bold || false, color: options.color || COLORS.ink }), {
        spacing: { after: 0, line: 270 },
        alignment: options.align || AlignmentType.LEFT,
      })];
  return new TableCell({
    width: { size: width, type: WidthType.DXA },
    margins: { top: 100, bottom: 100, left: 120, right: 120 },
    verticalAlign: "center",
    ...options,
    children,
  });
};
const makeTable = (widths, rows, header = true) => new Table({
  width: { size: widths.reduce((a, b) => a + b, 0), type: WidthType.DXA },
  columnWidths: widths,
  rows: rows.map((row, rowIndex) => new TableRow({
    tableHeader: header && rowIndex === 0,
    cantSplit: true,
    children: row.map((value, columnIndex) => cell(value, widths[columnIndex], header && rowIndex === 0 ? {
      bold: true,
      color: COLORS.white,
      align: AlignmentType.CENTER,
      shading: { type: ShadingType.CLEAR, fill: COLORS.teal },
    } : {
      shading: { type: ShadingType.CLEAR, fill: rowIndex % 2 === 0 ? COLORS.sageLight : COLORS.white },
    })),
  })),
  borders: {
    top: { style: BorderStyle.SINGLE, size: 4, color: COLORS.line },
    bottom: { style: BorderStyle.SINGLE, size: 4, color: COLORS.line },
    left: { style: BorderStyle.SINGLE, size: 4, color: COLORS.line },
    right: { style: BorderStyle.SINGLE, size: 4, color: COLORS.line },
    insideHorizontal: { style: BorderStyle.SINGLE, size: 4, color: COLORS.line },
    insideVertical: { style: BorderStyle.SINGLE, size: 4, color: COLORS.line },
  },
});
const codeBlock = (lines) => new Table({
  width: { size: CONTENT_WIDTH, type: WidthType.DXA },
  columnWidths: [CONTENT_WIDTH],
  rows: [new TableRow({ cantSplit: true, children: [new TableCell({
    width: { size: CONTENT_WIDTH, type: WidthType.DXA },
    shading: { type: ShadingType.CLEAR, fill: "F2F4F3" },
    margins: { top: 120, bottom: 120, left: 160, right: 160 },
    borders: {
      top: { style: BorderStyle.SINGLE, size: 4, color: COLORS.line },
      bottom: { style: BorderStyle.SINGLE, size: 4, color: COLORS.line },
      left: { style: BorderStyle.SINGLE, size: 4, color: COLORS.line },
      right: { style: BorderStyle.SINGLE, size: 4, color: COLORS.line },
    },
    children: lines.map((line) => para(codeRun(line), { spacing: { after: 20, line: 250 } })),
  })] })],
});
const step = (number, text) => para([
  run(`${number}. `, { bold: true, color: COLORS.teal }),
  run(text),
], { indent: { left: 440, hanging: 440 }, spacing: { after: 90, line: 330 } });

const xmlEscape = (value) => String(value)
  .replaceAll("&", "&amp;")
  .replaceAll("<", "&lt;")
  .replaceAll(">", "&gt;")
  .replaceAll('"', "&quot;");
const toc = (entries) => {
  const cached = entries.map(({ title, level, page }) => {
    const indent = Math.max(0, level - 1) * 360;
    return `<w:p><w:pPr><w:pStyle w:val="TOC${level}"/><w:tabs><w:tab w:val="right" w:leader="dot" w:pos="9000"/></w:tabs><w:ind w:left="${indent}"/></w:pPr><w:r><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="SimSun"/><w:sz w:val="21"/></w:rPr><w:t>${xmlEscape(title)}</w:t></w:r><w:r><w:tab/></w:r><w:r><w:t>${page}</w:t></w:r></w:p>`;
  }).join("");
  return ImportedXmlComponent.fromXmlString(`<w:sdt xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:sdtPr><w:alias w:val="目录"/></w:sdtPr><w:sdtContent><w:p><w:r><w:fldChar w:fldCharType="begin" w:dirty="true"/><w:instrText xml:space="preserve"> TOC \\o &quot;1-3&quot; \\h \\z \\u </w:instrText><w:fldChar w:fldCharType="separate"/></w:r></w:p>${cached}<w:p><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p></w:sdtContent></w:sdt>`).root[0];
};

const tocEntries = [
  { title: "一、实验目的", level: 1, page: 3 },
  { title: "1.1 修复与验证目标", level: 2, page: 3 },
  { title: "二、上一轮故障现象", level: 1, page: 3 },
  { title: "2.1 初始化日志与故障判定", level: 2, page: 3 },
  { title: "2.2 故障边界确认", level: 2, page: 3 },
  { title: "三、硬件连接与故障根因", level: 1, page: 4 },
  { title: "3.1 接口与供电核对", level: 2, page: 4 },
  { title: "3.2 软件根因归纳", level: 2, page: 4 },
  { title: "四、驱动修复方案", level: 1, page: 5 },
  { title: "4.1 全双工传输与复位流程", level: 2, page: 5 },
  { title: "4.2 START 与 DRDY 控制", level: 2, page: 5 },
  { title: "五、关键配置与代码实现", level: 1, page: 6 },
  { title: "5.1 SPI、采样与寄存器配置", level: 2, page: 6 },
  { title: "5.2 身份识别与微伏换算", level: 2, page: 6 },
  { title: "六、源码修改与编译验证", level: 1, page: 7 },
  { title: "6.1 修改文件", level: 2, page: 7 },
  { title: "6.2 严格编译结果与验证边界", level: 2, page: 7 },
  { title: "七、待上板验证步骤与判据", level: 1, page: 8 },
  { title: "7.1 烧录后的检查步骤", level: 2, page: 8 },
  { title: "7.2 预期日志与分支排查", level: 2, page: 8 },
  { title: "八、结果讨论与结论", level: 1, page: 8 },
];

const children = [];

// Cover
children.push(spacer(300));
children.push(para(run("工程导论 · 电路板调试实验", { bold: true, size: 25, color: COLORS.teal }), {
  alignment: AlignmentType.CENTER,
  spacing: { after: 260 },
}));
children.push(para(run("“智慧增肌”多模态信号采集板", { bold: true, size: 38, color: COLORS.tealDark }), {
  alignment: AlignmentType.CENTER,
  spacing: { before: 520, after: 180, line: 500 },
}));
children.push(para(run("ADS1294 驱动修复与验证实验报告", { bold: true, size: 52, color: COLORS.tealDark }), {
  alignment: AlignmentType.CENTER,
  spacing: { after: 260, line: 650 },
}));
children.push(para(run("故障复盘 · 源码修复 · 严格编译 · 上板判据", { size: 24, color: COLORS.muted }), {
  alignment: AlignmentType.CENTER,
  spacing: { after: 420 },
  border: { bottom: { style: BorderStyle.SINGLE, size: 16, color: COLORS.teal, space: 18 } },
}));
children.push(spacer(380));
children.push(makeTable([2700, 6300], [
  ["学生姓名", "黄乐然"],
  ["学号", "202430370800"],
  ["实验对象", "ADS1294 / ICM20948 多模态信号采集板"],
  ["实验性质", "驱动故障分析、代码修复与源码级验证"],
  ["报告日期", "2026 年 11 月 10 日"],
], false));
children.push(spacer(300));
children.push(note("当前状态：驱动源码已修复并通过严格参数编译；完整固件未打包，尚未重新烧录，ADC 身份识别与 500 SPS 连续采集仍待上板验证。", COLORS.amber));
children.push(pageBreak());

// TOC
children.push(para(run("目录", { bold: true, size: 38, color: COLORS.tealDark }), {
  alignment: AlignmentType.CENTER,
  spacing: { before: 120, after: 260 },
}));
children.push(toc(tocEntries));
children.push(spacer(120));
children.push(plain("说明：目录页码为当前排版缓存值，使用 Word/WPS 打开后可更新域以刷新。", {
  alignment: AlignmentType.CENTER,
}));
children.push(pageBreak());

// Page 3
children.push(h1("一、实验目的"));
children.push(body(T`本实验针对上一轮“智慧增肌”多模态信号采集板中 ADS1294 初始化失败的问题，依据串口日志、原理图、器件数据手册和驱动源码开展定位。工作目标不是仅以“ADC=OK”为终点，而是先消除可确定的软件缺陷，再建立可复现、可判定的上板验证流程。`));
children.push(h2("1.1 修复与验证目标"));
children.push(step(1, "确认故障范围，区分 IMU、Flash 初始化信息与 ADS1294 失效之间的因果关系。"));
children.push(step(2, "修正 SPI 全双工读写、复位后工作模式、真实时钟分频及寄存器配置。"));
children.push(step(3, "以稳定读取 ID=0x90、配置回读 90 86 40 c0、DRDY 正常翻转作为硬件联调判据。"));
children.push(step(4, "在 500 SPS 目标下检查采样周期、数据换算和连续采集错误计数。"));
children.push(h1("二、上一轮故障现象"));
children.push(h2("2.1 初始化日志与故障判定"));
children.push(body(T`上一轮 collector_serial.log 中，四种 SPI 模式的 ID 回读均不符合 ADS1294 预期，且 DRDY 持续为高，最终初始化结果被判定为 ADC 失败。关键记录如下。`));
children.push(codeBlock([
  "mode 0: 60 00 00    mode 1: 00 80 00",
  "mode 2: 00 00 00    mode 3: 00 00 00",
  "[COLLECTOR] Initialization IMU=OK ADC=FAIL",
  "Flash Init Fail! ret = 0x80001341",
]));
children.push(h2("2.2 故障边界确认"));
children.push(body(T`ICM20948 在地址 0x68 返回 WHO_AM_I=0xea，说明 IMU 通信正常；0x69 无应答不构成故障。Flash 报错后系统仍能进入 APP、完成射频校准并运行采集任务，因此它不是此次 ADC 失败的直接原因。`));
children.push(pageBreak());

// Page 4
children.push(h1("三、硬件连接与故障根因"));
children.push(h2("3.1 接口与供电核对"));
children.push(body(T`依据原理图，采集板接口分配如下。AVDD 为 3.3 V，DVDD 为 1.8 V；后续若 ID 仍异常，应优先复核供电、白色连接器接触和 MISO 回路。`));
children.push(makeTable([1900, 3300, 3800], [
  ["功能", "主控引脚", "采集板信号"],
  ["I²C", "IO15 / IO16", "SDA / SCL，100 kHz"],
  ["SPI", "IO07 / IO09 / IO11 / IO10", "SCK / MOSI / MISO / CS"],
  ["转换控制", "IO02 / IO00", "START / DRDY#（低有效）"],
  ["调试串口", "IO17 / IO18", "UART0 TX / RX"],
  ["模拟与数字供电", "电源网络", "AVDD=3.3 V，DVDD=1.8 V"],
]));
children.push(h2("3.2 软件根因归纳"));
children.push(makeTable([2400, 3400, 3200], [
  ["问题", "原因", "修复方向"],
  ["读写序列不可靠", "TXRX 模式下分离 write/read，可能读到发送阶段遗留 FIFO；纯读也不能可靠产生时钟", "统一为等长 TX/RX 的 writeread 全双工传输"],
  ["RREG 被忽略", "RESET 恢复 RDATAC，原流程未再次退出连续读模式", "RESET 等待后再次发送 SDATAC"],
  ["低速设置失真", "修改 bus_clk 只影响分频计算参数，未改变 32 MHz 外设时钟", "直接按 32 MHz 设置 BAUDR"],
  ["采样配置误读", "CONFIG1=0x06 实际为低功耗 250 SPS，并非高分辨率 500 SPS", "改为 0x86，启用内部 2.4 V 基准"],
]));
children.push(spacer(80));
children.push(note("定位结论：故障并非单一“ SPI 模式不匹配”，而是传输方式、复位状态机、时钟计算和寄存器配置共同造成的复合软件问题。"));
children.push(pageBreak());

// Page 5
children.push(h1("四、驱动修复方案"));
children.push(h2("4.1 全双工传输与复位流程"));
children.push(body(T`原程序分别调用 uapi_spi_master_write() 与 uapi_spi_master_read()。现以 uapi_spi_master_writeread() 完成等长发送和接收，使命令、虚拟时钟与返回数据处于同一全双工事务中，避免遗留 FIFO 数据污染 ID 和寄存器回读。`));
children.push(body(T`复位流程按器件状态机重新排列。RESET 会恢复 RDATAC，因此复位后的第二次 SDATAC 是读取 ID 前的必要步骤，而不是冗余命令。`));
children.push(makeTable([1100, 5500, 2400], [
  ["顺序", "操作", "目的"],
  ["1", "上电后等待 200 ms", "满足模拟与数字电路稳定时间"],
  ["2", "发送 SDATAC", "确保进入寄存器命令状态"],
  ["3", "发送 RESET 并等待", "恢复默认配置"],
  ["4", "再次发送 SDATAC", "退出 RESET 恢复的 RDATAC"],
  ["5", "连续三次读取 ID", "排除偶发通信错误"],
  ["6", "写入并回读配置寄存器", "确认配置真实生效"],
]));
children.push(h2("4.2 START 与 DRDY 控制"));
children.push(body(T`转换启动统一由 IO02 的 START 引脚完成，不再同时混用 START 引脚和 START 命令，减少状态不一致。启动后增加 20 ms DRDY 超时检查：若 DRDY# 未按预期拉低，则报告“DRDY timeout after START”，将身份识别失败与转换启动失败分开定位。`));
children.push(note("修复后的判定顺序：先确认 SPI 能稳定读取 ID，再确认寄存器配置，最后检查 START/DRDY 与连续采样；不得用单次非零回读替代完整判据。"));
children.push(pageBreak());

// Page 6
children.push(h1("五、关键配置与代码实现"));
children.push(h2("5.1 SPI、采样与寄存器配置"));
children.push(makeTable([2800, 2300, 3900], [
  ["项目", "最终设置", "说明"],
  ["SPI 默认时钟", "1 MHz，divider=32", "由 32 MHz 外设时钟直接计算 BAUDR"],
  ["低速排查时钟", "100 kHz，divider=320", "仅用于信号与时序排查"],
  ["I²C 时钟", "100 kHz", "读取 ICM20948"],
  ["ID", "0x90", "三次读取必须一致"],
  ["CONFIG1", "0x86", "高分辨率模式，500 SPS"],
  ["CONFIG2 / CONFIG3", "0x40 / 0xC0", "CONFIG3 启用内部 2.4 V 基准"],
]));
children.push(body(T`最终默认 SPI 采用 1 MHz，以兼顾 500 SPS 的 2 ms 采样周期。若在 100 kHz 下同时顺序执行 SPI 与 100 kHz I²C 读取，通信时间可能挤占采样周期，因此低速模式只作为排查手段，不作为最终连续采集配置。`));
children.push(h2("5.2 身份识别与微伏换算"));
children.push(body(T`身份判据为三次 ID 均稳定等于 0x90；配置回读的预期字节序为 90 86 40 c0。对 24 位有符号原始码进行微伏换算时，增益取 6、基准电压取 2.4 V，每个码对应 400000/8388607 μV。`));
children.push(codeBlock([
  "expected ID / CFG1 / CFG2 / CFG3 = 90 86 40 c0",
  "voltage_uV = raw * 400000 / 8388607",
  "Vref = 2.4 V, gain = 6, full-scale code = 8388607",
]));
children.push(body(T`换算实现保留了原始码的符号意义，避免把负向输入当作无符号数处理。该公式只修正数字量到电压量的映射；输入前端是否连接正确、信号幅值是否合理，仍需结合实测波形判断。`));
children.push(pageBreak());

// Page 7
children.push(h1("六、源码修改与编译验证"));
children.push(h2("6.1 修改文件"));
children.push(makeTable([6100, 2900], [
  ["文件", "修改内容"],
  ["application/samples/peripheral/collector/collector.c", "SPI、复位、START/DRDY、配置与换算"],
  ["application/samples/peripheral/collector/Kconfig", "增加采集器 SPI 频率配置"],
  ["build/config/target_config/ws63/menuconfig/acore/ws63_liteos_app.config", "默认 1 MHz，I²C 100 kHz"],
]));
children.push(h2("6.2 严格编译结果与验证边界"));
children.push(body(T`使用 IDE 可用的 riscv32-linux-musl-gcc 编译器，沿用原 compile_commands 中的严格警告参数，对修改后的 collector.c 直接编译。关键参数包含 -Wall、-Werror 和 -Wextra，返回码为 0。`));
children.push(codeBlock([
  "compiler: riscv32-linux-musl-gcc.exe",
  "options: -Wall -Werror -Wextra ...",
  "result: collector.c compiler exit code: 0",
]));
children.push(makeTable([3300, 5700], [
  ["验证项目", "实际状态"],
  ["驱动源码修改", "已完成"],
  ["collector.c 严格编译", "通过，返回码 0"],
  ["完整固件构建与 fwpkg", "未通过、未生成新包；旧 CMake 路径及中文路径编码问题导致构建失败"],
  ["烧录与 ADC 实机验证", "尚未执行，不能宣称 ADC 已调通"],
]));
children.push(body(T`严格编译完成后，仅将默认 SPI 配置调整为 1 MHz 并同步修改注释，C 源逻辑未再变化。该结果能够证明当前源码在所用编译参数下无编译错误，但不能替代完整链接、打包和硬件功能验证。`));
children.push(pageBreak());

// Page 8
children.push(h1("七、待上板验证步骤与判据"));
children.push(h2("7.1 烧录后的检查步骤"));
children.push(step(1, "解决工程完整构建路径问题，生成新的 fwpkg 后重新烧录，保留完整串口日志。"));
children.push(step(2, "核对 SPI 实际打印为 1000000 Hz、divider=32，并检查三次 ID 是否全部为 90。"));
children.push(step(3, "核对 ID/CFG1/CFG2/CFG3=90 86 40 c0，随后确认 START 后 DRDY# 正常拉低。"));
children.push(step(4, "连续运行采集任务，确认 ADC_rate 接近 500 SPS、spi_err=0，并观察微伏数据是否连续合理。"));
children.push(h2("7.2 预期日志与分支排查"));
children.push(plain("以下内容是待验证判据，不是本次已经获得的实验结果："));
children.push(codeBlock([
  "[COLLECTOR] SPI0 mode=1 clock=1000000 Hz divider=32",
  "[COLLECTOR] ADS1294 reset ret=0x0 IDs=90 90 90",
  "[COLLECTOR] ADS1294 ID/CFG1/CFG2/CFG3=90 86 40 c0",
  "[COLLECTOR] Initialization IMU=OK ADC=OK",
  "[COLLECTOR] ADC_rate=接近500 ... spi_err=0",
]));
children.push(makeTable([3300, 5700], [
  ["若出现的现象", "下一步排查"],
  ["ID 仍异常或三次不一致", "检查 AVDD/DVDD、白色连接器、SPI 接线与 MISO 回路"],
  ["ID 正确但 DRDY timeout after START", "检查 IO02/START、IO00/DRDY# 及其电平变化"],
]));
children.push(h1("八、结果讨论与结论"));
children.push(body(T`本轮已定位并修复多处明确的软件缺陷：SPI 改为全双工读写，RESET 后重新发送 SDATAC，BAUDR 按真实外设时钟设置，采样寄存器修正为高分辨率 500 SPS，并统一 START 控制、增加 DRDY 超时检查和修正微伏换算。collector.c 已通过严格参数编译。`));
children.push(body(T`由于完整固件尚未打包、未重新烧录，本报告不把预期日志当作实测结果。当前结论是“源码级修复完成，ADC 身份识别与 500 SPS 连续采集待上板验证”。只有实际日志满足全部判据后，才能判定 ADS1294 已调通。`));

const header = new Header({ children: [para(run("“智慧增肌”多模态信号采集板 · ADS1294 驱动修复与验证", {
  size: 18,
  color: COLORS.muted,
}), {
  alignment: AlignmentType.RIGHT,
  spacing: { after: 60 },
  border: { bottom: { style: BorderStyle.SINGLE, size: 4, color: COLORS.line, space: 4 } },
})] });
const footer = new Footer({ children: [para(new TextRun({
  children: [PageNumber.CURRENT],
  font,
  size: 18,
  color: COLORS.muted,
}), { alignment: AlignmentType.CENTER, spacing: { after: 0 } })] });
const emptyHeader = new Header({ children: [para(run(""), { spacing: { after: 0 } })] });
const emptyFooter = new Footer({ children: [para(run(""), { spacing: { after: 0 } })] });

const doc = new Document({
  creator: "黄乐然",
  title: "ADS1294 驱动修复与验证实验报告",
  description: "智慧增肌多模态信号采集板 ADS1294 故障复盘、代码修复与验证判据",
  features: { updateFields: true },
  styles: {
    default: {
      document: { run: { font, size: 22, color: COLORS.ink } },
    },
    paragraphStyles: [
      {
        id: "TOC1",
        name: "toc 1",
        basedOn: "Normal",
        next: "Normal",
        run: { font, size: 21, color: COLORS.ink },
        paragraph: { spacing: { after: 90, line: 280 } },
      },
      {
        id: "TOC2",
        name: "toc 2",
        basedOn: "Normal",
        next: "Normal",
        run: { font, size: 20, color: COLORS.muted },
        paragraph: { spacing: { after: 70, line: 260 } },
      },
    ],
  },
  sections: [{
    properties: {
      titlePg: true,
      page: {
        size: { width: 11906, height: 16838 },
        margin: { top: 1250, right: 1453, bottom: 1250, left: 1453, header: 600, footer: 600 },
      },
    },
    headers: { default: header, first: emptyHeader },
    footers: { default: footer, first: emptyFooter },
    children,
  }],
});

fs.writeFileSync(outputPath, await Packer.toBuffer(doc));
console.log(`Created: ${outputPath}`);
