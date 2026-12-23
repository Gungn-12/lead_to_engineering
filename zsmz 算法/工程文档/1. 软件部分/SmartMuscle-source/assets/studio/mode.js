'use strict';
/* 使用者模式：同一个 App 面向新手、常规和科研三种人，界面信息量不同但功能不减少。
   引导 = 只留主流程与记录；标准 = 全部功能；研究 = 全部功能 + 高级面板默认展开。 */
const SmartMode = (() => {
  const MODES = {
    guided: { name: '引导模式', desc: '只显示主流程，术语更少，适合第一次使用或受试者自己操作。', advanced: false },
    standard: { name: '标准模式', desc: '主流程 + 记录与备份，进阶工具收进“更多工具”。', advanced: true },
    research: { name: '研究模式', desc: '全部功能，高级面板与扩展特征默认展开。', advanced: true }
  };
  const KEY = 'sm-ui-mode';
  let mode = 'standard';
  try { const saved = localStorage.getItem(KEY); if (MODES[saved]) mode = saved; } catch { }

  function apply() {
    document.body.dataset.mode = mode;
    const conf = MODES[mode];
    // 高级导航：引导模式隐藏，其他模式保留（但默认收起）
    document.querySelectorAll('nav [data-advanced]').forEach(el => { el.classList.toggle('hidden', !conf.advanced); });
    const more = $('navMore');
    if (more && !conf.advanced) more.classList.add('hidden');
    // 研究模式默认展开扩展特征与高级面板
    document.querySelectorAll('.research-only').forEach(el => { el.classList.toggle('hidden', mode !== 'research'); });
    if (mode === 'research') document.querySelectorAll('details.extended-panel').forEach(d => { d.open = true; });
    // 顶部说明
    const tag = $('modeBadge');
    if (tag) { tag.textContent = conf.name; tag.title = conf.desc; }
    const sel = $('modeSelect');
    if (sel && sel.value !== mode) sel.value = mode;
  }
  function set(next) {
    if (!MODES[next] || next === mode) return;
    mode = next;
    try { localStorage.setItem(KEY, mode); } catch { }
    apply();
    if (typeof toast === 'function') toast('已切换到' + MODES[mode].name + '：' + MODES[mode].desc);
    if (typeof renderHero === 'function') renderHero();
  }
  function init() {
    const toggle = $('navMoreToggle');
    if (toggle) toggle.onclick = () => {
      const box = $('navMore');
      if (!box) return;
      const open = box.classList.toggle('hidden');
      toggle.setAttribute('aria-expanded', String(!open));
    };
    const sel = $('modeSelect');
    if (sel) sel.onchange = () => set(sel.value);
    apply();
  }
  return { MODES, get: () => mode, set, apply, init };
})();
SmartMode.init();
