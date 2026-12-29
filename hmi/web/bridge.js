// 后端已核对奥迪 GUI 39.20-232800，下面的模块编号和启动顺序仅适用于该构建

// 按原厂启动顺序等到 main、runtime 和 vendor 可用，在 Angular 创建服务前注册本机数据源
const chunks = window.webpackJsonp = window.webpackJsonp || [];
chunks.push([[], {
  local4420(module, exports, load) {
    const of = load('ROBh').a;
    const catalog = load('0tYa');
    const types = load('tW7o');
    const BehaviorSubject = load('C05f').a;
    const map = load('YtkY').a;
    const distinct = load('Ohay').a;
    const config = parent.mib3Config;
    const state = new BehaviorSubject({ ...parent.mib3State });
    const equipment = config.equipment;
    const signal = key => state.pipe(map(data => data[key]), distinct());
    function change(patch) {
      // 只接收外层按联动规则计算后的值，避免先显示被拒绝的状态
      parent.postMessage({ type: 'mib3-change', patch }, location.origin);
    }
    window.addEventListener('message', event => {
      if (event.source !== parent || event.origin !== location.origin) return;
      if (event.data?.type === 'mib3-state') state.next(event.data.state);
    });

    // 只向控制面板传递固件自身列出的构型，不预置其他版本的车型清单
    const variants = load('Kq23');
    const models = new Map();
    for (const entry of variants.d) {
      if (entry.id === variants.c.DEFAULT || models.has(entry.id)) continue;
      const drive = entry.carTypeOfDrivetrain;
      models.set(entry.id, {
        id: entry.id,
        name: variants.c[entry.id],
        rs: Boolean(entry.vehicleTypePowerStage2),
        power: drive === types.f.BEV ? 'ev' : drive === types.f.PHEV ? 'phev' : 'ice'
      });
    }
    parent.postMessage({ type: 'mib3-catalog', models: [...models.values()] }, location.origin);
    const model = variants.d.find(entry => entry.id === Number(config.model));
    if (!model) throw new Error('所选车型不在当前固件的车型表中');
    const vehicle = {
      ...model,
      carTypeOfDrivetrain: { ice: types.f.Konventionell, ev: types.f.BEV, phev: types.f.PHEV }[config.power]
    };

    // 服务在构造时创建订阅流，首次赋值时将指定流绑定到本地值
    function provide(Type, field, value) {
      Object.defineProperty(Type.prototype, field, {
        configurable: true,
        set() {
          Object.defineProperty(this, field, { value: of(value), writable: true });
        }
      });
    }

    const Config = load('bou3').a;
    const init = Config.prototype.initSystemConfigLoaded$;
    Config.prototype.initSystemConfigLoaded$ = function () {
      const system = {
        ...this.currentConfig$$.getValue(),
        ...vehicle,
        region: types.k[{ DE: 'EU', US: 'NAR' }[config.region] || config.region],
        saleCountry: config.region,
        name: 'Config'
      };
      return init.call(this, of(system));
    };
    const wheel = load('WR6Q').a;
    provide(Config, 'steeringWheelPosition$', config.steering === 'right' ? wheel.Right : wheel.Left);

    const Language = load('rKuh').c;
    Language.prototype.subscribeToGuiComponent = function () {
      this.guiLanguageComponent$$.next({ currentLanguage: 'zh_CN', requestedLanguage: 'zh_CN' });
    };

    // 没有车上用户的历史状态，选择第一页并让应用自行提供其余默认值
    const Persistence = load('snOA').a;
    Persistence.prototype.getEntry$ = function (context, key, fallback = null) {
      if (key === 'ConfigVisibility') return of({ valueContainer: [], version: '3' });
      const valueContainer = key === 'last-mode-homescreen' ? 'first-grid-page' : fallback;
      return of({ valueContainer, version: 0 });
    };

    // 仅供主屏初始化，不代表真实车辆组件、点火状态或服务可用性
    provide(load('IIJH').a, 'systemComponentsAvailable$', true);
    load('Oguw').a.prototype.retrieveClamp15StateOn = () => signal('ignition');
    const Applications = load('1kXr').a;
    provide(Applications, 'homescreenApps$', catalog.d.map(item => item.app).filter(Boolean));
    provide(Applications, 'directAccessApps$', catalog.c.map(item => item.app).filter(Boolean));

    // 切换动力类型只改变数据源，插图与动画仍匹配用户明确选择的车身
    const CarVariants = load('pZ7a').a;
    CarVariants.prototype.init = function () {
      this.config$$.next(vehicle);
      this.currentVariant = vehicle;
      this.currentSegment = vehicle.carClass;
      this.currentDerivateName = model.id;
    };

    const services = { load, of, BehaviorSubject, config, signal, change, map };
    window.installVehicle(services);
    window.installCabin(services);
    window.installMaintenance(services);

    // 只向驾驶模式服务提供本地档位，菜单可见性与显示名称仍由界面计算
    const DriveSelect = load('FoAh').a;
    const modes = load('orAb').e;
    const Profile = load('jsdh').e;
    const driveModes = { 舒适: modes.Comfort, 自动: modes.AutoNormal, 动态: modes.DynamicSport, 个性化: modes.Individual };
    const profiles = equipment.drive ? Object.entries(driveModes).map(([label, name]) => ({
      label, name, id: name, uri: '/offline/profiles/' + name
    })) : [];
    const settings = signal('driveMode').pipe(map(label => ({
      name: 'generalSetting',
      profileAvailability: profiles,
      activeProfile: profiles.find(item => item.label === label)
    })));
    DriveSelect.prototype.initGeneralSetting = function () {
      this.generalSetting$ = settings;
    };
    DriveSelect.prototype.initGeneralSettings = function () {
      this.generalSettings$ = this.generalSetting$;
    };
    DriveSelect.prototype.initProfiles = function () {
      this.profiles$ = of(profiles.map(profile => new Profile(profile, this.carVariantsService)));
    };
    DriveSelect.prototype.initActiveProfile = function () {
      this.activeProfile$ = this.generalSetting$.pipe(
        map(state => new Profile(state.activeProfile, this.carVariantsService))
      );
    };
    DriveSelect.prototype.updateActiveProfile = function (mode) {
      const activeProfile = profiles.find(profile => profile.name === mode.name);
      if (activeProfile) change({ driveMode: activeProfile.label });
    };

    // 仪表布局选择仅保存在本次会话，不提供实车附加显示内容
    const Display = load('jqpA').a;
    const skin = load('dBW1').b;
    const layouts = { 经典: skin.Classic, 'S 性能': skin.StackS, 动态: skin.Radius };
    Display.prototype.initVirtualCockPitControls = function () {
      this.clusterInstrumentsSetting$ = signal('cockpit').pipe(map(label => ({
        available: equipment.cockpit,
        value: layouts[label],
        configuration: equipment.cockpit ? Object.values(layouts) : []
      })));
      this.autoSkinSwitchVc$ = of({ available: false });
    };
    Display.prototype.updateVirtualCockPitControls = function (control, value) {
      const cockpit = Object.keys(layouts).find(label => layouts[label] === value);
      if (cockpit && control.available) change({ cockpit });
    };

    // 原厂布局页等待 MCP 确认结果才更新选中项，离线时仅接管此项确认
    const PopupManager = load('sg2e').a;
    const { Tb: popup, Sb: action } = load('Yi6/');
    const request = PopupManager.prototype.request;
    PopupManager.prototype.request = function (id, ...args) {
      if (id !== popup.POPUP_CAR_POPUP_DISPLAY_AND_BRIGHTNESS_VIRTUAL_COCKPIT_HINT_SWITCH) {
        return request.call(this, id, ...args);
      }
      const accepted = window.confirm('切换虚拟驾驶舱布局？仅在本次离线演示中生效');
      return Promise.resolve({ action: accepted ? action.OK : action.CANCEL });
    };
  }
}, [['local4420', 82, 28, 113]]]);

// 固件中的 ZYHei 复合字形在桌面浏览器中可能留白，仅为中文替换同名字体
const font = document.createElement('style');
font.textContent = `@font-face {
  font-family: 'ZYHei_GB18030_c PCSim';
  src: local('PingFang SC'), local('PingFangSC-Regular'), local('Microsoft YaHei'), local('Microsoft YaHei UI');
  unicode-range: U+3000-303F, U+3400-9FFF, U+F900-FAFF, U+FF00-FFEF;
}`;
document.head.append(font);
