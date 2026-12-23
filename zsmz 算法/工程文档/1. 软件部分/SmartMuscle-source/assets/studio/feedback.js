'use strict';
/* 按钮反馈层：给“点了但没有可见变化”的按钮补一条即时提示。
   只加提示，不改变原有逻辑；硬件类按钮在没连接时给出明确原因。 */
(function () {
  const tip = (id, fn) => {
    const el = document.getElementById(id);
    if (el) el.addEventListener('click', () => { try { fn(); } catch (e) { } }, true);
  };

  // 设备与链路
  tip('bleScan', () => {
    if (window.MobileHost) return toast('正在扫描附近设备…');
    if (!navigator.bluetooth) return toast('这个浏览器不支持蓝牙：电脑请用 USB 串口或 Wi-Fi 网关');
    toast('正在请求蓝牙设备…');
  });
  tip('bleConnect', () => {
    const sel = document.getElementById('bleDevices');
    if (!sel || !sel.value) return toast('先点“扫描”并选中一个设备');
    toast('正在连接…');
  });
  tip('disconnect', () => toast('已请求断开连接'));
  tip('pingTest', () => toast('开始 60 秒 PING 测试，需固件支持回显'));
  tip('stopPing', () => toast('已停止 PING 测试'));
  tip('applyConfig', () => toast('正在校验配置…'));

  // 档案与记录
  tip('savePerson', () => toast('正在保存档案…'));
  tip('saveProfile', () => toast('正在保存本场档案信息…'));
  tip('refreshHistory', () => toast('正在刷新本机归档…'));

  // 数据与存储
  tip('diskChange', () => toast('正在打开系统文件夹选择框…'));
  tip('diskRefresh', () => toast('正在刷新磁盘清单…'));
  tip('diskSaveCurrent', () => toast('正在写入电脑…'));
  tip('diskBackupAll', () => toast('正在打包备份…'));
})();
