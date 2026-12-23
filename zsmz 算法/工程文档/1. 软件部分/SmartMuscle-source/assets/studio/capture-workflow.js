'use strict';

async function finishCapture(reason = '采集已结束') {
  const captured = session;
  recording = false;
  if (captured.source === 'bench' || captured.source === 'public') stopStream();
  if (captured.cursor === null) {
    render();
    return toast(reason + '，本次没有收到可分析的采样点。');
  }
  if (captured.source === 'device') {
    persistProtocol();
    const phase = captured.events.filter(e => e.kind === 'protocol_phase').at(-1);
    if (phase) phase.t1 = captured.cursor;
  }
  makePersonalReport(false);
  const reportIssue = $('reportSaveState').dataset.reportIssue;
  if (captured.source !== 'device' && captured.source !== 'import') {
    $('reportSaveState').textContent = reportIssue || reason + '。可下载本次回放的报告。';
    $('globalStatus').textContent = reason;
    return;
  }
  const message = text => {
    if (session === captured) {
      $('reportSaveState').textContent = reason + '。' + text + (reportIssue ? ' '+reportIssue : '');
      $('globalStatus').textContent = reason + '。' + text;
    }
  };
  message('正在保存完整记录…');
  try {
    const saved = await persistSession('结束采集');
    message(saved.disk ? '原始记录已写入磁盘并通过校验。' :
      saved.browser ? '原始记录已存浏览器缓存。' + (saved.error || '') :
      '保存失败，请导出完整 JSON。' + (saved.error || ''));
  } catch (error) {
    message('保存失败，请导出完整 JSON。' + error.message);
  }
}

let loadingBench = false;
async function startBenchReplay() {
  if (loadingBench || recording || streamTimer || transportName !== '未连接') return;
  const original = session;
  loadingBench = true;
  try {
    const response = await fetch('data/ws63-bench-12s.txt');
    if (!response.ok) throw Error('无法读取实板样例');
    const blocks = (await response.text()).trim().split(/\r?\n/).map(line => SmartMuscleProtocol.decodeLine(line));
    if (!blocks.length || blocks.some(b => !b)) throw Error('样例缺少有效 SMB1 包');
    if (original !== session || recording || streamTimer || transportName !== '未连接') return;
    if (session.cursor !== null && !confirm('回放将替换当前记录。请先保存，继续回放？')) return;
    newSession('bench', {...Muscle.DEFAULT, motionEnabled:false, fatigueEnabled:false});
    const capture = session;
    capture.protocol = {subject:'WS63 台架', visit:'12 秒节选', exercise:'台架验证'};
    capture.benchEvidence = {log:'verify_20261119_100942.log · 起始 150 包节选', blocks:0, nonNineAxisBlocks:0};
    let index = 0;
    const firstUs = blocks[0].diagnostics.t0Us;
    const start = performance.now();
    function tick() {
      if (session !== capture) return;
      const elapsedUs = (performance.now() - start) * 1000;
      while (index < blocks.length && blocks[index].diagnostics.t0Us - firstUs <= elapsedUs) {
        const block = blocks[index++];
        Muscle.packet(block.packets, capture);
        capture.benchEvidence.blocks++;
        if (block.diagnostics.imuAxes !== 9) capture.benchEvidence.nonNineAxisBlocks++;
      }
      if (index === blocks.length) return finishCapture('实板样例回放完成');
      streamTimer = setTimeout(tick, Math.max(1, (blocks[index].diagnostics.t0Us - firstUs - elapsedUs) / 1000));
    }
    tick();
    $('globalStatus').textContent = '正在按板端时间回放 WS63 台架记录';
    page('live');
  } catch (error) {
    toast('台架回放失败，' + error.message);
  } finally {
    loadingBench = false;
  }
}

