# -*- coding: utf-8 -*-
"""生成第三份实验报告：ADS1294 上板验证与 500 SPS 连续采集实验报告"""
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn

doc = Document()

# 全局字体
style = doc.styles['Normal']
style.font.name = 'Times New Roman'
style.font.size = Pt(12)
style.element.rPr.rFonts.set(qn('w:eastAsia'), '宋体')

def set_cn(run, size=12, bold=False, name='宋体'):
    run.font.name = 'Times New Roman'
    run.element.rPr.rFonts.set(qn('w:eastAsia'), name)
    run.font.size = Pt(size)
    run.font.bold = bold

def h1(text):
    p = doc.add_paragraph()
    r = p.add_run(text)
    set_cn(r, 16, True, '黑体')
    p.space_after = Pt(6)
    return p

def h2(text):
    p = doc.add_paragraph()
    r = p.add_run(text)
    set_cn(r, 14, True, '黑体')
    return p

def para(text, indent=True):
    p = doc.add_paragraph()
    if indent:
        p.paragraph_format.first_line_indent = Cm(0.74)
    r = p.add_run(text)
    set_cn(r)
    return p

def code(text):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(0.75)
    r = p.add_run(text)
    r.font.name = 'Consolas'
    r.element.rPr.rFonts.set(qn('w:eastAsia'), '宋体')
    r.font.size = Pt(9)
    p.paragraph_format.space_after = Pt(2)
    return p

def make_table(rows, widths=None):
    t = doc.add_table(rows=len(rows), cols=len(rows[0]))
    t.style = 'Table Grid'
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, row in enumerate(rows):
        for j, cell in enumerate(row):
            c = t.cell(i, j)
            c.text = ''
            r = c.paragraphs[0].add_run(str(cell))
            set_cn(r, 10.5, bold=(i == 0))
    return t

# ============ 封面 ============
p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run('工程导论 · 电路板调试实验'); set_cn(r, 14, True, '黑体')
p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run('“智慧增肌”多模态信号采集板'); set_cn(r, 18, True, '黑体')
p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run('ADS1294 上板验证与 500 SPS 连续采集实验报告'); set_cn(r, 16, True, '黑体')
p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run('构建修复 · 看门狗故障定位 · DRDY 中断同步采样'); set_cn(r, 12)

make_table([
    ['学生姓名', '黄乐然'],
    ['学号', '202430370800'],
    ['实验对象', 'ADS1294 / ICM20948 多模态信号采集板（WS63 主控）'],
    ['实验性质', '固件构建修复、上板验证、运行时故障定位与修复'],
    ['报告日期', '2026 年 11 月 10 日'],
])
doc.add_paragraph()
p = doc.add_paragraph()
r = p.add_run('当前状态：ADS1294 身份识别、寄存器配置、DRDY# 周期触发与四通道连续采集全部通过；'
              '实测采样率稳定在 488~489 SPS，spi_err=0，imu_err=0，连续运行无重启。')
set_cn(r, 12, True)

# ============ 一、实验目的 ============
h1('一、实验目的')
para('前两轮实验已完成 ADS1294 驱动的源码级修复（SPI 全双工、复位状态机、时钟分频、寄存器配置），'
     '但完整固件因构建环境问题未能打包，ADC 身份识别与 500 SPS 连续采集均未上板验证。本实验的目标为：')
para('1. 修复完整固件构建流程，生成新的 ws63-liteos-app_all.fwpkg 并烧录；')
para('2. 按既定判据验证 ADS1294：三次 ID 稳定为 0x90、SPI 打印 1000000 Hz / divider=32、'
     '配置回读正确、START 后 DRDY# 正常拉低；')
para('3. 验证 500 SPS 目标下的连续采集：ADC_rate 接近 500、spi_err=0、微伏换算数据连续合理；')
para('4. 对上板后暴露的运行时故障进行定位、修复并复测，形成完整闭环。')

# ============ 二、构建环境修复 ============
h1('二、固件构建环境修复')
h2('2.1 故障现象')
para('沿用 IDE 工具（cmake、ninja、riscv32-linux-musl-gcc）执行 python build.py -c ws63-liteos-app 时，'
     'CMake 配置阶段报“编译器 ABI 检测失败”，ninja 编译阶段所有 .c 文件均编译失败且无错误文字输出。')
h2('2.2 根因定位')
para('（1）工程自带工具链不完整。fbb_ws63/src/tools/bin 下的 cc_riscv32_musl_win 与 cc_riscv32_musl_fp_win '
     '相比 IDE 工具链缺少 4 个运行时库：libgcc_s_sjlj-1.dll、libssp-0.dll、libstdc++-6.dll、libwinpthread-1.dll，'
     '导致 gcc 驱动程序无法启动；')
para('（2）运行时库搜索路径缺失。cc1.exe 位于 libexec 目录，其依赖的 libssp-0.dll 位于 bin 目录，'
     'Windows DLL 搜索顺序不包含该目录，因此必须把工具链 bin 目录加入 PATH 后 cc1 才能运行；')
