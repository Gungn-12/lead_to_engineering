'use strict';
/* 工作区切换：训练（采集→分析→报告）与研究（数据、算法、评估）分开，
   两边的入口互不干扰；具体某项在哪个区由 nav 上的 data-ws 决定。 */
const SmartWorkspace = (() => {
  const KEY = 'sm-workspace';
  let ws = 'train';
  try { const s = localStorage.getItem(KEY); if (s === 'train' || s === 'research') ws = s; } catch { }
  const TRAIN_PAGES = ['overview', 'people', 'device', 'live', 'analysis', 'personal', 'history', 'data'];
  const RESEARCH_PAGES = ['overview', 'dataset', 'methods', 'stability', 'compare', 'datasets', 'study', 'history', 'data'];

  function allowed(page) { return (ws === 'train' ? TRAIN_PAGES : RESEARCH_PAGES).includes(page); }

  function apply() {
    document.body.dataset.workspace = ws;
    document.querySelectorAll('nav [data-ws]').forEach(el => {
      const need = el.dataset.ws;
      const show = need === 'both' || need === ws;
      el.classList.toggle('hidden', !show);
    });
    const tw = $('wsTrain'), rw = $('wsResearch');
    if (tw && rw) {
      tw.classList.toggle('active', ws === 'train'); rw.classList.toggle('active', ws === 'research');
      tw.setAttribute('aria-selected', String(ws === 'train')); rw.setAttribute('aria-selected', String(ws === 'research'));
    }
    // 当前页不属于该工作区时，回到工作台
    const current = [...document.querySelectorAll('.page')].find(p => !p.classList.contains('hidden'));
    if (current && !allowed(current.id)) page('overview');
    if (typeof SmartMode === 'object') SmartMode.apply();
  }
  function set(next) {
    if (next === ws) return;
    ws = next;
    try { localStorage.setItem(KEY, ws); } catch { }
    apply();
    if (typeof renderHero === 'function') renderHero();
  }
  function init() {
    const tw = $('wsTrain'), rw = $('wsResearch');
    if (tw) tw.onclick = () => set('train');
    if (rw) rw.onclick = () => set('research');
    apply();
  }
  return { get: () => ws, set, apply, init, allowed, TRAIN_PAGES, RESEARCH_PAGES };
})();
SmartWorkspace.init();
