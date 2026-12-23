'use strict';
/* 链路稳定性测试：只测“收到什么、间隔多长、有没有断”，不写个人档案。
   复用 transport.js 的真实连接与收包路径（安卓 BLE / 电脑 BLE / 串口 / WebSocket）。 */

const Stability = (() => {
  const st = {
    running: false, startedAt: 0, stoppedAt: 0, duration: 0, timer: null,
    arrivals: 0, bytes: 0, intervals: [], lastAt: 0, maxGap: 0,
    lines: 0, bad: 0, seqGaps: 0, seqOutOfOrder: 0, seqFirst: null, seqLast: null, seqAbsent: 0,
    stream: {}, seconds: {}, log: [], sessionStartLink: null, droppedLink: false,
    pings: { sent: 0, got: 0, rtt: [] }, transport: '未连接', ended: null
  };
  const MAX_LOG = 300;
  const pendingPings = new Map();

  function reset() {
    clearInterval(st.timer);
    pendingPings.clear();
    st.byStream = {};
    Object.assign(st, {
      running: false, startedAt: 0, stoppedAt: 0, timer: null, arrivals: 0, bytes: 0, intervals: [], lastAt: 0, maxGap: 0,
      lines: 0, bad: 0, seqGaps: 0, seqOutOfOrder: 0, seqFirst: null, seqLast: null, seqAbsent: 0,
      stream: {}, seconds: {}, log: [], sessionStartLink: null, droppedLink: false,
      pings: { sent: 0, got: 0, rtt: [] }, ended: null
    });
    st.transport = transportName;
  }
  function nowText() { const d = new Date(); return d.toTimeString().slice(0, 8) + '.' + String(d.getMilliseconds()).padStart(3, '0'); }
  function note(kind, detail) {
    st.log.push({ at: nowText(), kind, detail });
    if (st.log.length > MAX_LOG) st.log.shift();
    if (!$('stability').classList.contains('hidden')) renderLog();
  }
  function secondsKey() { return Math.max(0, Math.floor((performance.now() - st.startedAt) / 1000)); }

  /* 原始字节：统计到达节奏与吞吐。接在 transport 的 bytes() 之后，不改变解析行为。 */
  function onArrival(data, isText) {
    if (!st.running) return;
    const now = performance.now();
    st.arrivals += 1;
    st.bytes += data.length;
    st.stream[isText ? 'text' : 'binary'] = (st.stream[isText ? 'text' : 'binary'] || 0) + 1;
    if (st.lastAt) {
      const gap = now - st.lastAt;
      st.intervals.push(gap);
      if (gap > st.maxGap) st.maxGap = gap;
      if (gap > 3000) note('断流', '超过 3 秒没有收到数据（' + Math.round(gap) + ' ms）');
    }
    st.lastAt = now;
    const key = String(secondsKey());
    st.seconds[key] = (st.seconds[key] || 0) + data.length;
  }

  /* 逐行报文：统计完整行、解析失败、seq 跳变。 */
  function onSample(obj) {
    const seq = obj?.seq ?? obj?.emg_seq;
    if (!Number.isSafeInteger(seq)) { st.seqAbsent++; return; }
    const stream = obj.stream || 'sample';
    const count = Array.isArray(obj.samples) ? obj.samples.length : 1;
    const expected = st.byStream[stream];
    if (expected !== undefined && seq < expected) {
      st.seqOutOfOrder++;
    } else if (expected !== undefined && seq > expected) {
      st.seqGaps++;
      if (st.seqGaps <= 30) note('序号跳变', stream + ' 期望 ' + expected + '，收到 ' + seq);
    }
    st.byStream[stream] = Math.max(expected ?? 0, seq + count);
    st.seqFirst ??= seq;
    st.seqLast = seq;
  }

  // Observe the same framed, CRC-checked packets accepted by the capture path.
  // A USB read or BLE notification may contain a partial line or multiple lines.
  window.linkStability = {
    arrival: onArrival,
    packet(obj) {
      if (!st.running || obj?.type === 'source') return;
      st.lines++;
      if (Array.isArray(obj)) obj.forEach(onSample);
      else onSample(obj);
    },
    invalid(text) {
      if (!st.running) return;
      st.lines++;
      st.bad++;
      if (st.bad <= 30) note('解析失败', text.slice(0, 120));
    },
    disconnected(reason) {
      pendingPings.clear();
      if (!st.running) return;
      st.droppedLink = true;
      note('断开', reason);
      stop(reason);
    },
    pong(id) {
      if (!pendingPings.has(id)) return;
      const elapsed = performance.now() - pendingPings.get(id);
      pendingPings.delete(id);
      if (elapsed > 2000) return;
      st.pings.got++;
      st.pings.rtt.push(elapsed);
    }
  };

  function start() {
    if (st.running) return;
    if (transportName === '未连接') return toast('先在“设备与标定”里连上臂带，再开始测试');
    reset();
    st.running = true;
    st.startedAt = performance.now();
    st.duration = Number($('stDuration').value) || 0;
    st.transport = transportName;
    note('开始', '通道 ' + transportName + '，计划 ' + (st.duration ? st.duration + ' 秒' : '手动停止'));
    setBadge('测试中', 'is-online');
    $('stState').textContent = '正在测试：只统计收包，不记录训练数据。保持佩戴和设备位置不变，避免中途触碰。';
    st.timer = setInterval(tick, 500);
    tick();
  }
  function stop(reason = '手动停止') {
    if (!st.running) return;
    st.running = false;
    st.stoppedAt = performance.now();
    clearInterval(st.timer); st.timer = null;
    st.ended = finish(reason);
    note('结束', reason);
    setBadge('已结束', st.ended.level === 'good' ? 'is-online' : 'is-offline');
    $('stState').textContent = '测试结束：' + st.ended.verdict;
    render();
  }
  function tick() {
    if (!st.running) return;
    const elapsed = (performance.now() - st.startedAt) / 1000;
    const left = st.duration ? Math.max(0, st.duration - elapsed) : 0;
    $('stCountdown').textContent = '已测 ' + elapsed.toFixed(1) + ' 秒' + (st.duration ? '，剩余 ' + left.toFixed(0) + ' 秒' : '（手动停止）') + ' · 收到 ' + st.arrivals.toLocaleString() + ' 次通知 / ' + SmartStorage.sizeText(st.bytes);
    if (st.duration && elapsed >= st.duration) stop('到达设定时长');
    render();
  }
  function percentile(values, p) {
    if (!values.length) return null;
    const a = values.slice().sort((x, y) => x - y);
    return a[Math.min(a.length - 1, Math.max(0, Math.floor(a.length * p)))];
  }
  function finish(reason) {
    const end = st.running ? performance.now() : st.stoppedAt;
    const secs = Math.max(0.001, (end - st.startedAt) / 1000);
    const gapThreshold = Math.max(1000, Number($('stExpectedMs').value || 0) * 3 || 1000);
    const tail = st.arrivals ? end - st.lastAt : 0;
    const maxGap = Math.max(st.maxGap, tail);
    const bigGaps = st.intervals.filter(v => v > gapThreshold).length + Number(tail > gapThreshold);
    const cv = st.intervals.length > 1 ? (() => {
      const mean = st.intervals.reduce((a, b) => a + b, 0) / st.intervals.length;
      const sd = Math.sqrt(st.intervals.reduce((s, v) => s + (v - mean) ** 2, 0) / st.intervals.length);
      return sd / mean;
    })() : null;
    const parseRate = st.lines ? (st.lines - st.bad) / st.lines : null;
    const p95 = percentile(st.intervals, 0.95), median = percentile(st.intervals, 0.5);
    const problems = [];
    if (st.droppedLink) problems.push('测试期间连接断开');
    if (bigGaps) problems.push('出现 ' + bigGaps + ' 次超过 ' + Math.round(gapThreshold) + ' ms 的空档（最长 ' + Math.round(maxGap) + ' ms）');
    if (st.bad) problems.push(st.bad + ' 行报文无法解析');
    if (st.seqGaps) problems.push(st.seqGaps + ' 处序号跳变（可能真的丢包）');
    if (st.seqOutOfOrder) problems.push(st.seqOutOfOrder + ' 次序号回退');
    if (parseRate !== null && parseRate < 0.99) problems.push('解析成功率 ' + (parseRate * 100).toFixed(2) + '% 低于 99%');
    if (!st.arrivals) problems.push('没有收到任何数据');
    else if (st.lines === st.bad) problems.push('尚未收到可解析的采样报文');
    const level = problems.length === 0 ? 'good' : (st.droppedLink || !st.arrivals) ? 'bad' : 'warn';
    const verdict = level === 'good' ? '本段测试未见丢包或断流，可以再测两次确认。' : level === 'bad' ? '链路不可用或未收到数据，先检查连接与固件发送。' : '发现需要复核的问题：' + problems.join('；') + '。';
    return {
      schema: 'smartmuscle.link-test.v1', at: new Date().toISOString(), reason, transport: st.transport, duration_s: Number(secs.toFixed(2)),
      arrivals: st.arrivals, bytes: st.bytes, avg_bps: Number((st.bytes / secs).toFixed(1)),
      interval_ms: { median, p95, max: Number(maxGap.toFixed(1)), count: st.intervals.length, cv: cv === null ? null : Number(cv.toFixed(3)) },
      gap_threshold_ms: Math.round(gapThreshold), big_gaps: bigGaps,
      lines: st.lines, bad_lines: st.bad, parse_rate: parseRate === null ? null : Number(parseRate.toFixed(5)),
      seq: { first: st.seqFirst, last: st.seqLast, gaps: st.seqGaps, out_of_order: st.seqOutOfOrder, without_seq: st.seqAbsent },
      pings: { sent: st.pings.sent, got: st.pings.got, rtt_median: percentile(st.pings.rtt, 0.5), rtt_p95: percentile(st.pings.rtt, 0.95) },
      per_second_bytes: st.seconds, stream: st.stream, level, verdict, problems, log: st.log.slice(-200)
    };
  }

  function setBadge(text, cls) {
    const b = $('stBadge');
    if (!b) return;
    b.textContent = text;
    b.className = 'storage-badge ' + cls;
  }

  function render() {
    const host = $('stCards');
    if (!host) return;
    const secs = st.running ? (performance.now() - st.startedAt) / 1000 : (st.startedAt && st.stoppedAt ? (st.stoppedAt - st.startedAt) / 1000 : 0);
    const median = percentile(st.intervals, 0.5), p95 = percentile(st.intervals, 0.95);
    const cards = [
      ['收到通知 / 字节', st.arrivals.toLocaleString() + ' 次 / ' + SmartStorage.sizeText(st.bytes), secs ? '平均 ' + Math.round(st.bytes / Math.max(1, secs)).toLocaleString() + ' B/s' : '尚未开始'],
      ['到达间隔 中位 / P95', (median == null ? '—' : median.toFixed(0)) + ' / ' + (p95 == null ? '—' : p95.toFixed(0)) + ' ms', '最长空档 ' + (st.maxGap ? Math.round(st.maxGap) : 0) + ' ms'],
      ['解析 / 失败行', st.lines.toLocaleString() + ' / ' + st.bad, st.seqGaps ? '序号跳变 ' + st.seqGaps + ' 处' : '序号连续或未提供 seq'],
      ['PING 回显', st.pings.sent ? st.pings.got + ' / ' + st.pings.sent : '未测', st.pings.rtt.length ? 'RTT 中位 ' + Math.round(percentile(st.pings.rtt, 0.5)) + ' ms' : '固件不回显时为空']
    ];
    host.replaceChildren(...cards.map(([title, value, note]) => {
      const c = textNode('article', '', 'monitor-card');
      c.append(textNode('small', title), textNode('strong', value), textNode('p', note));
      return c;
    }));
    $('stNotes').textContent = st.running ? '测试进行中，请不要切换连接方式或打开录像。' : (st.ended ? st.ended.verdict : '还没有测试结果。');
    drawRate();
    renderHistogram();
  }

  function drawRate() {
    const canvas = $('stRate');
    if (!canvas) return;
    const w = Math.max(280, canvas.clientWidth), h = 150, d = window.devicePixelRatio || 1;
    canvas.width = w * d; canvas.height = h * d;
    const ctx = canvas.getContext('2d'); ctx.setTransform(d, 0, 0, d, 0, 0);
    ctx.clearRect(0, 0, w, h); ctx.font = '10px sans-serif'; ctx.fillStyle = '#6e8075';
    const keys = Object.keys(st.seconds).map(Number).sort((a, b) => a - b);
    if (!keys.length) { ctx.fillText('等待测试数据', 12, 30); return; }
    const max = Math.max(...keys.map(k => st.seconds[k])) || 1, span = Math.max(30, keys.at(-1) + 1);
    ctx.fillText(SmartStorage.sizeText(max), 0, 12);
    const bw = Math.max(1, (w - 20) / span);
    for (const k of keys) {
      const height = (st.seconds[k] / max) * (h - 30);
      ctx.fillStyle = '#168268';
      ctx.fillRect(10 + k * bw, h - 18 - height, Math.max(1, bw - 0.5), height);
    }
    ctx.fillStyle = '#6e8075';
    ctx.fillText('0 s', 10, h - 4); ctx.fillText(span + ' s', w - 45, h - 4);
  }
  function renderHistogram() {
    const host = $('stHistogram');
    if (!host) return;
    if (!st.intervals.length) { host.replaceChildren(textNode('p', '等待数据')); return; }
    const buckets = [[0, 10], [10, 20], [20, 50], [50, 100], [100, 250], [250, 500], [500, 1000], [1000, 3000], [3000, Infinity]];
    const rows = buckets.map(([lo, hi]) => ({ label: hi === Infinity ? '> 3000 ms' : lo + '–' + hi + ' ms', n: st.intervals.filter(v => v >= lo && v < hi).length }));
    const total = st.intervals.length || 1;
    host.replaceChildren(tableView(['间隔', '次数', '占比'], rows.map(r => [r.label, r.n, (r.n / total * 100).toFixed(1) + '%'])));
  }
  function renderLog() {
    const host = $('stLog');
    if (!host) return;
    host.replaceChildren();
    if (!st.log.length) { host.append(textNode('p', '还没有异常记录。')); return; }
    for (const row of st.log.slice().reverse().slice(0, 80)) {
      const d = textNode('article', '', 'disk-row');
      d.append(textNode('strong', row.at + ' · ' + row.kind), textNode('p', row.detail));
      host.append(d);
    }
    if (st.log.length > 80) host.append(textNode('small', '只显示最近 80 条，完整记录在导出报告里。'));
  }
  function renderLinkInfo() {
    const host = $('stLinkInfo');
    if (!host) return;
    const sorted = link.rtt.slice().sort((a, b) => a - b);
    host.replaceChildren(tableView(['项目', '当前值'], [
      ['当前通道', transportName],
      ['已收到字节 / 通知', link.bytes.toLocaleString() + ' / ' + link.notifications],
      ['已解析 / 解析错误', link.messages + ' / ' + link.invalid],
      ['写入失败 / PING 超时', link.failed + ' / ' + link.timeouts],
      ['PING 回显中位 / P95', sorted.length ? Math.round(sorted[Math.floor(sorted.length * 0.5)]) + ' / ' + Math.round(sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.95))]) + ' ms' : '尚无回显']
    ]));
  }

  /* 用 transport 自己的连接按钮，避免两套连接逻辑。 */
  function click(id) { const el = $(id); if (el) el.click(); }

  function bind() {
    $('stStart').onclick = start;
    $('stStop').onclick = () => stop('手动停止');
    $('stClear').onclick = () => { reset(); setBadge('未开始', 'is-offline'); $('stState').textContent = '已清空。连上臂带后点“开始测试”。'; render(); renderLog(); };
    $('stGotoDevice').onclick = () => page('device');
    $('stPing').onclick = async () => {
      if (transportName === '未连接') return toast('先连接设备');
      st.pings = { sent: 0, got: 0, rtt: [] };
      const epoch = connectionEpoch;
      const result = st.pings;
      $('stPing').disabled = true;
      try {
        for (let i = 0; i < 20 && epoch === connectionEpoch && st.pings === result && transportName !== '未连接'; i++) {
          const id = String(++pingCounter);
          pendingPings.set(id, performance.now());
          result.sent++;
          try { await send('PING ' + id + '\n'); }
          catch (e) { pendingPings.delete(id); note('PING 失败', e.message); }
          await new Promise(resolve => setTimeout(resolve, 250));
        }
        await new Promise(resolve => setTimeout(resolve, 2000));
        if (st.pings === result) note('PING 完成', '发送 ' + result.sent + ' 次，收到有效回显 ' + result.got + ' 次');
      } finally {
        pendingPings.clear();
        $('stPing').disabled = false;
      }
      render();
    };
    $('stExport').onclick = async () => {
      const report = st.ended || (st.arrivals ? finish('未结束，导出当前快照') : null);
      if (!report) return toast('先运行一次测试');
      const name = 'SmartMuscle-link-test-' + report.at.replace(/[:.]/g, '-') + '.json';
      const text = JSON.stringify(report, null, 2);
      await SmartStorage.download(report, name).catch(() => saveFile(name, text));
      toast('测试报告已导出');
    };
    $('stPingNote').onclick = () => toast('PING/PONG 只验证写入与回显通道；没有回显不代表数据没到，先在“设备与标定”页看原始日志。');
    for (const id of ['stDuration', 'stExpectedMs', 'stFormat']) if ($(id)) $(id).onchange = () => { if (!st.running) render(); };
  }

  function init() {
    reset();
    bind();
    render();
    renderLog();
    renderLinkInfo();
    setInterval(() => { if (!$('stability')?.classList.contains('hidden')) { renderLinkInfo(); if (!st.running) render(); } }, 1000);
  }
  return { init, start, stop, status: () => st, finish };
})();

Stability.init();
