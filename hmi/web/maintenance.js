// 仅为原厂设置和服务页提供会话内的示例值，不接入车辆或重置真实保养记录
window.installMaintenance = function ({ load, of, BehaviorSubject, config, map }) {
  const has = config.equipment;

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
