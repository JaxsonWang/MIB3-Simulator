// 常驻 4420 的入口。Android 负责触摸区域，原厂控件负责路由和用户状态
(() => {
  const HOME = 'native-home';
  const tiles = new Map([
    ['native-car', 'Car'], ['native-settings', 'Settings'], ['native-media', 'Media'],
    ['native-phone', 'Phone'], ['native-radio', 'Radio'], ['native-navi', 'Navi'],
    ['native-users', 'Users'], ['native-messaging', 'Messaging'], ['native-help', 'Help']
  ]);
  const status = document.getElementById('running');
  const loading = document.getElementById('loading');
  let page;
  let target = HOME;
  let navigating = false;
  let shade = false;
  let popupOpen = false;
  const popupOwners = new WeakMap();

  // 4420 的 TapDirective 监听成对的指针事件，不响应 element.click()
  function tap(control) {
    const rect = control.getBoundingClientRect();
    const point = {
      pointerId: 1, pointerType: 'touch', isPrimary: true,
      clientX: rect.left + rect.width / 2, clientY: rect.top + rect.height / 2,
      button: 0, bubbles: true, cancelable: true
    };
    for (const type of ['pointerdown', 'pointerup']) {
      control.dispatchEvent(new page.defaultView.PointerEvent(
        type, { ...point, buttons: type === 'pointerdown' ? 1 : 0 }));
    }
  }

  function waitFor(read) {
    const initial = read();
    if (initial) return Promise.resolve(initial);
    return new Promise((resolve, reject) => {
      const changes = new MutationObserver(() => {
        const value = read();
        if (!value) return;
        changes.disconnect();
        clearTimeout(timer);
        resolve(value);
      });
      changes.observe(page.body, { childList: true, subtree: true });
      const timer = setTimeout(() => {
        changes.disconnect();
        reject(new Error('未能进入所选的 4420 页面'));
      }, 10000);
    });
  }

  const shortcut = id => page.querySelector('au3-direct-access-item#' + id);
  const currentApp = () => 'native-' + page.location.hash.split('/')[2];
  function screenReady(id) {
    if (currentApp() !== id || !page.querySelector('au3-screen:not([id="Screen:HOME"])')) return false;
    // 车辆装备初始化时只有标题；用户留在子页面时无需强制跳回车辆首屏
    const car = page.getElementById('Screen:CAR_MAIN');
    return !car || car.querySelector('au3-tile');
  }

  async function enter(id) {
    if (screenReady(id)) return;
    let control = shortcut(id);
    if (!control) {
      if (!page.getElementById('Screen:HOME')) tap(shortcut(HOME));
      control = await waitFor(() => {
        const item = Array.from(page.querySelectorAll('au3-home-screen-tile'))
          .find(tile => tile.id === tiles.get(id));
        return item && item.querySelector('[data-mib3tap]');
      });
      if (target !== id) return;
    }
    tap(control);
    await waitFor(() => screenReady(id));
  }

  // 只允许一个原厂过渡在途，快速换页时跳过已经失效的中间目标
  async function navigate() {
    if (navigating) return;
    navigating = true;
    try {
      while (target !== HOME) {
        const id = target;
        try {
          await enter(id);
        } catch (error) {
          if (target === id) {
            display(HOME);
            console.info('AED:navigation-error');
          }
        }
        if (target === id) {
          loading.hidden = true;
          break;
        }
      }
    } finally {
      navigating = false;
    }
  }

  function closeShade() {
    if (page.querySelector('au3-statusbar.statusbar--open')) tap(page.getElementById('statusbarGrip'));
  }

  // 原厂弹窗在独立的 AUDI_POPUPS 层，切走应用时随所属页面一起挂起
  function syncPopups() {
    let visible = false;
    for (const popup of page.querySelectorAll('.context__popups au3-popup')) {
      if (!popupOwners.has(popup)) popupOwners.set(popup, target);
      const active = popupOwners.get(popup) === target;
      popup.classList.toggle('aed-suspended', !active);
      if (active) visible = true;
    }
    if (popupOpen === visible) return;
    popupOpen = visible;
    document.body.classList.toggle('aed-popup', visible);
    console.info(visible ? 'AED:popup:open' : 'AED:popup:closed');
  }

  function display(id) {
    target = id;
    const desktop = id === HOME;
    document.body.classList.toggle('aed-home', desktop);
    page.body.classList.toggle('aed-home', desktop);
    loading.hidden = true;
    console.info(desktop ? 'AED:home' : 'AED:active:' + id);
    syncPopups();
  }

  function open(id) {
    if (id !== HOME && !tiles.has(id)) return;
    if (shade) closeShade();
    // 从桌面直接点通知唤出的弹窗没有可挂起的前台应用，返回时交给原厂关闭
    if (popupOpen && target === HOME && id === HOME) {
      const close = page.querySelector('au3-popup:not(.aed-suspended) .popup__title--closebutton');
      if (close) tap(close);
    }
    display(id);
    if (id === HOME) return;
    loading.querySelector('output').textContent = '正在打开 MMI 应用…';
    loading.hidden = false;
    navigate();
  }

  // 横幅是状态栏下方的独立兄弟节点，出现时仅暂借它所覆盖的桌面触摸区
  function watchBanner() {
    const main = page.querySelector('.context__main');
    const update = () => {
      const visible = Boolean(main.querySelector('au3-push-notification'));
      if (visible === document.body.classList.contains('aed-banner')) return;
      document.body.classList.toggle('aed-banner', visible);
      console.info(visible ? 'AED:banner:open' : 'AED:banner:closed');
    };
    new MutationObserver(update).observe(main, { childList: true });
    update();
  }

  function watchShade() {
    // 拖拽开始时原厂尚未切换 open 类，遮罩透明度会先跟随手指移动
    const bar = page.querySelector('au3-statusbar');
    const scrim = bar.querySelector('.notification-darkening');
    // 快捷设置由 4420 自己打开目标子页，Android 仅切换内容区的归属
    bar.addEventListener('pointerup', event => {
      const settings = '#SoundQuickSetting, #ConnectionManagerQuickSetting, #NotificationsQuickSetting, au3-clock';
      if (shade && event.target.closest(settings)) display('native-settings');
    }, true);
    const changes = new MutationObserver(() => {
      const visible = bar.classList.contains('statusbar--open') || Number(scrim.style.opacity) > 0;
      if (visible === shade) return;
      shade = visible;
      document.body.classList.toggle('aed-shade', visible);
      console.info(visible ? 'AED:shade:open' : 'AED:shade:closed');
    });
    changes.observe(bar, { attributes: true, attributeFilter: ['class'] });
    changes.observe(scrim, { attributes: true, attributeFilter: ['style'] });
  }

  function boot() {
    if (!status.classList.contains('ready')) return;
    ready.disconnect();
    clearTimeout(deadline);
    page = document.getElementById('mmi').contentDocument;
    const style = page.createElement('style');
    // 原生 MGDA 在 Android 顶层接收触摸，保留 Web 控件和原厂布局占位
    style.textContent = `
      au3-direct-access { visibility: hidden !important; pointer-events: none !important }
      /* WebView 66 会把向导停留在入场动画的暗帧，保留父层居中与原厂尺寸 */
      au3-first-time-wizard au3-popup { transform: none !important }
      au3-popup.aed-suspended { display: none !important }
      body.aed-home .context__main > .app { opacity: 0; pointer-events: none }
      html, body.aed-home, body.aed-home .context__main { background: transparent !important }
    `;
    page.head.append(style);
    watchShade();
    const popups = page.querySelector('.context__popups');
    new MutationObserver(syncPopups).observe(popups, { childList: true, subtree: true });
    page.body.classList.add('aed-home');
    document.body.classList.add('aed-home');
    window.aedOpen = open;
    window.aedCloseShade = closeShade;
    console.info('AED:ready');
    watchBanner();
  }

  const ready = new MutationObserver(boot);
  ready.observe(status, { attributes: true, attributeFilter: ['class'] });
  const deadline = setTimeout(() => {
    ready.disconnect();
    console.info('AED:error');
  }, 20000);
  boot();
})();
