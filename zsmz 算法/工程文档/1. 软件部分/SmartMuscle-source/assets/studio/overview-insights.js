'use strict';

(() => {
  const host = document.getElementById('overviewInsights');
  if (!host) return;

  // From the bundled SWIFTIES Sub3_DyEl25, processed with ingestPublic's configuration.
  // Keep only the seven ratings and repetition aggregates for the empty dashboard.
  const example = {
    ratings: [[0, 6], [5, 7], [15, 9], [30, 13], [45, 16], [60, 18], [75, 20]],
    kept: 14, compared: 31, counts: [11, 11, 12], average: 2.2344, dynamic: true
  };
  const valid = value => Number.isFinite(value) && value > 0;

  function currentValues(s) {
    const firstTimes = Object.values(s.raw).filter(rows => rows.length).map(rows => rows[0].t_ms);
    const start = firstTimes.length ? Math.min(...firstTimes) : 0;
    const end = s.cursor ?? start;
    const ratings = s.events
      .filter(e => e.kind === 'rpe' && Number.isInteger(e.rpe) && e.rpe >= 6 && e.rpe <= 20 && e.t0 >= start && e.t0 <= end)
      .sort((a, b) => a.t0 - b.t0)
      .map(e => [(e.t0 - start) / 1000, e.rpe]);
    const dynamic = SmartMonitor.mode(s) === 'dynamic';
    const reps = dynamic ? s.reps : [];
    const counts = [0, 0, 0];
    let duration = 0, measured = 0;
    for (const rep of reps) {
      if (!valid(rep.duration_s) || !Number.isFinite(rep.t1) || rep.t1 < start || rep.t1 > end) continue;
      const third = Math.min(2, Math.floor(3 * (rep.t1 - start) / Math.max(1, end - start)));
      counts[third]++;
      duration += rep.duration_s;
      measured++;
    }
    let kept = 0, compared = 0;
    const reference = reps.slice(0, 3).map(rep => rep.rom_deg);
    if (reference.length === 3 && reference.every(valid)) {
      const limit = reference.sort((a, b) => a - b)[1] * .8;
      for (const rep of reps.slice(3)) {
        if (!valid(rep.rom_deg)) continue;
        compared++;
        if (rep.rom_deg >= limit) kept++;
      }
    }
    return {ratings, counts, kept, compared, average: measured ? duration / measured : 0, dynamic};
  }

  host.innerHTML = `<div class="oi-head"><h2>训练表现</h2><div class="oi-tools"><span class="oi-source"></span><a class="oi-report" href="?demo=training" target="_blank" rel="noopener">查看示例报告</a></div></div>
    <div class="oi-grid">
      <article class="oi-card"><h3>用力感趋势</h3><div class="oi-reading"><strong data-reading="effort"></strong><span>/ 20</span></div>
        <canvas class="oi-line" role="img"></canvas><div class="oi-axis" aria-hidden="true"><span></span><span></span></div><p class="oi-caption" data-note="effort"></p></article>
      <article class="oi-card oi-arc-card"><h3>动作幅度保持率</h3><div class="oi-gauge"><canvas class="oi-arc" aria-hidden="true"></canvas><strong data-reading="amplitude"></strong></div>
        <p class="oi-caption" data-note="amplitude"></p></article>
      <article class="oi-card"><h3>完整动作分布</h3><div class="oi-reading"><strong data-reading="count"></strong><span>次</span></div>
        <div class="oi-columns"></div><p class="oi-caption" data-note="count"></p></article>
    </div>`;

  const get = sel => host.querySelector(sel);
  const text = (sel, value) => { get(sel).textContent = value; };
  const ink = '#18392a', green = '#43a747', lime = '#77dc52', pale = '#e1ecdb';

  function canvasContext(canvas) {
    const width = canvas.clientWidth, height = canvas.clientHeight;
    if (!width || !height) return null;
    const scale = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * scale); canvas.height = Math.round(height * scale);
    const ctx = canvas.getContext('2d');
    ctx.scale(scale, scale);
    return {ctx, width, height};
  }

  function drawRatings(ratings) {
    const canvas = get('.oi-line');
    canvas.setAttribute('aria-label', ratings.length ? '用力感评分从 '+ratings[0][1]+' 到 '+ratings.at(-1)[1]+' 分' : '暂无用力感评分');
    const surface = canvasContext(canvas);
    if (!surface) return;
    const {ctx, width, height} = surface;
    const left = 3, right = width - 3, top = 4, bottom = height - 5;
    ctx.lineWidth = 1; ctx.strokeStyle = pale; ctx.setLineDash([2, 4]);
    for (const y of [top, (top + bottom) / 2, bottom]) {
      ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(right, y); ctx.stroke();
    }
    if (!ratings.length) return;
    ctx.setLineDash([]);
    const first = ratings[0][0], last = ratings.at(-1)[0];
    const pts = ratings.map(([t, v]) => [left + (t - first) / Math.max(.001, last - first) * (right - left), bottom - (v - 6) / 14 * (bottom - top)]);
    ctx.beginPath(); pts.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
    ctx.strokeStyle = green; ctx.lineWidth = 2; ctx.stroke();
    ctx.lineTo(pts.at(-1)[0], bottom); ctx.lineTo(pts[0][0], bottom); ctx.closePath();
    const wash = ctx.createLinearGradient(0, top, 0, bottom);
    wash.addColorStop(0, '#a9e79566'); wash.addColorStop(1, '#a9e79505'); ctx.fillStyle = wash; ctx.fill();
    for (const [x, y] of pts) {
      ctx.beginPath(); ctx.arc(x, y, 2.5, 0, Math.PI * 2); ctx.fillStyle = green; ctx.fill();
    }
  }

  function drawGauge(fraction) {
    const surface = canvasContext(get('.oi-arc'));
    if (!surface) return;
    const {ctx, width, height} = surface;
    const radius = Math.min((width - 14) / 2, height - 10), cx = width / 2, cy = height - 4;
    const bars = 52;
    for (let i = 0; i < bars; i++) {
      const a = Math.PI + i * Math.PI / (bars - 1);
      ctx.beginPath(); ctx.strokeStyle = fraction !== null && i < bars * fraction ? green : pale;
      ctx.lineWidth = 2.6;
      ctx.moveTo(cx + Math.cos(a) * radius, cy + Math.sin(a) * radius);
      ctx.lineTo(cx + Math.cos(a) * (radius - 10), cy + Math.sin(a) * (radius - 10));
      ctx.stroke();
    }
  }

  function drawDots(values) {
    const labels = ['前段', '中段', '后段'];
    const max = Math.max(1, ...values), perDot = Math.max(1, Math.ceil(max / 15));
    const slotCount = 15, colors = [ink, green, lime];
    const columns = get('.oi-columns');
    columns.replaceChildren();
    values.forEach((count, i) => {
      const col = document.createElement('div');
      col.className = 'oi-column';
      const dots = document.createElement('div'); dots.className = 'oi-dots';
      dots.style.setProperty('--point-color', colors[i]); dots.setAttribute('aria-hidden', 'true');
      for (let n = 0; n < slotCount; n++) {
        const dot = document.createElement('i');
        if (n < Math.ceil(count / perDot)) dot.className = 'filled';
        dots.appendChild(dot);
      }
      const caption = document.createElement('span'); caption.textContent = labels[i]+' '+ count;
      col.append(dots, caption); columns.append(col);
    });
  }

  let lastKey = '';
  function render() {
    if (!host.offsetWidth) return;
    const useExample = (session.cursor === null && !recording && transportName === '未连接') || session.source === 'bench' || session.benchEvidence;
    const source = useExample ? '公开训练示例 · SWIFTIES Sub3' : session.source === 'public'
      ? '公开训练记录 · '+(session.protocol.subject || '公开数据') : '本场记录 · '+(session.protocol.subject || '当前训练者');
    const key = [useExample, session.id, source, session.events.length, session.reps.length, session.protocol.monitorMode,
      session.protocol.exercise, session.cursor == null ? null : Math.floor(session.cursor / 1000), host.clientWidth, get('.oi-line').clientWidth].join('|');
    if (key === lastKey) return;
    lastKey = key;
    const d = useExample ? example : currentValues(session);
    const n = d.ratings.length, last = d.ratings.at(-1);
    text('.oi-source', source);
    get('.oi-report').hidden = !useExample;
    text('[data-reading=effort]', n ? last[1] : '—');
    text('[data-note=effort]', n ? n+' 次本人评分 · 末次 Borg 用力感' : '记录本人 Borg 用力感后显示');
    text('.oi-axis span:first-child', n ? Math.round(d.ratings[0][0])+' 秒' : '');
    text('.oi-axis span:last-child', n > 1 ? Math.round(last[0])+' 秒' : '');
    drawRatings(d.ratings);
    const fraction = d.compared ? d.kept / d.compared : null;
    text('[data-reading=amplitude]', fraction === null ? '—' : Math.round(100 * fraction)+'%');
    text('[data-note=amplitude]', !d.dynamic ? '本场任务不评动态重复' : d.compared
      ? d.kept+'/'+d.compared+' 次达到前三次行程中位数的 80%' : '前三次作参考，从第四次开始比较');
    drawGauge(fraction);
    const total = d.counts.reduce((sum, value) => sum + value, 0);
    text('[data-reading=count]', total || (d.dynamic ? '0' : '—'));
    text('[data-note=count]', !d.dynamic ? '本场任务不评动态重复' : total
      ? '按记录时长三等分 · 平均 '+d.average.toFixed(1)+' 秒/次' : '等待 IMU 识别完整动作');
    drawDots(d.counts);
  }

  const previous = renderHome;
  renderHome = function () { previous(); render(); };
  const observer = new ResizeObserver(render);
  observer.observe(host);
  render();
})();