function renderCaptureStatus() {
  document.body.classList.toggle('has-samples', session.cursor !== null);
  const connected = transportName !== '未连接';
  const now = performance.now();
  if (!$('device').classList.contains('hidden')) {
    const inputs = link.inputs || {};
    $('wireState').textContent = !connected ? '等待连接' : link.device ? 'SMB1 · CRC 校验' : '已连接 · 等待 SMB1';
    for (const kind of ['emg', 'imu', 'flex']) {
      const input = connected && inputs[kind];
      $('wire-' + kind).textContent = !input ? '等待码流' :
        (now - input.arrival > 2000 ? '已停更' : '正在接收') + ' · ' + input.rate + ' Hz';
    }
    $('wireDetail').textContent = connected && link.device ?
      boardConfigIssue() || ('最近包 IMU ' + (!link.deviceHasImu ? '待接入' : link.device.imuAxes + ' 轴') +
        ' · 本连接 SMB1 异常 ' + link.protocolErrors + ' 包 · 板端累计丢块 ' + link.device.droppedBlocks) :
      connected && link.protocolErrors ? '已收到异常 SMB1 包 ' + link.protocolErrors + ' 个，等待完整有效包。请核对波特率和串口日志。' :
      '收包后显示标称采样率。CH4 标定前保留原始 ADC 码。';
    $('connectionSummary').textContent = connected ? transportName : '尚未建立连接';
  }
  if (!$('live').classList.contains('hidden')) {
    const window = session.currentWindow(recording);
    $('signalSource').textContent = session.source === 'bench' ? 'WS63 台架记录 · 回放' :
      recording ? transportName + ' · 采集中' : session.cursor !== null ? datasetLabel(session.source) : '等待采集';
    $('signalRms').textContent = window ? format(window.rms, 1) + ' μV' : '—';
    $('signalMdf').textContent = Number.isFinite(window?.mdf) ? format(window.mdf, 1) + ' Hz' : '—';
    $('signalWindows').textContent = String(session.windows.length);
  }
}
setInterval(renderCaptureStatus, 300);

$('reportRawDownload').onclick = () => $('exportSession').click();

// The report preview is replaced as a unit. Keep the replay choices tied to that version.
let replayReportSession = null;
let replayReportPoints = [];
function refreshReportReplayPicker() {
  const frame = $('reportPreview');
  const hasReport = session.cursor !== null && Boolean(frame?.getAttribute('srcdoc'));
  const selector = $('reportReplayPoint');
  replayReportSession = hasReport ? session : null;
  replayReportPoints = hasReport ? SmartReportReviewPoints.summarize(session).points : [];
  selector.replaceChildren();
  for (const [index,point] of replayReportPoints.entries()) {
    selector.add(new Option(point.title + ' · ' + point.time, String(index)));
  }
  if (!replayReportPoints.length) selector.add(new Option('本场没有可定位的重点片段', ''));
  selector.disabled = !replayReportPoints.length;
  $('reportReplayOpen').disabled = !replayReportPoints.length;
  $('reportReplayPicker').hidden = !hasReport;
}

new MutationObserver(records => {
  if (records.some(r => r.target === $('personal') || r.target === $('reportPreview'))) refreshReportReplayPicker();
}).observe($('personal'), {childList:true, subtree:true, attributes:true, attributeFilter:['srcdoc']});
refreshReportReplayPicker();
$('reportReplayOpen').onclick = () => {
  if (replayReportSession !== session || !$('reportPreview').getAttribute('srcdoc')) return refreshReportReplayPicker();
  const point = replayReportPoints[$('reportReplayPoint').selectedIndex];
  if (point) jumpToEvent({t0:point.t0, t1:point.t1, detail:point.title + ' · ' + point.detail});
};

$('publicReportDemo').onclick = async function () {
  const before = session;
  const available = () => session === before && before.cursor === null && !recording && !streamTimer && transportName === '未连接';
  const status = $('publicReportStatus');
  if (!available()) { status.textContent = '请先结束设备连接或当前回放。'; return; }
  this.disabled = true;
  status.textContent = '正在读取公开记录并计算分析窗…';
  try {
    await datasetsReady;
    const data = await getDataset('Sub3_DyEl25');
    if (!available() || $('personal').classList.contains('hidden')) return;
    ingestPublic(data, false);
    await finishCapture('公开训练示例分析完成');
  } catch (error) {
    status.textContent = '读取公开训练记录失败，' + error.message;
  } finally {
    if (status.textContent.includes('正在读取')) status.textContent = '';
    this.disabled = false;
  }
};

if (new URLSearchParams(location.search).get('demo') === 'training') {
  page('personal');
  $('publicReportDemo').click();
}
