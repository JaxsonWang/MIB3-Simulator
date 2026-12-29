// 4420 的原生三页保持原样。在同一个主屏内扩展常用、AED 和最近使用。
window.installAed = function (Grid) {
  const apps = [
    ['微信互联', 354, 286, '离线模式下无法连接微信。'],
    ['新闻', 681, 649, '新闻服务需要联网，当前没有可用内容。'],
    ['天气', 1007, 977, '离线模式下无法更新天气。'],
    ['日历', 1334, 1302, ''],
    ['应用市场', 354, 0, '离线预览不支持下载或安装应用。'],
    ['娱乐', 681, 0, '可在左侧媒体菜单中播放已添加的本地音乐。'],
    ['优选加油', 1007, 0, '查找加油站需要位置和在线服务。'],
    ['智慧停车', 1334, 0, '查找停车位需要位置和在线服务。']
  ];
  const read = key => {
    try {
      const ids = JSON.parse(localStorage.getItem('mmi.aed.' + key));
      if (Array.isArray(ids)) return [...new Set(ids.filter(i => Number.isInteger(i) && apps[i]))];
    } catch { /* 禁用存储时仍可在当前页面操作 */ }
    return [];
  };
  const favorites = read('favorites'), recent = read('recent');
  const save = (key, ids) => {
    try { localStorage.setItem('mmi.aed.' + key, JSON.stringify(ids)); } catch { /* 仅本次有效 */ }
  };
  const el = (tag, cls, text) => {
    const node = document.createElement(tag);
    node.className = cls;
    if (text) node.textContent = text;
    return node;
  };
  function button(text, action, cls = '') {
    const item = el('button', cls, text);
    item.type = 'button';
    item.onclick = action;
    return item;
  }
  function art(i) {
    const icon = el('span', 'aed-art');
    icon.style.setProperty('--art', `${125 - apps[i][1]}px ${i < 4 ? -185 : -433}px`);
    icon.setAttribute('aria-hidden', 'true');
    return icon;
  }
  let grid, home, panel, dots, page, detail, pending = false;
  const original = Grid.prototype.ngOnInit;
  Grid.prototype.ngOnInit = function (...args) {
    const result = original.apply(this, args);
    const node = document.querySelector('au3-home-screen');
    if (node && !node.classList.contains('aed-enabled')) {
      grid = this;
      mount(node);
    }
    return result;
  };
  const updateDots = () => {
    const index = page >= 3 ? page : [...home.querySelectorAll('.view-pager__indicator')].findIndex(x => x.classList.contains('view-pager__indicator--active'));
    [...dots.children].forEach((d, i) => d.setAttribute('aria-current', i === index ? 'page' : 'false'));
  };
  function select(index) {
    if (!home?.isConnected || index < 0 || index > 5) return;
    page = index;
    detail = false;
    panel.replaceChildren();
    panel.hidden = page < 3;
    const base = home.querySelector('au3-tile-grid');
    if (base) base.inert = !panel.hidden;
    if (panel.hidden) {
      grid.moveToPage(index);
    } else {
      const ids = page === 3 ? favorites : page === 5 ? recent : apps.map((_, i) => i);
      if (page !== 4) panel.append(el('div','aed-subtitle', page === 3 ? '常用应用' : '最近使用'));
      const tiles = el('div', 'aed-grid');
      for (const i of ids) {
        const [title, , small] = apps[i];
        const tile = button('', () => show(i), 'aed-tile' + (small ? ' online' : ''));
        tile.setAttribute('aria-label', title);
        const label = el('span', 'aed-title');
        if (small) {
          const icon = el('span','aed-small');
          icon.style.setProperty('--small', `${15 - small}px -335px`);
          label.append(icon);
        }
        label.append(el('span','',title));
        if (!i) label.append(el('sup','','TM'));
        tile.append(art(i), label);
        tiles.append(tile);
      }
      if (ids.length) panel.append(tiles);
      else {
        const empty = el('div','aed-empty',page === 3 ? '打开应用后，选择“加入常用”即可在这里访问。' : '还没有打开过 AED 应用。');
        empty.append(button('查看全部应用', () => select(4)));
        panel.append(empty);
      }
    }
    updateDots();
  }
  function show(i) {
    detail = true;
    if (recent.includes(i)) recent.splice(recent.indexOf(i), 1);
    recent.unshift(i);
    save('recent', recent);
    const body = el('div','aed-detail');
    const header = el('header','');
    const back = button('‹ 返回', () => select(page));
    header.append(back, apps[i][0]);
    const icon = art(i);
    icon.classList.add('preview');
    const message = apps[i][3] || new Intl.DateTimeFormat('zh-CN',{dateStyle:'full'}).format(new Date());
    const star = button(favorites.includes(i) ? '移出常用' : '加入常用', () => {
      const pos = favorites.indexOf(i);
      if (pos === -1) favorites.push(i); else favorites.splice(pos, 1);
      save('favorites', favorites);
      star.textContent = favorites.includes(i) ? '移出常用' : '加入常用';
    });
    body.append(header, icon, el('p','',message), star);
    panel.replaceChildren(body);
    back.focus({preventScroll:true});
  }
  function mount(node) {
    home = node;
    home.classList.add('aed-enabled');
    panel = el('section','');
    panel.id = 'aed-panel';
    panel.hidden = true;
    dots = el('div','');
    dots.id = 'aed-pages';
    ['仪表板','主页','更多应用','常用应用','AED','最近使用'].forEach((name,i) => {
      const dot = button('', () => select(i));
      dot.setAttribute('aria-label',name);
      dots.append(dot);
    });
    home.append(panel,dots);
    page = 1;
    let start, swiped = false;
    home.addEventListener('pointerdown', e => {
      swiped = false;
      start = [e.clientX,e.clientY,page >= 3 ? page : [...dots.children].findIndex(x => x.getAttribute('aria-current') === 'page')];
    }, true);
    home.addEventListener('pointerup', e => {
      if (!start || detail) return;
      const [x,y,from] = start;
      start = null;
      const dx = x - e.clientX;
      if (Math.abs(dx) < 82 || Math.abs(dx) < Math.abs(y - e.clientY)) return;
      if (from >= 3 || (from === 2 && dx > 0)) { swiped = true; select(from + Math.sign(dx)); }
    }, true);
    home.addEventListener('click', e => { if (swiped) { e.stopImmediatePropagation(); swiped = false; } },true);
    const observer = new MutationObserver(() => { if (home === node && page < 3) updateDots(); });
    observer.observe(node.querySelector('au3-tile-grid'), {subtree:true,childList:true,attributes:true,attributeFilter:['class']});
    requestAnimationFrame(() => { if (pending) window.openAed(); else updateDots(); });
  }
  document.addEventListener('pointerdown', e => {
    if (e.target.closest('au3-direct-access-item') && home?.isConnected && page >= 3) select(1);
  },true);
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && home?.isConnected && page >= 3) select(detail ? page : 1);
  });
  window.openAed = () => {
    if (home?.isConnected && location.hash.endsWith('/main/home')) {
      pending = false;
      select(4);
    } else {
      pending = true;
      location.hash = '/main/home';
    }
  };
};