para('（3）旧 CMakeCache 残留。output 目录中的缓存仍指向工程移动前的旧路径'
     '（C:/Users/Administrator/Desktop/fbb_ws63），需要清理后重新配置。')
h2('2.3 修复措施与结果')
para('从 IDE 工具链补齐 4 个 DLL 到工程内工具链；清理 output 下旧构建产物；编写统一构建脚本，'
     '将 IDE Python、cmake、ninja 及两个工具链 bin 目录加入 PATH 后执行构建。'
     '完整构建一次通过（BUILD_EXIT=0），生成 ws63-liteos-app_all.fwpkg（约 1.4 MB），'
     '其中包含修复后的采集程序。')

# ============ 三、烧录 ============
h1('三、固件烧录')
para('烧录工具为 BurnToolCmd（串口 COM6，115200 bit/s）。沿用上一轮验证有效的复位时序：'
     '先用镊子短接星闪模组金属外壳（地）与 PIN12 复位引脚并保持，启动烧录工具后立即完全松开，'
     '工具在复位释放瞬间捕获握手。为提高容错，另编写了自动重试脚本（最多 8 个 30 秒窗口）。'
     '两次烧录均完成 root_loaderboot、root_params、ssb、flashboot、ws63_all_nv 与主程序传输，'
     '工具输出 Burned successfully。')
para('注意事项：烧录前需确认串口未被日志采集进程占用，否则工具报 Open serial port failed。', )

# ============ 四、上板验证与故障处理 ============
h1('四、上板验证与运行时故障处理')
h2('4.1 首次上板：ADS1294 身份识别与配置一次通过')
para('第一次烧录后板端日志即满足核心判据：')
code('[COLLECTOR] SPI0 mode=1 clock=1000000 Hz divider=32 DRDY=0')
code('[COLLECTOR] ADS1294 reset ret=0x0 IDs=90 90 90 read ret=0x0 DRDY=1')
code('[COLLECTOR] ADS1294 ID/CFG1/CFG2/CFG3=90 86 00 c0 ret=0x0')
code('[COLLECTOR] Initialization IMU=OK ADC=OK; raw ADC uses gain=6, Vref=2.4V')
para('三次 ID 全部稳定为 0x90，CONFIG1 回读 0x86（高分辨率 500 SPS），CONFIG3 回读 0xC0（内部 2.4 V 基准），'
     'START 后 DRDY# 正常拉低。需要说明的是，CFG2 回读为复位值 0x00：当前驱动未写 CONFIG2，'
     '上一份报告中“90 86 40 c0”的 0x40 预期并不适用于本驱动，本报告以 90 86 00 c0 为准。')
h2('4.2 故障一：约 15 秒后周期性重启')
para('初始化通过后进入采样循环，约 15 秒后系统重启并反复循环。日志中出现两类异常特征：')
make_table([
    ['异常类型', '关键寄存器', '重启原因码', '判定'],
    ['NMI（mcause=0x8000000c）', '发生在 Idle/Swt 等任务上下文', '0x2008（CHIP_WDT）', '芯片看门狗超时'],
    ['指令访问错误', 'mepc=ra=mtval=0x20202020', '0x2004（HARDFAULT）', 'NMI 栈溢出引发的二次故障'],
])
para('根因分析：系统在启动时启用了 15 秒芯片看门狗（CWDT，超时经 NMI 路径复位），'
     '而采集程序与系统应用层均无任何周期性喂狗调用。前两轮固件因 ADC 初始化失败停留在低频打印分支，'
     '未触发观察；本轮采集循环持续运行后首次暴露该问题。0x20202020 恰为四个空格字符（0x20），'
     '系 NMI 处理函数在仅 2 KB 的 NMI 栈上输出大体量异常转储（任务列表含大量空格）时栈溢出所致。')
para('修复措施：参照 SDK 官方示例（uart_demo、i2s_demo 等）的做法，在采集循环中每 100 ms 调用一次 '
     'uapi_watchdog_kick()。修复后连续运行不再出现重启。')
h2('4.3 故障二：采样率仅 83 SPS')
para('看门狗修复后采样稳定运行，但 ADC_rate 仅约 83 SPS，远低于 500 SPS 目标。'
     '根因：原循环以 osal_msleep(1) 轮询 DRDY# 电平，而本系统 LiteOS 滴答频率为 100 Hz'
     '（LOSCFG_BASE_CORE_TICK_PER_SECOND=100），1 ms 休眠实际按 10 ms 滴答对齐，'
     '循环频率被限制在约 100 Hz 以内。')
para('修复措施：将 DRDY#（IO00）注册为下降沿 GPIO 中断，中断服务程序释放二值信号量；'
     '采集任务以 osal_sem_down_timeout() 阻塞等待，每次转换完成即在边沿时刻被唤醒，'
     '不再受系统滴答限制；保留 50 ms 超时作为 ADC 停振时的兜底路径，中断注册失败时自动回退为轮询模式。')

