// 为原厂设置和服务页提供当前 GUI 版本与会话内的示例值，不接入车辆
window.installMaintenance = function ({ load, of, BehaviorSubject, config, map, preferences, remember }) {
  const has = config.equipment;

  // 只切换当前档案的 MMI 文字，语音、仪表和桌面控制面板保持原样
  const language = load('rKuh').c.prototype;
  const locales = load('UlaD').a;
  language.subscribeToVisibleLanguages = function () {
    this.visibleGuiLanguages$$.next([
      locales.Chinese, locales.EnglishGB, locales.German, locales.Japanese
    ]);
  };
  language.updateLanguage = async function (code) {
    if (!this.visibleGuiLanguages$$.value.includes(code) || this.languageChangePending$$.value) return;
    this.languageChangePending$$.next(true);
    try {
      await this.i18nService.changeLanguage(code);
      this.guiLanguageComponent$$.next({ currentLanguage: code, requestedLanguage: code });
      this.guiLanguageChanged$$.next(code);
      remember('language', code);
    } catch (error) {
      this.logger.error('无法载入本机 MMI 语言资源', code, error);
    } finally {
      this.languageChangePending$$.next(false);
    }
  };

  // 原厂主界面启动时已加载自身版本清单，仅读取 GUI 构建号，不拼造整机软件或硬件信息
  const ReplaySubject = load('QQZH').a;
  const versions = new ReplaySubject(1);
  const info = load('R+4K').a.prototype;
  const setVersions = info.setVersionsJson;
  const system = load('pgjS');
  info.setVersionsJson = function (metadata) {
    setVersions.call(this, metadata);
    versions.next({
      data: [{ name: system.r.HMI, context: system.q.General, value: 'GUI ' + metadata.gitRevision }]
    });
  };
  function resource(client, name, value) {
    Object.defineProperty(client.prototype, name, { configurable: true, value });
  }
  resource(system.m, 'versionInformations', {
    isPresent: () => of(true),
    retrieveVersionInformationObjects: () => versions.asObservable()
  });

  // 固件的显示服务将亮度引用拼作 brighness，设置只作用于离线 MMI 画布
  const display = load('mwKg').d;
  const brightness = new BehaviorSubject({
    id: 'mmiBrightness', minValue: 0, maxValue: 10, currentValue: preferences.brightness ?? 10
  });
  function applyBrightness(value) {
    document.body.style.filter = value === 10 ? '' : 'brightness(' + (0.5 + value / 20) + ')';
  }
  if (preferences.brightness !== undefined) applyBrightness(preferences.brightness);
  resource(display, 'settings', {
    retrieveSettingObjects: () => of({
      data: [{ name: 'display_1', brighness: { id: brightness.value.id } }]
    })
  });
  resource(display, 'valuecontrols', {
    retrieveValueControlObject: () => brightness.asObservable(),
    updateValueControlObject(id, { currentValue }) {
      brightness.next({ ...brightness.value, currentValue });
      applyBrightness(currentValue);
      remember('brightness', currentValue);
      return of(id);
    }
  });

  // 桌面预览只模拟触控声音的开关和档位，不播放声音或改变宿主音量
  const feedback = load('h0W1');
  const acoustic = new BehaviorSubject({
    id: 'acoustic', name: feedback.b.ACOUSTIC, status: feedback.c.ON, intensity: feedback.a.MEDIUM,
    ...preferences.feedback
  });
  resource(load('zf0A').a, 'intensities', {
    retrieveIntensityObjects: () => new BehaviorSubject({ data: [acoustic.value] }),
    retrieveIntensityObject: () => acoustic.asObservable(),
    updateIntensityObject(id, patch) {
      acoustic.next({ ...acoustic.value, ...patch });
      const { status, intensity } = acoustic.value;
      remember('feedback', { status, intensity });
      return of(id);
    }
  });

  // 仅模拟均衡器和声场的参数，原厂页面进入时的取消静音请求不下发
  const soundClient = load('F5Gd').b;
  const sound = load('c4K9');
  const purpose = sound.g;
  const level = sound.d;
  const available = () => of(true);
  function slider(id, minValueX = -9, maxValueX = 9) {
    return { id, purpose: id, nature: sound.e.INTERVAL1D, minValueX, maxValueX,
      valueX: preferences.equalizer?.[id] ?? 0 };
  }
  function choices(id, possibleDiscreteValues) {
    return {
      id, purpose: id, nature: sound.e.DISCRETEVALUES,
      possibleDiscreteValues, discreteValue: preferences.equalizer?.[id] ?? possibleDiscreteValues[0]
    };
  }
  const equalizer = new BehaviorSubject([
    slider(purpose.BASS), slider(purpose.TREBLE), slider(purpose.SUBWOOFER),
    slider(purpose.BALANCE), slider(purpose.FADER), slider(purpose.SURROUND, 0, 9),
    slider(purpose.GALA, 0, 7),
    choices(purpose.THREED, [level.OFF, level.LOW, level.MID, level.HIGH]),
    choices(purpose.SOUNDFOKUS, [level.POSITION1, level.POSITION2, level.POSITION3, level.POSITION4])
  ]);
  resource(soundClient, 'settings', {
    isPresent: available,
    retrieveSettingObjects: () => equalizer.pipe(map(data => ({ data }))),
    updateSettingObject(id, patch) {
      equalizer.next(equalizer.value.map(item => item.id === id ? { ...item, ...patch } : item));
      const updated = equalizer.value.find(item => item.id === id);
      remember('equalizer', { ...preferences.equalizer, [id]: updated.discreteValue ?? updated.valueX });
      return of(id);
    }
  });
  resource(soundClient, 'status', {
    isPresent: available,
    retrieveStatusObjects: () => of({ data: [{ status: sound.h.AVAILABLE }] })
  });
  load('v5YV').e.prototype.unmute = function () {};

  // 只保存 FM 交通广播的接收偏好，没有电台播放或实际播报
  const radioClient = load('5vJn').j;
  const radio = load('UhB2');
  const traffic = new BehaviorSubject({
    type: radio.c.TRAFFICANNOUNCEMENTS, id: 'fmTraffic', active: false,
    possibleSubTypes: [radio.b.FmTa], enabledSubTypes: preferences.traffic ? [radio.b.FmTa] : []
  });
  resource(radioClient, 'announcements', {
    isPresent: available,
    retrieveAnnouncementObjects: () => traffic.pipe(map(item => ({ data: [item] }))),
    updateAnnouncementObject(id, { enabledSubTypes }) {
      traffic.next({ ...traffic.value, enabledSubTypes });
      remember('traffic', enabledSubTypes.includes(radio.b.FmTa));
      return of(id);
    }
  });

  if (has.maintenance) {
    const status = load('E8S/').a;
    const engine = config.power !== 'ev';
    // 原厂页面根据剩余距离和天数组合保养提示，纯电车型没有机油信息
    const due = (value, unit) => of({ value, unit, specialState: status.OverdueIn });
    load('dVug').a.prototype.init = function () {
      this.oilLevel$ = of(engine ? { currentValue: 75, specialState: status.Oilok } : undefined);
      this.oilRefill$ = of(undefined);
      this.oilTime$ = engine ? due(28, 'days') : of(undefined);
      this.oilDistance$ = engine ? due(1200, 'km') : of(undefined);
      this.oilDate$ = of(undefined);
      this.inspectionTime$ = due(180, 'days');
      this.inspectionDistance$ = due(8500, 'km');
      this.inspectionDate$ = of(undefined);
      this.resetControl$ = of({ available: false, disabled: true });
      this.initServiceIntervalState();
    };
  }

  if (has.wiper) {
    const wiper = load('rrCV').a.prototype;
    const { b: Group, e: Toggle } = load('qyUk');
    const { a: setting, b: group } = load('maAS');
    const values = load('QNIk').a;
    const positions = new Map([
      [setting.WiperPosition, new BehaviorSubject(false)],
      [setting.RainSensor, new BehaviorSubject(true)]
    ]);
    function control(name) {
      return positions.get(name).pipe(map(on => new Toggle({
        id: name, name, switchValue: on ? values.On : values.Off
      }, values.On)));
    }
    wiper.init = function () {
      this.wiperPositionFunctionGroup = new Group(group.WiperPosition, this.restrictionReasonService, {
        [setting.WiperPosition]: control(setting.WiperPosition)
      });
      this.wiperSensorFunctionGroup = new Group(group.RainSensor, this.restrictionReasonService, {
        [setting.RainSensor]: control(setting.RainSensor)
      });
      this.setupWiperSettingsMap();
    };
    wiper.updateToggleSetting = (item, value) => positions.get(item.name).next(value);
  }

  if (has.joker) {
    const key = load('Yvco').a.prototype;
    const action = load('vZ88').b;
    const actions = [
      action.ENTERTAINMENT_CHANGE, action.NAV_VOICE_GUIDANCE_SWITCH,
      action.NAV_MAP_DESIGN_SWITCH, action.NAV_INFORMATION,
      action.NAV_TRAFFIC_MESSAGES_SWITCH, action.RADIO_TRAFFIC_ANNOUNCEMENT_SWITCH
    ];
    if (has.cockpit) actions.push(action.INSTRUMENT_CLUSTER_SCREENSAVER_SWITCH);
    const choices = actions.map(name => ({ id: name, name, uri: '/offline/actions/' + name }));
    const selected = new BehaviorSubject(choices[0]);
    key.init = function () {
      this.jokerkeyState$ = of({ available: true, disabled: false });
      this.availableActions$ = of(choices);
      this.selectedAction$ = selected;
      this.jokerKey$ = selected.pipe(map(activeFunction => ({
        name: 'jokerkey1', functionList: choices, activeFunction
      })));
    };
    // 只演示按键分配，不监听实际按键或执行所选动作
    key.initSubscriptions = function () {};
    key.selectAction = item => selected.next(item);
  }
};
