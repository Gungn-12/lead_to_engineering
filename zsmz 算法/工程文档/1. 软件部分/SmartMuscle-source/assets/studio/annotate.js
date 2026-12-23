'use strict';
/* 逐帧标注 + 疲劳终止真值记录。
   逐帧：按约 30fps 步进（33.3ms），把当前设备时刻写成人工标注起止；
   终止：记录"按协议终止/力竭"的时刻与原因，作为以后训练疲劳模型的独立标签。 */
const FRAME_MS = 1000 / 30;

function currentReviewMs() {
  return Number.isFinite(reviewAt) ? reviewAt : (session.cursor || 0);
}
function stepFrame(dir) {
  const next = Math.max(0, Math.min(session.cursor || 0, currentReviewMs() + dir * FRAME_MS));
  reviewAt = next;
  const seek = $('reviewSeek');
  if (seek) { seek.max = Math.ceil(session.cursor || 1); seek.value = next; }
  renderReview();
  const v = $('reviewVideo');
  if (v && $('reviewVideo').src) {
    const offset = Number($('reviewVideoOffset')?.value || 0);
    v.currentTime = Math.max(0, next / 1000 - offset);
  }
}
function markFrame(which) {
  const id = which === 'start' ? 'labelStart' : 'labelEnd';
  const el = $(id);
  if (!el) return;
  el.value = (currentReviewMs() / 1000).toFixed(3);
  toast((which === 'start' ? '起点' : '终点') + '已设为设备 ' + (currentReviewMs() / 1000).toFixed(2) + ' s');
}

function recordTermination() {
  if (session.cursor === null) return toast('先采集或载入信号再记录终止');
  const reason = $('terminationReason')?.value || '按协议终止';
  const t = session.cursor;
  session.event('termination', t, t, '本场终止：' + reason, { reason, rpe: Number($('rpe')?.value) || null });
  render();
  toast('已记录终止时刻（设备 ' + (t / 1000).toFixed(1) + ' s）：' + reason);
}

$('frameBack').onclick = () => stepFrame(-1);
$('frameFwd').onclick = () => stepFrame(1);
$('markFrameStart').onclick = () => markFrame('start');
$('markFrameEnd').onclick = () => markFrame('end');
$('recordTermination').onclick = recordTermination;
window.SmartAnnotate = { stepFrame, markFrame, recordTermination, FRAME_MS };
