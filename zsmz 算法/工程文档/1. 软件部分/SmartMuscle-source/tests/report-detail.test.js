const test = require('node:test');
const assert = require('node:assert/strict');
const report = require('../assets/studio/report-detail.js');

function hold() {
  const flex = Array.from({length: 9}, (_, i) => ({t_ms: 10000 + i*1000, mm:i/4, segment:0}));
  return {
    source:'device', protocol:{monitorMode:'isometric'}, config:{flexUnit:'mm', flexFs:1},
    raw:{emg:[],imu:[],flex}, reps:[], windows:[], events:[
      {kind:'protocol_phase', phase:'组间休息', t0:10000, t1:12000},
      {kind:'protocol_phase', phase:'等长保持', t0:14000, t1:18000}
    ]
  };
}

test('renders the marked rest duration and calibrated local range for a static task on device time', () => {
  const html = report.html(hold());
  assert.match(html, /组间休息<\/th><td>平均 2 秒/);
  assert.match(html, /等长保持局部形变<\/th><td>峰谷差 1 mm/);
  assert.doesNotMatch(html, /逐次局部形变幅度|NaN|undefined/);
});

test('withholds local displacement for an interruption or a pressure channel', () => {
  const s = hold();
  s.raw.flex.at(-1).segment = 1;
  assert.match(report.html(s), /等长保持局部形变<\/th><td>缺少覆盖整段的连续标定读数/);
  s.config.mechanicalKind = 'fmg';
  const html = report.html(s);
  assert.match(html, /本场记录了 FMG 压力/);
  assert.doesNotMatch(html, /等长保持局部形变/);
});
