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
    const preferences = structuredClone(parent.mib3Preferences);
    function remember(key, value) {
      preferences[key] = value;
      parent.postMessage({ type: 'mib3-preferences', patch: { [key]: value } }, location.origin);
    }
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
      const locale = preferences.language || 'zh_CN';
      this.guiLanguageComponent$$.next({ currentLanguage: locale, requestedLanguage: locale });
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
    window.installAed(load('jgeG').a);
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

    const services = { load, of, BehaviorSubject, config, signal, change, map, preferences, remember };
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

    // 原厂按当前编辑的驾驶模式订阅各配置项，这里只提供个性化页使用的离线控件
    const fields = load('jsdh');
    const IndividualSetting = load('reEW').k;
    const values = new Map();
    const options = new Map([
      [fields.d.individual, ['efficient', 'automatic', 'sportive']],
      [fields.i.individual, ['comfortable', 'automatic', 'sportive']]
    ]);
    if (equipment.suspension) {
      options.set(fields.b.individual, ['comfortable', 'automatic', 'sportive']);
    }
    DriveSelect.prototype.initIndividualSetting = function (name, mode, labels) {
      if (!equipment.drive || mode !== modes.Individual || !options.has(name)) {
        return of(new IndividualSetting());
      }
      const value = new BehaviorSubject(preferences.individual?.[name] || 'automatic');
      values.set(name, value);
      return value.pipe(map(switchValue => new IndividualSetting({
        name, id: name, switchValue, switchValueConfiguration: options.get(name)
      }, labels)));
    };
    DriveSelect.prototype.updateIndividualSetting = function (control, value) {
      if (options.get(control.name)?.includes(value)) {
        values.get(control.name).next(value);
        remember('individual', { ...preferences.individual, [control.name]: value });
        this.updateActiveProfile({ name: modes.Individual });
      }
    };

    // 各布局的附加显示独立保存，切换动力类型时只恢复本车可用的内容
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
      if (!equipment.cockpit) return;

      const content = load('dBW1').a;
      const classic = [content.BlankLine, content.ConsumptionData, content.AverageSpeed,
        content.DrivingTime, content.Distance, content.Date];
      const sport = [content.Date, content.ConsumptionData, content.ShortTermData, content.LongTermData];
      if (config.power !== 'ev') sport.unshift(content.EngineData);
      if (equipment.tpms) sport.push(content.TyrePressureMonitor);
      const configs = [];
      const register = (name, stream, additionalContent, slots) => {
        const settings = { name, additionalContent };
        stream.next(settings);
        configs.push(settings);
        for (const slot of slots) {
          const id = 'additionalContent' + slot;
          const saved = preferences.additionalContent?.[slot];
          this.icAdditionContentMap[id] = new BehaviorSubject({
            id, name: id, activeContent: additionalContent.includes(saved) ? saved : additionalContent[0]
          });
        }
      };
      register('configuration1', this.contConfigClassic$$, classic, [0, 2, 5]);
      register('configuration3', this.contConfigSport$$, sport, [4]);
      if (config.power === 'phev') {
        register('configuration2', this.contConfigPhev$$,
          [content.Tachometer, content.Powermeter, content.PowermeterAndTachometer], [1, 6]);
      }
      this.icContentConfig$$.next(configs);
    };
    Display.prototype.updateAdditionalContent = function (item, value) {
      const slot = this.icAdditionContentMap[item.id];
      slot.next({ ...slot.value, activeContent: value });
      const number = item.id.slice('additionalContent'.length);
      remember('additionalContent', { ...preferences.additionalContent, [number]: value });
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
      const accepted = window.confirm('切换当前模拟车辆的虚拟驾驶舱布局？');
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