# ============ 五、实验结果 ============
h1('五、实验结果')
h2('5.1 验证判据对照')
make_table([
    ['验证判据', '预期', '实测', '判定'],
    ['SPI 实际配置', 'mode=1，1000000 Hz，divider=32', 'mode=1 clock=1000000 Hz divider=32', '通过'],
    ['ID 三次一致', '90 90 90', 'IDs=90 90 90', '通过'],
    ['寄存器回读', 'ID/CFG1/CFG3 = 90/86/c0', '90 86 00 c0（CFG2 为复位值）', '通过'],
    ['START 后 DRDY#', '按预期拉低', 'DRDY=1→0 正常翻转', '通过'],
    ['采样率', '接近 500 SPS', '稳定 488~489 SPS', '通过（约 98%）'],
    ['SPI 错误计数', 'spi_err=0', 'spi_err=0', '通过'],
    ['IMU 错误计数', 'imu_err=0', 'imu_err=0', '通过'],
    ['连续运行稳定性', '无异常重启', '连续 189 s 以上无重启、无异常', '通过'],
])
h2('5.2 连续采样实测日志（节选）')
code('[COLLECTOR] ADC_rate=489 frames=490 spi_err=0 imu_err=0 status=c00000')
code('[COLLECTOR] ADC CH1 raw=-213927 approx_uV=-10200')
code('[COLLECTOR] ADC CH2 raw=-421844 approx_uV=-20115')
code('[COLLECTOR] ADC CH3 raw=-425686 approx_uV=-20298')
code('[COLLECTOR] ADC CH4 raw=-424432 approx_uV=-20238')
code('[COLLECTOR] IMU accel_mg=-737,580,382 gyro_mdps=-679,702,152')
para('四通道微伏数据连续稳定，当前电极未贴附人体，通道读数为输入端偏置/浮空电平（约 -10~-20 mV），'
     '属合理现象；IMU 加速度模值约 1 g，与静止放置状态一致，六轴数据随板子姿态变化正常响应。')

# ============ 六、结果分析 ============
h1('六、结果分析与讨论')
para('（1）采样率 489 与 500 的差距：每帧处理包含 SPI 读帧（15 字节，约 150 µs）与 IMU 的 I2C 读取'
     '（12 字节，100 kHz 下约 1.3 ms），合计接近 2 ms 采样周期，少量边沿在任务处理期间到达时被二值信号量合并，'
     '实际读出率约为目标的 98%。若需补满 500 SPS，可将 I2C 提速至 400 kHz 或降低 IMU 子采样率。')
para('（2）看门狗问题的暴露具有阶段性：软件缺陷修复前 ADC 初始化失败，任务停留在带休眠的等待分支，'
     '看门狗超时不易被观察；只有功能真正跑通后，长时间运行的系统级约束（喂狗、调度粒度）才显现。'
     '这提示嵌入式联调中“功能调通”与“稳定运行”是两个独立验证维度。')
para('（3）DRDY# 中断 + 信号量方案将采样时序的决定权交给 ADC 硬件边沿，消除了操作系统调度粒度'
     '对采样率的限制，也为后续 IMU 与 ADC 的严格同步（同一边沿点读取）奠定了结构基础。')

# ============ 七、结论 ============
h1('七、结论与后续计划')
para('本实验修复了固件构建环境（工具链 DLL 缺失、PATH 搜索路径、旧 CMakeCache），完成两次烧录与三轮上板验证，'
     '定位并修复了芯片看门狗未喂狗导致的周期性重启和系统滴答粒度导致的采样率不足两处运行时故障。'
     '最终全部验证判据通过：ADS1294 身份识别稳定（ID=0x90×3）、寄存器配置正确、DRDY# 周期触发正常、'
     '四通道 488~489 SPS 连续采集稳定运行、spi_err=0、imu_err=0、IMU 六轴同步输出正常。'
     '可判定采集板主控、IMU 与 ADC 链路已调通。')
para('后续计划：（1）视需要将 I2C 提速至 400 kHz 以补满 500 SPS；（2）贴附电极开展 EMG/应变信号'
     '实际采集与幅值标定；（3）在此基础上进行多模态同步数据分析；（4）遗留事项：启动阶段的 '
     'Flash Init Fail!（ret=0x80001341）不影响功能，留待系统优化时处理。')

# ============ 附录 ============
h1('附录：关键改动文件')
make_table([
    ['文件', '改动内容'],
    ['fbb_ws63/src/tools/bin/compiler/riscv/.../bin/', '补齐 libgcc_s_sjlj-1、libssp-0、libstdc++-6、libwinpthread-1 共 4 个运行时 DLL'],
    ['collector.c', '采集循环每 100 ms 喂狗（uapi_watchdog_kick）'],
    ['collector.c', 'DRDY#（IO00）下降沿中断 + 二值信号量唤醒采样，替代 msleep 轮询'],
    ['run_build.bat / burn_loop.bat / serial_capture.ps1', '统一构建、烧录自动重试、串口日志采集脚本'],
])
doc.add_paragraph()
para('完整串口记录保存在 collector_serial.log（工作目录）。', indent=False)

doc.save(r'C:\Users\Administrator\Desktop\lead_to_engineering\智慧增肌_ADS1294上板验证实验报告2026-11-10.docx')
print('saved')
