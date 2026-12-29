// 为 4420 中控提供本机媒体源和未接入的外设状态，保持原厂页面与路由
(window.webpackJsonp = window.webpackJsonp || []).push([[], {
  localSources(module, exports, load) {
    const Subject = load('C05f').a;
    const of = load('ROBh').a;

    function localStream(Type, name, value) {
      Object.defineProperty(Type.prototype, name, {
        configurable: true,
        set() {
          Object.defineProperty(this, name, { value: new Subject(value), writable: true });
        }
      });
    }

    // 本机独立的空设备列表，查询不使用主机蓝牙、联系人或真实账户
    localStream(load('YEFf').c, 'initialized$', true);
    const messaging = load('AGsL').a;
    localStream(messaging, 'accounts$', []);
    localStream(messaging, 'initialized$', true);
    const Bluetooth = load('J7Kz').a;
    const node = {
      id: 'offline', type: load('vSuY').f.CLASSIC, name: 'MMI Simulator',
      isActive: true, isAudioPlayerActive: true, isVisible: false, isInquiryActive: false
    };
    localStream(Bluetooth, 'nodes$', [node]);
    localStream(Bluetooth, 'devices$', []);
    localStream(Bluetooth, 'allPairings$', []);
    localStream(Bluetooth, 'connectedDevices$', []);
    localStream(Bluetooth, 'initialized$', true);
    Bluetooth.prototype.searchForDevices = function () {
      this.nodes$.next([{ ...node, isInquiryActive: true }]);
      this.nodes$.next([node]);
      return Promise.resolve();
    };
    load('Oguw').a.prototype.retrieveClampSStateOn = () => of(true);

    // 更新包不包含可用的导航数据库，由应用自行显示缺失原因
    load('I/e0').a.prototype.subscribeToAppstatesUpdates = function () {
      this.state$$.next(load('ndMh').a.DbNotAvailable);
    };

    const types = load('8PGJ');
    const entertainment = load('Y0IF').a.prototype;
    const Source = load('HzcT').a;
    const map = load('YtkY').a;
    const usb = new Source({
      name: 'USB', id: 'usb', uri: '/offline/media/usb', type: types.g.USB,
      relatedGroupType: types.c.MEDIA, sourceState: types.f.EMPTY, deviceIndex: 0
    });
    const local = window.installNativeMedia(load, usb, types);
    // 模拟一台未搜到电台的双波段收音机，不向外部请求播放或调谐
    const bands = ['FM', 'AM'].map(name => new Source({
      name, id: name, uri: '/offline/radio/' + name, type: types.g[name],
      relatedGroupType: types.c.TUNER, sourceState: types.f.EMPTY, player: { id: name }
    }));
    const selected = new Subject(bands[0]);
    const active = new Subject({ type: types.c.MEDIA, activeSource: local.value });
    local.subscribe(activeSource => {
      if (active.value.type === types.c.MEDIA) active.next({ type: types.c.MEDIA, activeSource });
    });
    entertainment.setupActiveGroup$ = () => active;
    entertainment._sourcesForGroup$ = type => type === types.c.MEDIA
      ? local.pipe(map(source => [source])) : new Subject(type === types.c.TUNER ? bands : []);
    entertainment._activeSourceForGroup$ = type => {
      if (type === types.c.MEDIA) return local;
      return type === types.c.TUNER ? selected : new Subject(undefined);
    };
    entertainment.sourceForId$ = id => id === usb.id ? local : of(bands.find(source => source.id === id));
    entertainment.activateEntertainmentGroupByType = type => {
      if (type !== types.c.MEDIA && type !== types.c.TUNER) return Promise.resolve();
      const activeSource = type === types.c.TUNER ? selected.value : local.value;
      active.next({ type, activeSource });
      return Promise.resolve();
    };
    entertainment.activateEntertainmentSource = source => {
      if (bands.includes(source)) selected.next(source);
      else if (source !== local.value) return of(false);
      active.next({ type: source.relatedGroupType, activeSource: source });
      return of(true);
    };

    const tuner = load('dQg2').a.prototype;
    const lists = load('UhB2').p;
    const tuners = bands.map(({ name }) => ({ id: name, list: lists[name], stationList: [] }));
    tuner.setupTunerObjectsArray$ = () => new Subject(tuners);
    tuner.setupActiveTuner$ = () => selected.pipe(map(band => tuners.find(item => item.id === band.id)));
    tuner.setupActiveStation$ = () => new Subject(undefined);
    tuner.createStationList$ = requests => requests.pipe(map(request => ({
      request, data: [], paging: { startIndex: request.offset, total: 0 }
    })));
  }
}, [['localSources', 82, 28, 113]]]);

// 帮助页面由主屏之外的 MCP 合成层显示，此处只承接本机两类帮助弹窗
(window.webpackJsonp = window.webpackJsonp || []).push([[], {
  localHelp(module, exports, load) {
    const Subject = load('C05f').a;
    const combine = load('HM3f').b;
    const map = load('YtkY').a;
    const startWith = load('jIqt').a;
    const manager = load('sg2e').a.prototype;
    const ids = load('Yi6/').Tb;
    const names = [ids.POPUP_FTW, ids.POPUP_SCREENLAYER_SHOW];
    const entries = new Map(names.map(name => [name, new Subject({
      name, requested: false, active: false, visible: false
    })]));

    const getPopup = manager.getPopup;
    manager.getPopup = function (name, display) {
      return entries.get(name) || getPopup.call(this, name, display);
    };
    const getPopups = manager.getPopups;
    manager.getPopups = function (display, filter = {}) {
      const other = getPopups.call(this, display, filter).pipe(startWith([]));
      return combine(other, ...entries.values()).pipe(map(([list, ...local]) => {
        const matches = local.filter(item => item.display === display &&
          Object.entries(filter).every(([key, value]) => item[key] === value));
        return list.concat(matches);
      }));
    };
    const update = manager.updatePopupState;
    manager.updatePopupState = function (display, name, patch) {
      const stream = entries.get(name);
      if (!stream) return update.call(this, display, name, patch);
      const item = { ...stream.value, ...patch, display };
      if ('requested' in patch) {
        item.active = item.requested;
        item.visible = item.requested;
      }
      stream.next(item);
      return load('ROBh').a(item);
    };
    // 原厂图层在主屏下方，浏览器合成时不再写入车机的显示和输入区域
    const visibility = manager.setVisibility;
    manager.setVisibility = function (display, hmi, terminal, name, visible, ...args) {
      if (entries.has(name)) return Promise.resolve(entries.get(name).value);
      return visibility.call(this, display, hmi, terminal, name, visible, ...args);
    };
    const style = document.createElement('style');
    style.textContent = `
      au3-main #SCREENLAYER_SHOW, au3-main #FTW {
        position: fixed;
        top: 50%;
        left: 50%;
        transform: translate(-50%, -50%);
        z-index: 100;
        background: #000;
        box-shadow: 0 0 0 100vmax #000b;
      }`;
    document.head.append(style);
  }
}, [['localHelp', 82, 28, 113]]]);
