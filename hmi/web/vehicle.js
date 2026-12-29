// 给原厂车辆服务提供本地信号，保留原厂菜单分组、互斥关系和路由
window.installVehicle = function ({ load, of, BehaviorSubject, config, signal, change, map }) {
  const has = config.equipment;
  const { a: CarFunction, b: Group, e: Toggle, f: Value } = load('qyUk');
  const { a: setting, b: group } = load('maAS');
  const combine = load('HM3f').b;
  const switches = new Map();

  // 写入只更新本窗口的模拟状态，绝不发送至车机
  function toggle(name, initial, field, Model = Toggle) {
    const stream = field ? signal(field) : new BehaviorSubject(initial);
    switches.set(name, field ? value => change({ [field]: value }) : value => stream.next(value));
    return stream.pipe(map(value => new Model({
      name, id: name, switchValue: value ? 'on' : 'off'
    })));
  }
  function update(control, value) {
    const name = control.switchControlObject?.name || control.name;
    const write = switches.get(name);
    if (write) write(value === true || value === 'on' || value === 'active');
  }
  function measure(name, field, minValue, maxValue, unit = {}) {
    return signal(field).pipe(map(currentValue => new Value({
      id: name, name, currentValue, minValue, maxValue, ...unit
    })));
  }

  if (has.lights) {
    const light = load('sCnp').a.prototype;
    light.initDrivingLightFunctionGroup = function () {
      this.drivingLightFunctionGroup = new Group(group.DrivingLight, this.restrictionReasonTransformService, {
        [setting.HeadLightAssistance]: toggle(setting.HeadLightAssistance, true, 'headLightAssistance'),
        [setting.GlidingHeadLight]: toggle(setting.GlidingHeadLight, false, 'glidingHeadLight')
      });
    };
    light.initHomelightFunctionGroup = function () {
      this.comingHomeLight$ = toggle(setting.ComingHomeLight, true, 'comingHomeLight');
      this.leavingHomeLight$ = toggle(setting.LeavingHomeLight, true, 'leavingHomeLight');
      this.homeLightIndividualFunctionGroup = new Group(setting.HomeLightIndividual,
        this.restrictionReasonTransformService, {
          [setting.ComingHomeLight]: this.comingHomeLight$,
          [setting.LeavingHomeLight]: this.leavingHomeLight$
        });
      this.homeLightFunctionGroup = new Group(group.HomeLight, this.restrictionReasonTransformService, {
        [setting.HomeLightIndividual]: this.homeLightIndividualFunctionGroup.carFunction$
      });
    };
    light.initExtLightFunctionGroup = function () {
      this.frontLightSignature$ = this.rearLightSignature$ = this.frontRearLightSignature$ = of(new Toggle());
      this.extLightFunctionGroup = new Group(group.ExtLightSettings, this.restrictionReasonTransformService, {
        [setting.DrivingLight]: this.drivingLightFunctionGroup.carFunction$,
        [setting.HomeLight]: this.homeLightFunctionGroup.carFunction$,
        [setting.LightSignature]: of(new CarFunction()),
        [setting.Daylight]: toggle(setting.Daylight, true, 'daylight')
      });
    };
    light.updateSwitchControlValue = update;
  }

  if (has.parking || has.camera) {
    const parking = load('YNP2').a.prototype;
    const parkingModel = load('UDHT');
    const camera = load('Vi1t');
    const cameraMode = camera.c;
    const view = new BehaviorSubject(has.camera ? cameraMode.Video : cameraMode.Graphic);
    parking.init = function () {
      const auto = toggle(setting.AutoActivation, true, 'autoParking');
      const rcta = toggle(setting.RCTA, true);
      this.parkingSettingsFunctionGroup = new Group(undefined, this.restrictionReasonTransformService, {
        [setting.AutoActivation]: auto,
        [setting.RCTA]: rcta
      });
      this.featureStates$ = combine(auto, rcta, view).pipe(map(([activation, crossTraffic, mode]) =>
        new parkingModel.b({
          autoActivation: activation.switchControlObject,
          rcta: crossTraffic.switchControlObject,
          opsVisualisationMode: mode
        })
      ));
      if (has.camera) {
        this.installationVps$$.next({
          supportedBirdViews: [camera.e._2D],
          supportedViews: [camera.g.FrontView, camera.g.RearView, camera.g.SideView]
        });
        this.views$ = signal('cameraView').pipe(map(direction => ({
          vps: { 前方: camera.o.FrontView, 后方: camera.o.RearView, 侧方: camera.o.SideViewBoth }[direction],
          vpsBirdView: camera.n._2DBirdView
        })));
      } else {
        this.views$$.next({});
      }
    };
    // 安装信息和视角已由上面的本地流提供，不订阅真实车机的影像服务
    parking.initSubscriptions = function () {};
    parking.setSelectedCameraMode = selection => view.next(
      selection === parkingModel.e.Grafic ? cameraMode.Graphic : cameraMode.Video
    );
    parking.updateSwitchSetting = update;
  }

  if (has.assist || has.acc) {
    const assist = load('2PcZ').a.prototype;
    const AssistToggle = load('XA+m').g;
    const local = new Map();
    if (has.assist) {
      local.set('sideAssist', toggle('sideAssist', true, undefined, AssistToggle));
      local.set('exitAssist', toggle('exitAssist', true, undefined, AssistToggle));
      local.set('laneAssistSteeringWheelVibration', toggle('laneAssistSteeringWheelVibration', true, undefined, AssistToggle));
      local.set('laneDepartureWarning', toggle('laneDepartureWarning', true, 'assist', AssistToggle));
    }
    if (has.acc) {
      local.set('trackGuiding', toggle('trackGuiding', false, 'trackGuiding', AssistToggle));
      local.set('distanceDefaultMode', toggle('distanceDefaultMode', true, undefined, AssistToggle));
    }
    const original = assist.initToggleSettingSubscription;
    assist.initToggleSettingSubscription = function (name, source) {
      return local.get(name) || original.call(this, name, source);
    };
    const initCruise = assist.initCruiseControlSettingStatus;
    assist.initCruiseControlSettingStatus = function () {
      const variants = load('81kG');
      this.frontSensorSystem$ = of({
        accVariant: has.acc ? variants.b.AdaptiveCruiseControl : undefined,
        laneDepartureVariant: has.assist ? variants.c.LaneAssist : undefined
      });
      initCruise.call(this);
    };
    assist.updateToggleSetting = function (item, value) {
      update(item, value);
      return Promise.resolve(true);
    };
  }

  if (has.efficiency || (has.etron && config.power === 'phev')) {
    const efficiency = load('cIuI').a.prototype;
    const Control = load('VhoU').a;
    efficiency.initPropulsionSwitchControl = name => name === 'activePedal'
      ? of(new Control())
      : toggle(name, true, name === 'predictiveHints' ? 'predictiveHints' : undefined, Control);
    efficiency.updatePropulsionSwitchControl = update;
  }
  if (has.etron && config.power !== 'ice') {
    const charging = load('Xc9m').b.prototype;
    const ChargeInfo = load('GKaP').a;
    const chargeState = load('4f+l').e;
    // PHEV 的原厂详情页显示充电状态和定时器，BEV 另有目标电量滑块
    charging.initInfoLine = function () {
      this.chargingProcessInformation$ = combine(signal('charging'), signal('battery'), signal('target')).pipe(
        map(([connected, battery, target]) => {
          let currentChargeState = chargeState.NotReadyForCharging;
          if (connected) {
            currentChargeState = battery >= target
              ? chargeState.ChargepurposeReachedAndNotConservationCharging
              : chargeState.ChargingHvBattery;
          }
          return new ChargeInfo({ name: 'chargingProcessInformation', currentChargeState });
        })
      );
    };
    charging.initBevChargingLevels = function () {
      this.currentChargingLevel$ = measure('currentSoc', 'battery', 0, 100);
      this.currentChargingLevelRsi$ = this.currentChargingLevel$.pipe(map(item => item.valueControlObject));
      this.chargingTargetLevel$ = measure('targetSoc', 'target', 50, 100);
    };
    charging.updateValueControlExtended = function (item, target) {
      if (item.id === 'targetSoc') change({ target });
    };
  }

  if (has.suspension) {
    const chassis = load('3WD+').a.prototype;
    chassis.initModes = function () {
      this.liftMode$ = combine(signal('height'), signal('speed')).pipe(map(([height, speed]) => new Toggle({
        name: 'liftMode', id: 'liftMode', switchValue: height === '升高' ? 'on' : 'off',
        restrictionReason: speed > 80 ? { name: load('wG3e').a.SPEED } : undefined
      })));
      this.carJackMode$ = toggle('carJackMode', false);
    };
    chassis.updateChassisSwitchSettings = (item, value) => {
      if (item.disabled) return;
      if (item.name === 'liftMode') change({ height: value ? '升高' : '标准' });
      else update(item, value);
    };
  }

  if (has.tpms) {
    const tires = load('mrls').a.prototype;
    tires.init = function () {
      // 原厂监测数组从右侧开始，顺序和面板的前后轴顺序不同
      const corners = ['FR', 'RR', 'FL', 'RL'];
      this.tireSettings$$.next({ variant: load('L7Ic').f.RDK });
      this.tireMonitorings$$.next(corners.map(corner => ({ name: 'tire' + corner })));
      this.tireValuesPressure$$ = combine(...corners.map(corner =>
        signal('pressure' + corner).pipe(map(currentValue => ({
          currentValue, unitPressure: 'bar',
          specialState: currentValue < 2.1 ? load('L7Ic').g.WeakWarning : load('L7Ic').g.OK
        })))
      ));
      this.tireValuesTemperature$$ = signal('tyreTemperature').pipe(
        map(Math.round), load('Ohay').a(), map(currentValue => corners.map(() => ({
          currentValue, unitTemperature: 'C', specialState: load('L7Ic').g.OK
        })))
      );
      this.initTireData();
      this.initDisabledState();
      this.initAvailable();
    };
  }

  // 普通与 RS 页由原厂逻辑互斥，统计和峰值只来自当前本地行程
  const monitor = load('wOl2').a.prototype;
  // 菜单给未连接的模块设置了初值，详情页则要等九路数据全部到达
  // 离线未建模的模块明确报告不可用，避免加入真实传感器的永久等待
  const initMonitorStates = monitor.initStates;
  monitor.initStates = function () {
    // 原厂共享可见性按入口分别订阅，至少保持一条数据流存活，供后订阅者取得当前值
    const missing = new BehaviorSubject(new CarFunction());
    this.rangeMonitorItem$ = missing;
    this.energyflowItem$ = missing;
    this.vehicleTiltAngleService.vehicelTiltAngleCarFunction$ = missing;
    this.chassisService.eabcCarFunction$ = missing;
    if (!has.rs) {
      this.rsMonitorAccelFunc$ = missing;
      this.rsMonitorTempFunc$ = missing;
      this.displayAsRs$ = of(false);
    }
    if (!has.rs || !has.tpms) {
      this.rsMonitorRDKAvailable$ = of(false);
      this.rsMonitorRDKDisabledState$ = of({ disabled: true, disabledReason: load('2IWi').a });
    }
    if (!has.monitor) {
      const empty = of(new (load('LCCp').c)());
      this.shortTermStatisticItem$ = empty;
      this.longTermStatisticItem$ = empty;
    }
    initMonitorStates.call(this);
  };
  if (has.monitor) {
    const Statistic = load('LCCp').c;
    const distinct = load('Ohay').a;
    const statistic = name => of(new Statistic({
      name, unit: load('m28U').a.Km, currentInterval: { id: name }
    }));
    function interval(scope) {
      return signal('tripStats').pipe(
        map(data => ({
          totalDistance: scope === 'total' ? data.km : 0,
          ratioEmissionFree: data[scope],
          valueState: data[scope] === null
        })),
        distinct((a, b) => a.totalDistance === b.totalDistance && a.ratioEmissionFree === b.ratioEmissionFree)
      );
    }
    monitor.initShortTermStatistic = function () {
      this.shortTermStatisticItem$ = statistic('shortTermStatistic');
      this.shortTermStatisticCurrentInterval$ = interval('current');
      this.shortTermStatisticHistoryIntervals$ = signal('intervalHistory').pipe(
        distinct((a, b) => a.length === b.length && a.every((value, index) => value === b[index])),
        map(history => history.map((ratioEmissionFree, index) => ({
          intervalCounter: index + 1, totalDistance: 5, ratioEmissionFree
        })))
      );
    };
    monitor.initLongTermStatistic = function () {
      this.longTermStatisticItem$ = statistic('longTermStatistic');
      this.longTermStatisticInterval$ = interval('total');
    };
  }
  if (has.rs) {
    monitor.initRsMonitorAcceleration = function () {
      // 原厂加速度表按左、右、制动、加速显示本次行程最高值
      const unitAcceleration = load('ud92').a.G;
      this.rsMonitorAccelMax$ = ['peakLeft', 'peakRight', 'peakBrake', 'peakDrive'].map(
        key => measure(key, key, 0, 1, { unitAcceleration })
      );
      this.rsMonitorAccelFunc$ = of(new CarFunction(true, false));
    };
    monitor.initRsMonitorTemperature = function () {
      this.displayAsRs$ = of(true);
      const celsius = { unitTemperature: 'C' };
      this.oilTemperatureCombustor$ = config.power === 'ev'
        ? of(new Value()) : measure('oilTemperature', 'oil', 0, 160, celsius);
      this.coolantTemperature$ = measure('coolantTemperature', 'coolant', 0, 140, celsius);
      this.oilTemperatureGearbox$ = this.oilTemperatureDiffGear$ = of(new Value());
      this.thermalLoadDiffGear$ = this.temperatureFootBrake$ = of(new Value());
      this.rsMonitorTempFunc$ = of(new CarFunction(true, false));
    };
  }
};
