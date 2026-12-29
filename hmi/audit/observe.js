// 只读测量当前页面，原厂保留了不可见的相邻分页，不能直接使用 body.innerText
frame => {
  const doc = frame.contentDocument;
  const bounds = frame.getBoundingClientRect();
  const width = frame.contentWindow.innerWidth;
  const height = frame.contentWindow.innerHeight;
  const scale = (x, y) => [bounds.left + bounds.width * x / width, bounds.top + bounds.height * y / height];
  const point = el => {
    if (!el || !el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return null;
    const rect = el.getBoundingClientRect();
    const x = rect.x + rect.width / 2, y = rect.y + rect.height / 2;
    if (!rect.width || !rect.height || !el.contains(doc.elementFromPoint(x, y))) return null;
    const xy = scale(x, y);
    return document.elementFromPoint(...xy) === frame ? xy : null;
  };
  const url = doc.location.hash.split('?')[0];
  const home = point(doc.querySelector('au3-direct-access-item#native-home'));
  // 帮助在原厂合成层显示，弹窗打开后下层页面依旧存在且 hash 不变
  const popup = [...doc.querySelectorAll('#SCREENLAYER_SHOW au3-popup, #FTW au3-popup')]
    .reverse().find(el => point(el));
  const screen = popup || [...doc.querySelectorAll('au3-screen')].reverse().find(el => el.getClientRects().length);
  const notice = document.getElementById('offline-note');
  const note = notice?.checkVisibility({ opacityProperty: true, visibilityProperty: true })
    ? notice.innerText.trim().slice(0, 240) : '';
  const result = { url, home, note, title: '', text: '', entries: [], lists: [], status: 'blank' };
  const grip = point(doc.getElementById('statusbarGrip'));
  // 快捷设置覆盖在当前页面上，路由不变，切勿把下方的图块当成当前入口
  if (!popup && doc.querySelector('au3-statusbar.statusbar--open')) {
    result.screen = 'statusbar';
    result.title = '快捷设置';
    result.back = grip;
    for (const [id, label] of [
      ['SoundQuickSetting', '声音'], ['ConnectionManagerQuickSetting', '连接管理'],
      ['NotificationsQuickSetting', '通知']
    ]) {
      const xy = point(doc.getElementById(id));
      if (xy) result.entries.push({ label, xy, disabled: false });
    }
    result.text = result.entries.map(item => item.label).join('\n');
    if (result.entries.length) result.status = 'ok';
    return result;
  }
  if (!screen) {
    if (/Loading|初始化|加载中/i.test(doc.body?.innerText)) result.status = 'loading';
    return result;
  }
  result.screen = screen.id;
  if (screen.id === 'Screen:HOME' && grip) result.entries.push({ label: '快捷设置', xy: grip, disabled: false });
  const title = screen.querySelector('au3-title-line');
  result.title = title?.innerText.trim().split('\n').pop() || (screen.id === 'Screen:HOME' ? '主屏' : '');
  result.back = point(screen.querySelector('au3-title-line-item[icon*="Backbutton" i]'));
  if (popup) {
    result.title ||= popup.innerText.trim().split('\n')[0];
    // 停在向导欢迎页，不执行下一步或任何账户、权限和设置操作
    result.back = point(popup.querySelector('#ftwSkip,au3-title-line-item[icon*="close" i]'));
  }
  const grid = screen.querySelector('au3-tile-grid');
  if (point(grid)) {
    const pages = [...grid.querySelectorAll('.view-pager__indicator')];
    const index = pages.findIndex(item => item.classList.contains('view-pager__indicator--active'));
    // 首屏最左侧是仪表摘要，不属于应用图块页
    const first = screen.id === 'Screen:HOME' ? 1 : 0;
    if (index >= 0 && pages.length > first) {
      const r = grid.getBoundingClientRect(), y = r.top + r.height / 2;
      result.grid = { index, first, last: pages.length - 1,
        left: scale(r.left + r.width * 0.18, y), right: scale(r.left + r.width * 0.82, y) };
    }
  }
  // 只选择普通导航控件，不把开关、滑块、单选项或任意有触摸监听的元素当成链接
  const routes = 'au3-home-screen-tile,au3-tile,au3-list-route-item:is([data-mib3tap],.state-disabled),' +
    '#ProfileList .edit-icon-container,#Profiles .edit-icon,au3-button#VirtualCockpitConfigure';
  for (const el of screen.querySelectorAll(routes)) {
    if (screen.id === 'Screen:SCREEN_SAVER_MAIN' && el.matches('au3-tile')) continue;
    const xy = point(el);
    if (!xy) continue;
    const lines = el.innerText.trim().split('\n');
    const label = el.matches('.edit-icon-container,.edit-icon') ? '个性化' :
      el.matches('au3-list-route-item') ? lines[0] : lines.join(' ');
    if (label) result.entries.push({ label, xy, disabled: !!el.closest('.state-disabled,[aria-disabled=true]') });
  }
  for (const list of screen.querySelectorAll('au3-list > .list')) {
    const xy = point(list);
    if (!xy || list.scrollHeight - list.clientHeight < 3) continue;
    if (!list.querySelector(routes) && !list.querySelector('.dynamic-list__visible-items > *')) continue;
    result.lists.push({ xy, top: Math.round(list.scrollTop), size: list.clientHeight,
      max: list.scrollHeight - list.clientHeight });
  }
  const parts = [];
  const walker = doc.createTreeWalker(screen, NodeFilter.SHOW_TEXT);
  const range = doc.createRange();
  for (let node = walker.nextNode(); node && parts.length < 128; node = walker.nextNode()) {
    const label = node.textContent.trim();
    if (!label || title?.contains(node)) continue;
    const el = node.parentElement;
    if (!el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
    range.selectNodeContents(node);
    const r = range.getBoundingClientRect();
    const x = r.x + r.width / 2, y = r.y + r.height / 2;
    const clip = el.closest('au3-view-pager,au3-list');
    if (!(x > 0 && x < width && y > 0 && y < height)) continue;
    if (clip) {
      const c = clip.getBoundingClientRect();
      if (x < c.left || x > c.right || y < c.top || y > c.bottom) continue;
    }
    parts.push(label.slice(0, 180));
  }
  if (popup && parts[0] === result.title) parts.shift();
  const body = parts.join('\n');
  result.text = [result.title, body].filter(Boolean).join('\n');
  if (screen.id === 'Screen:SETUP_LANGUAGE' && !screen.querySelector('.language-list')?.innerText.trim()) {
    // 只有底部“应用”按钮时，语言列表仍为空
    result.status = 'blank';
  } else if (/正在初始化|请稍候|正在加载|载入中|Loading\.*/i.test(body)) result.status = 'loading';
  else if (/加载失败|发生错误|出错了|系统错误/.test(body)) result.status = 'error';
  else if (/不可用|未连接|未接入|无法使用|未安装|未插入|尚未连接|没有可用|没有连接|没有设备连接|无可用的|未发现设备/.test(body)) result.status = 'unavailable';
  else if (body || result.entries.length || [...screen.querySelectorAll('canvas,video,au3-slider,img')].some(el => {
    if (el.closest('au3-title-line') || el.offsetWidth < 100) return false;
    if (el.matches('img') && !el.naturalWidth) return false;
    // 音量分布页的整幅座椅图由同尺寸的拖动层接收触摸，命中测试应在该控件内完成
    return point(el.closest('au3-balance-fader') || el);
  })) result.status = 'ok';
  return result;
}
