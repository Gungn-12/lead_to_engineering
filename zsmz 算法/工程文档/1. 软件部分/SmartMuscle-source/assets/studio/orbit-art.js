'use strict';

// An original stippled relief drawn in the displayed canvas's coordinate system.
(() => {
  function mount() {
    const canvas = document.getElementById('orbitArt');
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const clamp = value => Math.max(0, Math.min(1, value));
    const noise = (a, b) => {
      const n = Math.sin(a * 127.1 + b * 311.7) * 43758.5453;
      return n - Math.floor(n);
    };

    let lastWidth = 0, lastHeight = 0, lastDensity = 0;
    function render() {
      const {width, height} = canvas.getBoundingClientRect();
      if (width < 2 || height < 2) return;
      const density = Math.min(window.devicePixelRatio || 1, 3);
      if (width === lastWidth && height === lastHeight && density === lastDensity) return;
      lastWidth = width; lastHeight = height; lastDensity = density;
      canvas.width = Math.round(width * density);
      canvas.height = Math.round(height * density);
      ctx.setTransform(density, 0, 0, density, 0, 0);

      const r = Math.min(width * 0.342, height * 0.77);
      const cx = width * 0.5;
      const cy = r + Math.max(8, (height - r * 1.18) * 0.25);
      const horizon = dx => cy + r * (0.11 + 0.14 * dx * dx);

      // A tilted orbit disappears behind the sphere. The outer carrier trace
      // picks up a short pulse close to its right-hand glint.
      const tilt = -0.29;
      function orbitPoint(theta) {
        const x = r * 1.46 * Math.cos(theta), y = r * 0.38 * Math.sin(theta);
        return [cx + x * Math.cos(tilt) - y * Math.sin(tilt),
          cy + y * Math.cos(tilt) + x * Math.sin(tilt)];
      }
      let lastPoint;
      for (let i = 0; i <= 460; i++) {
        const theta = Math.PI * 2 * i / 460;
        const point = orbitPoint(theta);
        if (lastPoint) {
          const nx = (point[0] - cx) / r, ny = (point[1] - cy) / r;
          if (nx * nx + ny * ny > 1.003) {
            const light = (1 + Math.cos(theta - 0.44)) / 2;
            ctx.beginPath();
            ctx.moveTo(...lastPoint);
            ctx.lineTo(...point);
            ctx.lineWidth = 0.75;
            ctx.strokeStyle = 'rgba(149,189,232,' + (0.065 + 0.38 * light * light) + ')';
            ctx.stroke();
          }
        }
        lastPoint = point;
      }
      const [sx, sy] = orbitPoint(0.5);
      const star = ctx.createRadialGradient(sx, sy, 0, sx, sy, 7);
      star.addColorStop(0, 'rgba(219,238,255,.96)');
      star.addColorStop(0.16, 'rgba(168,210,255,.60)');
      star.addColorStop(1, 'rgba(128,187,255,0)');
      ctx.fillStyle = star;
      ctx.fillRect(sx-7, sy-7, 14, 14);

      for (let i = 0; i < 42; i++) {
        const x = noise(i, 5) * width, y = noise(i, 17) * height * 0.89;
        if (Math.hypot(x - cx, y - cy) < r + 3) continue;
        ctx.fillStyle = 'rgba(186,213,242,' + (0.10 + 0.33 * noise(i, 11)) + ')';
        ctx.fillRect(x, y, 0.65, 0.65);
      }

      // The equal-area latitude bands are rotated before projection. The fine
      // striations and concave patches belong to the surface, not the screen.
      const bands = Math.max(90, Math.round(r * 0.98));
      const azimuth = -0.24, pitch = 0.22, roll = -0.17;
      const ca = Math.cos(azimuth), sa = Math.sin(azimuth);
      const cp = Math.cos(pitch), sp = Math.sin(pitch);
      const cr = Math.cos(roll), sr = Math.sin(roll);
      const relief = [
        [-0.46,-0.47,0.121], [-0.25,-0.66,0.051], [0.16,-0.81,0.061],
        [0.46,-0.43,0.143], [0.25,-0.23,0.056], [-0.58,-0.07,0.047]
      ];
      for (let row = 1; row < bands; row++) {
        const phi = row * Math.PI / bands;
        const side = Math.sin(phi), lat = Math.cos(phi);
        const count = Math.max(4, Math.round(side * bands * 2));
        for (let col = 0; col < count; col++) {
          const theta = (col + (row % 2) * 0.5) * Math.PI * 2 / count;
          const ax = side * Math.cos(theta), az = side * Math.sin(theta);
          const bx = ax * ca + az * sa, bz = az * ca - ax * sa;
          const by = lat * cp - bz * sp, z = lat * sp + bz * cp;
          if (z <= 0) continue;
          const x = bx * cr - by * sr, y = bx * sr + by * cr;
          const py = cy + r * y, edge = horizon(x);
          const fade = clamp((edge - py) / (r * 0.09));
          if (fade <= 0 || py < -2) continue;

          const grain = noise(row, col);
          let light = clamp(0.17 + 0.94 * (-0.65 * x - 0.57 * y + 0.49 * z));
          const cloud = Math.sin(6.1*x + 4.7*y + 1.8*z) + 0.6*Math.sin(8.3*y - 5.7*z);
          light *= 0.82 + 0.17 * cloud;
          for (const [rx, ry, radius] of relief) {
            const dx = (x - rx) / radius, dy = (y - ry) / radius;
            const distance = dx*dx + dy*dy;
            if (distance < 1.45) {
              const bowl = Math.exp(-4.6 * distance);
              const rim = Math.exp(-11 * (Math.sqrt(distance) - 0.77) ** 2);
              light += -0.34 * bowl + (0.12 - 0.16 * dx - 0.08 * dy) * rim;
            }
          }
          const striation = Math.sin(84 * (ax + az * 0.32) + 3 * Math.sin(5 * lat));
          light = clamp(light + striation * 0.042);
          const limb = 1 - z;
          const strength = clamp(0.13 + 0.81 * light + 0.24 * limb ** 6);
          const alpha = clamp((0.22 + 0.74 * strength) * (0.68 + 0.45 * grain) * fade);
          const radius = Math.max(0.38, r / bands * (0.35 + 1.00 * strength + 0.12 * grain));
          const px = cx + r * x + (grain - 0.5) * 0.28;
          ctx.fillStyle = 'rgba(' + Math.round(88 + 117 * strength) + ',' +
            Math.round(131 + 95 * strength) + ',' + Math.round(174 + 77 * strength) + ',' + alpha.toFixed(3) + ')';
          ctx.beginPath();
          ctx.arc(px, py, radius, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }

    render();
    if (typeof ResizeObserver === 'function') {
      new ResizeObserver(render).observe(canvas);
    } else {
      window.addEventListener('resize', render, {passive:true});
    }
    window.addEventListener('pageshow', event => { if (event.persisted) render(); });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount, {once:true});
  else mount();
})();
