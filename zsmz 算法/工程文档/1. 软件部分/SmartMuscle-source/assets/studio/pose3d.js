'use strict';
/* 3D 骨架：直接用 MediaPipe 的 worldLandmarks（米制、髋部为原点）画一个可旋转的骨架。
   只做姿态参考，不参与任何疲劳/肌肉结论。 */
const SmartPose3D = (() => {
  const BONES = [[11, 12], [11, 13], [13, 15], [12, 14], [14, 16], [11, 23], [12, 24], [23, 24], [23, 25], [25, 27], [24, 26], [26, 28], [0, 11], [0, 12]];
  let last = null, angle = 0, timer = null;
  const canvas = () => document.getElementById('pose3d');

  function project(p, w, h, rot) {
    const cos = Math.cos(rot), sin = Math.sin(rot);
    const x = p.x * cos - p.z * sin;
    const z = p.x * sin + p.z * cos;
    const depth = 2.6 + z;                 // 摄像机距离，避免除零
    return { x: w / 2 + (x * w * 0.95) / depth, y: h / 2 + (p.y * h * 0.95) / depth, z: depth };
  }

  function draw() {
    const c = canvas();
    if (!c || !last) return;
    const ctx = c.getContext('2d');
    const w = c.width, h = c.height;
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = '#0f3b36';
    ctx.fillRect(0, 0, w, h);
    const pts = last.map(p => project(p, w, h, angle));
    // 先画躯干/腿，再画手臂，减少遮挡错觉
    for (const [a, b] of BONES) {
      const p = pts[a], q = pts[b];
      if (!p || !q) continue;
      ctx.strokeStyle = 'rgba(120,235,205,.85)';
      ctx.lineWidth = a >= 23 || b >= 23 ? 4 : 3;
      ctx.beginPath();
      ctx.moveTo(p.x, p.y);
      ctx.lineTo(q.x, q.y);
      ctx.stroke();
    }
    for (let i = 0; i < pts.length; i += 1) {
      if (![0, 11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28].includes(i)) continue;
      const p = pts[i];
      ctx.fillStyle = i === 0 ? '#ffe0a3' : '#eafaf3';
      ctx.beginPath();
      ctx.arc(p.x, p.y, 3, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.fillStyle = 'rgba(234,250,243,.7)';
    ctx.font = '11px sans-serif';
    ctx.fillText('3D 世界坐标 · 仅姿态参考', 8, h - 8);
  }

  function update(result) {
    const wl = result && result.worldLandmarks && result.worldLandmarks[0];
    if (!wl || !wl.length) return;
    last = wl.map(p => ({ x: p.x, y: p.y, z: p.z || 0 }));
    draw();
  }

  function start() {
    if (timer) return;
    timer = setInterval(() => { angle += 0.012; draw(); }, 80);
  }
  function stop() { clearInterval(timer); timer = null; }

  function init() {
    const box = document.getElementById('pose3dWrap');
    if (box && !box.classList.contains('hidden')) start();
  }
  window.addEventListener('DOMContentLoaded', init);
  return { update, draw, start, stop, init };
})();
window.SmartPose3D = SmartPose3D;
if (typeof globalThis !== 'undefined' && globalThis !== window) globalThis.SmartPose3D = SmartPose3D;
