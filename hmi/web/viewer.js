// 外层管理待应用的车型配置与模拟面板，原厂页面每次只读取一份已应用的配置
(() => {
  const byId = id => document.getElementById(id);
  let frame = byId('mmi');
  const stage = byId('stage');
  const menu = byId('configuration');
  const panel = byId('panel');
  const profile = window.mib3Profiles;
  const modes = { full: '全功能预览', model: '车型模式', custom: '自定义' };
  const models = new Map([[profile.initial.id, profile.initial]]);
  const panes = document.querySelectorAll('[data-pane]');
  const narrow = matchMedia('(max-width: 960px)');
  let draft = profile.preset();
  let loadingTimer;
  let activePane = null;
  const garage = window.createGarage({
    models,
    readDraft: () => structuredClone(draft),
    isDirty: () => !byId('apply').disabled,
    activate(entry) {
      draft = structuredClone(entry.config);
      launch(entry);
    }
  });

  function showPane(name) {
    activePane = name;
    panel.hidden = !name;
    byId('backdrop').hidden = !name || !narrow.matches;
    for (const button of panes) {
      const selected = button.dataset.pane === name;
      button.setAttribute('aria-pressed', selected);
      byId(button.dataset.pane).hidden = !selected;
      if (selected) byId('panel-title').textContent = button.textContent.trim();
    }
  }
  for (const button of panes) {
    const name = button.dataset.pane;
    button.addEventListener('click', () => showPane(name === activePane ? null : name));
  }
  function dismiss() {
    if (!activePane) return;
    document.querySelector(`[data-pane="${activePane}"]`).focus();
    showPane(null);
  }
  byId('close').addEventListener('click', dismiss);
  byId('backdrop').addEventListener('click', dismiss);
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !document.fullscreenElement && !byId('garage-dialog').open) dismiss();
  });
  narrow.addEventListener('change', () => showPane(narrow.matches ? null : 'configuration'));
  showPane(narrow.matches ? null : 'configuration');

  // 只缩放原厂画布，不重排组件；浏览器会同步换算触控坐标
  new ResizeObserver(() => {
    const scale = Math.min(stage.clientWidth / frame.width, stage.clientHeight / frame.height);
    frame.style.setProperty('--scale', scale);
  }).observe(stage);
  byId('fullscreen').hidden = !document.fullscreenEnabled;
  byId('fullscreen').addEventListener('click', async () => {
    try {
      await stage.requestFullscreen();
    } catch {
      byId('running').textContent = '浏览器未允许全屏';
    }
  });

  const switches = new Map();
  for (const [key, caption] of Object.entries(profile.features)) {
    const label = document.createElement('label');
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.name = key;
    const text = document.createElement('span');
    text.textContent = caption;
    label.append(input, text);
    byId('equipment').append(label);
    switches.set(key, input);
  }

  function describeApplied() {
    const config = window.mib3Config;
    byId('active-profile').textContent = profile.label(models.get(config.model));
    byId('active-mode').textContent = modes[config.mode];
  }

  function redraw() {
    const { mode, model, region, steering, power, equipment } = draft;
    const custom = mode === 'custom';
    menu.elements.mode.value = mode;
    byId('model').value = model;
    byId('region').value = region;
    byId('steering').value = steering;
    byId('power').value = power;
    byId('power').disabled = mode === 'model';
    byId('monitor').disabled = mode === 'model';
    byId('monitor').value = equipment.rs ? 'rs' : equipment.monitor ? 'monitor' : 'off';
    byId('monitor').querySelector('[value="off"]').disabled = !custom;
    byId('mode-hint').textContent = {
      full: '开启可组合的装备，可切换动力和监视器查看互斥菜单',
      model: '按车型分组模拟装备，紧凑车型精简配置，高阶车型增加座椅舒适功能和悬架，仅供演示',
      custom: '从当前配置开始调整装备，应用后生效'
    }[mode];
    byId('power-hint').textContent = {
      ice: '燃油模式支持节能辅助',
      phev: '插电混动在 e-tron 页面显示节能选项',
      ev: '纯电模式支持充电与节能辅助'
    }[power];
    byId('equipment-panel').hidden = !custom;
    for (const [key, input] of switches) {
      input.checked = equipment[key];
      input.disabled = (key === 'efficiency' && power === 'phev') || (key === 'etron' && power === 'ice');
    }
    switches.get('etron').nextElementSibling.textContent = power === 'ev' ? '充电' : 'e-tron';
    byId('apply').disabled = byId('model').disabled || JSON.stringify(draft) === JSON.stringify(window.mib3Config);
  }

  menu.addEventListener('change', event => {
    const field = event.target;
    if (field.name === 'mode' || field.id === 'model') {
      const mode = menu.elements.mode.value;
      const model = models.get(Number(byId('model').value));
      if (mode === 'custom') {
        draft.mode = mode;
        draft.model = model.id;
      } else {
        const next = profile.preset(model, mode);
        next.region = draft.region;
        next.steering = draft.steering;
        draft = next;
      }
    } else if (field.id === 'power') {
      profile.setPower(draft, field.value);
    } else if (field.id === 'monitor') {
      profile.setMonitor(draft, field.value);
    } else if (field.id === 'region' || field.id === 'steering') {
      draft[field.id] = field.value;
    } else if (switches.has(field.name)) {
      draft.equipment[field.name] = field.checked;
      if (field.name === 'parking' && !field.checked) draft.equipment.camera = false;
      if (field.name === 'camera' && field.checked) draft.equipment.parking = true;
    }
    redraw();
  });

  window.addEventListener('message', event => {
    if (event.origin !== location.origin || event.source !== frame.contentWindow) return;
    if (event.data?.type === 'mib3-preferences') {
      garage.update('mmi', event.data.patch);
      return;
    }
    if (event.data?.type !== 'mib3-catalog' || !Array.isArray(event.data.models)) return;
    const items = event.data.models;
    if (!items.some(item => item.id === profile.initial.id)) return;
    const options = [];
    for (const item of items) {
      models.set(item.id, item);
      const label = profile.label(item);
      options.push(new Option(`${label} · ${item.id}`, item.id));
    }
    options.sort((a, b) => a.text.localeCompare(b.text, 'zh-CN', { numeric: true }));
    byId('model').replaceChildren(...options);
    byId('model').disabled = false;
    const saved = garage.connect();
    if (saved) {
      draft = structuredClone(saved.config);
      launch(saved);
      return;
    }
    describeApplied();
    redraw();
  });

  // 此版固件会提前创建主屏图块，只有 startupComplete$ 发出后才挂载状态栏组件
  const aed = byId('aed-open');
  aed.addEventListener('click', () => {
    if (activePane) dismiss();
    frame.contentWindow.openAed?.();
  });
  const observer = new MutationObserver(checkHome);
  function checkHome() {
    const page = frame.contentDocument;
    if (!page?.querySelector('au3-statusbar-closed') || !page.querySelector('au3-tile-grid au3-home-screen-tile')) return;
    observer.disconnect();
    clearTimeout(loadingTimer);
    byId('loading').hidden = true;
    byId('running').textContent = '离线运行';
    byId('running').className = 'ready';
    aed.disabled = false;
    if (new URLSearchParams(location.search).get('aed') === '1') frame.contentWindow.openAed?.();
  }
  const note = byId('offline-note');
  function showNote(message) {
    if (note.textContent === message) return;
    note.textContent = message;
    note.hidden = !message;
  }

  // Angular 通过历史记录切换视图，不一定触发 hashchange，以实际挂载的页面为准
  function watchOfflineState(page) {
    const failures = new Map();
    let favoriteAttempt = false;
    function update() {
      if (page !== frame.contentDocument) return;
      for (const element of failures.keys()) {
        if (!element.isConnected) failures.delete(element);
      }
      const assets = [...new Set(failures.values())];
      if (assets.length) {
        showNote('当前车型的驾驶模式' + assets.join('和') + '未能载入');
      } else if (page.getElementById('Screen:ASI_INIT_PHONE_APPS')) {
        showNote('手机接口未接入，离线模拟无法读取设备和授权状态');
      } else if (favoriteAttempt && page.getElementById('Screen:HOME')) {
        showNote('收藏需要外部 Asterix 单元，当前仅运行 MMI 界面');
      } else {
        favoriteAttempt = false;
        showNote('');
      }
    }
    // 收藏的原厂路由在缺少 Asterix 时返回主屏，不拦截原厂点击
    page.addEventListener('click', event => {
      favoriteAttempt = Boolean(event.target.closest('au3-home-screen-tile#Favorites'));
      update();
    }, true);
    page.addEventListener('error', event => {
      const item = event.target;
      const src = item.currentSrc || item.src;
      if (!src || !item.closest('au3-drive-select')) return;
      if (!new URL(src, page.baseURI).pathname.startsWith('/decorators/W642_Driveselect/')) return;
      // 原厂失败处理会换成默认车型，预览需保留选中车款和原始加载失败
      event.stopPropagation();
      failures.set(item, item.tagName === 'IMG' ? '车图' : '动画');
      update();
    }, true);
    function loaded(event) {
      if (failures.delete(event.target)) update();
    }
    page.addEventListener('load', loaded, true);
    page.addEventListener('loadeddata', loaded, true);
    const changes = new MutationObserver(update);
    changes.observe(page, { childList: true, subtree: true });
    page.defaultView.addEventListener('pagehide', () => changes.disconnect(), { once: true });
    update();
  }

  function frameLoaded(event) {
    if (event.currentTarget !== frame) return;
    const page = frame.contentDocument;
    if (!page) return;
    watchOfflineState(page);
    observer.observe(page, { childList: true, subtree: true });
    checkHome();
  }

  function launch({ config, vehicle, mmi }) {
    showNote('');
    observer.disconnect();
    clearTimeout(loadingTimer);
    aed.disabled = true;
    byId('running').className = '';
    byId('running').textContent = '正在启动';
    byId('loading').hidden = false;
    byId('loading').querySelector('output').textContent = '正在载入 MMI 主屏…';
    byId('retry').hidden = true;
    // 同一 iframe 导航会保留 WindowProxy，替换元素才能区分上一辆车排队中的消息
    const next = frame.cloneNode(false);
    frame.replaceWith(next);
    frame = next;
    frame.addEventListener('load', frameLoaded);
    window.mib3Config = { ...config, equipment: { ...config.equipment } };
    window.mib3Preferences = structuredClone(mmi);
    window.mountSimulation(byId('simulation'), window.mib3Config, vehicle, garage.vehicle);
    describeApplied();
    redraw();
    if (narrow.matches) showPane(null);
    loadingTimer = setTimeout(() => {
      byId('running').textContent = '载入超时';
      byId('loading').querySelector('output').textContent = '主屏未能按时载入，请检查本地服务和固件资源';
      byId('retry').hidden = false;
    }, 20000);
    frame.contentWindow.location.replace('/index.html#/main');
  }
  menu.addEventListener('submit', event => {
    event.preventDefault();
    garage.apply(structuredClone(draft));
  });
  byId('retry').addEventListener('click', () => launch({
    ...garage.current(), config: window.mib3Config
  }));
  byId('defaults').addEventListener('click', () => garage.apply(profile.preset(), true));
  // 首次仅加载已知车型以取得固件目录，通过核验后才启用磁盘档案
  garage.read().then(() => launch({ config: draft, vehicle: {}, mmi: {} }));
})();
