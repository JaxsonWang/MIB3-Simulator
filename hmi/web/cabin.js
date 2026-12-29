// Audi GUI 39.20 的车内服务，在当前预览会话中使用同源面板和原厂控件共享的状态
window.installCabin = function ({ load, of, BehaviorSubject, config, signal, change, map, preferences, remember }) {
  const equipment = config.equipment;
  const hasSeats = equipment.heat || equipment.vent || equipment.massage;
  if (!equipment.climate && !hasSeats && !equipment.ambient) return;
  const { a: CarFunction, f: ValueControl } = load('qyUk');
  const driverSide = config.steering === 'right' ? 'R' : 'L';
  const combine = load('HM3f').b;

  function control(name, currentValue, minValue, maxValue, resolution = 1) {
    return { id: name, name, currentValue, minValue, maxValue, resolution };
  }

  // 此版单屏 MMI 调节脚部相对温差，不能用分区绝对温度代替
  const climate = load('feZC');
  const Climate = climate.e.prototype;
  const Temperature = load('CORT').a;
  const climateOn = signal('climateOn');
  const climateOffReason = { name: climate.g };
  const take = load('J+dc').a;
  const climateKeys = {
    airCirculationAutomatic: 'circulateAuto',
    auxiliaryHeating: 'auxiliaryHeating',
    ionisator: 'ionizer',
    indirectVentilation: 'indirectVentilation'
  };

  function climateSwitch(name) {
    return combine(signal(climateKeys[name]), climateOn).pipe(map(([on, enabled]) => {
      const restrictionReason = enabled ? undefined : climateOffReason;
      return {
        id: name, name, available: true, usable: enabled, disabled: !enabled, on, restrictionReason,
        switchControlObject: { id: name, name, switchValue: on ? 'on' : 'off', restrictionReason }
      };
    }));
  }

  function changeClimate(key, value) {
    // 面板可能在按下和释放之间关闭空调，提交时读取最新状态
    climateOn.pipe(take(1)).subscribe(enabled => {
      if (enabled) change({ [key]: value });
    });
  }

  if (equipment.climate) {
    Climate.initAirCirculationAutomatic = function () {
      this.airCirculationAutomatic$ = climateSwitch('airCirculationAutomatic');
    };
    Climate.initAuxiliaryHeating = function () {
      this.auxiliaryHeating$ = climateSwitch('auxiliaryHeating');
    };
    Climate.initIonisator = function () {
      this.ionisator$ = climateSwitch('ionisator');
    };
    Climate.initIndirectVentilation = function () {
      this.indirectVentilation$ = climateSwitch('indirectVentilation');
    };
    Climate.initFootwellTemperature = function () {
      const temperature = key => combine(signal(key), climateOn).pipe(
        map(([value, enabled]) => new Temperature({
          ...control(key, value, -2, 2),
          restrictionReason: enabled ? undefined : climateOffReason
        }))
      );
      this.footwellTemperatureLeft$ = temperature('footwellLeft');
      this.footwellTemperatureRight$ = temperature('footwellRight');
    };

    // 用两路虚拟传感器驱动原厂 Gen2 空气质量页，色阶仅用于预览
    // 原厂用 publishBehavior 共享传感器类型，首次订阅后若流已结束，后续菜单收不到类型
    Climate.getAirQualityObject = () => new BehaviorSubject({ aqiVariant: load('ITnr').a.Gen2 });
    Climate.initAirQualityPollutionValues = function () {
      const sensor = key => signal(key).pipe(map(value => new ValueControl(control(key, value, 0, 300))));
      this.airQualityPollutionValues$[climate.a] = sensor('cabinAqi');
      this.airQualityPollutionValues$[climate.b] = sensor('outsideAqi');
    };
    Climate.initAirQualitySpectrum = function () {
      const colors = [
        [45, 217, 33], [45, 217, 33], [226, 229, 25], [240, 140, 33],
        [235, 0, 23], [171, 26, 94], [166, 20, 51]
      ];
      this.airQualitySpectrum$ = of(colors.map(([redValue, greenValue, blueValue], index) => ({
        redValue, greenValue, blueValue, upperThreshold: index * 50,
        colorThreshold: index === 0 ? 0 : index * 50 - 25
      })));
    };
  }

  Climate.updateSwitchControlObject = function (item, on) {
    const key = climateKeys[item.id];
    if (key) changeClimate(key, on);
  };

  // 座椅冷热分配是坐垫和靠背之间的比例，档位是独立控制量
  const seatValues = new Map();
  Climate.getRow1SeatValueControl$ = function (zone, setup, field) {
    const side = zone.endsWith('L') ? 'L' : 'R';
    const feature = field.startsWith('seatHeating') ? 'heat' : 'vent';
    if (!equipment[feature]) return of(ValueControl.EMPTY);
    const id = side + field;
    const balance = field.endsWith('Distribution');
    if (!balance && side === driverSide) {
      return signal(feature).pipe(map(value => new ValueControl(control(feature, value, 0, 3))));
    }
    const stream = new BehaviorSubject(0);
    seatValues.set(id, stream);
    return stream.pipe(map(value => new ValueControl(control(id, value, balance ? -3 : 0, 3))));
  };

  Climate.updateValueControlObject = function (item, value) {
    if (item.id === 'footwellLeft' || item.id === 'footwellRight') {
      changeClimate(item.id, value);
    } else if (item.id === 'heat' || item.id === 'vent') {
      change({ [item.id]: value });
    } else {
      seatValues.get(item.id)?.next(value);
    }
  };

  const Seats = load('nHjI').e.prototype;
  const { b: MassageProgram, e: SeatSwitch } = load('VQYO');
  const toggle = load('SUaW').b;

  function seatSwitch(key, enabled = signal(key)) {
    return enabled.pipe(map(on => new SeatSwitch({
      name: key, id: key, switchValue: on ? toggle.On : toggle.Off
    })));
  }

  if (hasSeats) {
    Seats.initFrontDriverSwitchControls = function () {
      this.driverSideFrontEasyEntry$ = seatSwitch('easyEntryDriver');
      this.codriverSideFrontEasyEntry$ = seatSwitch('easyEntryPassenger');
    };
    Seats.initSavePositionOnKey = function () {
      this.savePositionOnKey$ = seatSwitch('savePositionOnKey');
    };
  }

  // 原厂按车型级别给程序编号分配名称，左右座椅的程序和强度独立
  const massage = new Map();
  Seats.initMassageSettings = function (index) {
    if (!equipment.massage) return;
    const side = index === 0 ? driverSide : (driverSide === 'L' ? 'R' : 'L');
    const segment = this.carVariantsService.getCarSegment();
    const program = (number, intensityValue) => {
      const name = 'front' + side + '_massageProgram' + number;
      return new MassageProgram(segment, side, {
        id: name, name, intensityValue, intensityMinValue: 1,
        intensityMaxValue: 3, intensityResolution: 1
      });
    };
    const programs = [1, 2, 3, 4, 5, 6, 7, 8].map(n => program(n, 1)).filter(p => p.mappedName);
    if (!programs.length) return;
    const id = 'front' + side + '_massageSwitch';
    const selected = new BehaviorSubject(programs[0]);
    const on = new BehaviorSubject(false);
    this.massagePrograms$[index] = of(programs);
    this.activeMassageProgram$[index] = selected;
    this.massageOnOff$[index] = seatSwitch(id, on);
    function select(item, intensityValue) {
      const raw = { ...item.massageObject, intensityValue };
      selected.next(new MassageProgram(segment, side, raw));
    }
    massage.set(side, { selected, on, select });
    if (index === 0) {
      signal('massage').pipe(load('kuMc').a(this.destroy$$)).subscribe(level => {
        on.next(level > 0);
        if (level > 0) select(selected.value, level);
      });
    }
  };

  Seats.updateSeatSwitchControl = function (item, value) {
    const id = item.switchControl.id;
    const on = value === toggle.On;
    if (['easyEntryDriver', 'easyEntryPassenger', 'savePositionOnKey'].includes(id)) {
      change({ [id]: on });
    } else if (id === 'front' + driverSide + '_massageSwitch') {
      change({ massage: on ? massage.get(driverSide).selected.value.intensityValue : 0 });
    } else if (id === 'frontL_massageSwitch' || id === 'frontR_massageSwitch') {
      massage.get(id[5]).on.next(on);
    }
  };
  Seats.updateActiveMassageProgram = function (program) {
    const { selected, select } = massage.get(program.key);
    select(program, selected.value.intensityValue);
  };
  Seats.updateActiveMassageProgramValue = function (program, level) {
    const { on, select } = massage.get(program.key);
    if (program.key === driverSide && on.value) change({ massage: level });
    else select(program, level);
  };

  if (!equipment.ambient) return;
  const Lighting = load('sCnp').a.prototype;
  const { b: labels, f: AreaSwitch } = load('NWSj');
  const lightState = load('nVJH').b;
  const areaSwitches = new Map();
  const profileIds = [3, 7, 5, 6, 4, 9, 1];
  if (equipment.drive) profileIds.splice(-1, 0, 2);
  const profiles = profileIds.map(nameID => ({
    id: String(nameID), nameID, name: labels[nameID], brightness: { id: 'ambientBrightness' }
  }));
  const individual = profiles.find(profile => profile.nameID === 1);
  const selected = profiles.find(profile => profile.nameID === preferences.ambientProfile);
  const active = new BehaviorSubject(selected || individual);
  // 颜色由模拟面板和 MMI 共用，手动选色时回到可编辑的个性化预设
  const colorsChanged = combine(signal('ambientColor'), signal('ambientContour'));
  let initialized = false;
  const subscription = colorsChanged.subscribe(() => {
    if (initialized) active.next(individual);
    initialized = true;
  });
  window.addEventListener('pagehide', () => subscription.unsubscribe(), { once: true });
  const areas = {
    contour_brightness: 'ambientContourBrightness',
    surface_brightness: 'ambientSurfaceBrightness'
  };
  const brightness = key => signal(key).pipe(map(value => control(key, value, 0, 100)));

  // 原厂选择器按每页六色排列，装饰器会截取 rgb( 与 ) 内侧各一个空格
  function rgb(hex) {
    const components = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
    return 'rgb( ' + components.join(',') + ' )';
  }

  function hex(color) {
    const components = color.match(/\d+/g);
    return '#' + components.map(value => Number(value).toString(16).padStart(2, '0')).join('');
  }

  const palette = [
    '#ffffff', '#fff2d1', '#ffb653', '#ff792c', '#ff3429', '#d60731',
    '#ed428b', '#cc43dd', '#9d65ff', '#5148fb', '#2256f4', '#72c1ff',
    '#31e0ff', '#13d7b1', '#39d576', '#a3df50', '#ffe55c', '#ffd088'
  ].map(rgb);

  Lighting.initInteriorLightSettings = function () {
    return combine(active, signal('ambientColor'), signal('ambientContour')).pipe(
      map(([profile, surface, contour]) => {
        const colors = [rgb(surface), rgb(contour)];
        // 用面板自选色替换末尾未选中的色块，保留两个分区的当前颜色和完整分页
        const rgbColorList = palette.slice();
        let index = rgbColorList.length - 1;
        for (const color of colors) {
          if (rgbColorList.includes(color)) continue;
          while (colors.includes(rgbColorList[index])) index--;
          rgbColorList[index--] = color;
        }
        return {
          id: 'interiorLightSetting', name: 'interiorLightSetting',
          illuminationProfiles: profiles, activeIlluminationProfile: profile,
          rgbColorList,
          ambientLightRGBColor: colors[0], contourLightRGBColor: colors[1]
        };
      })
    );
  };
  Lighting.initIlluminationProfiles = function () {
    this.illuminationProfiles$ = of(profiles);
    this.singleProfile$ = of(undefined);
  };
  Lighting.initActiveProfile = function () {
    this.activeProfile$ = active;
    this.activeProfileBrightness$ = brightness('ambientBrightness');
  };
  Lighting.initIlluminationAreas = name => areas[name] ? brightness(areas[name]) : of(undefined);
  Lighting.initSpecialStateSettings = function (name) {
    const enabled = new BehaviorSubject(true);
    areaSwitches.set(name, enabled);
    return enabled.pipe(map(on => new AreaSwitch({
      id: name, name, specialState: on ? lightState.On : lightState.Off
    })));
  };
  Lighting.updateSpecialState = (item, on) => areaSwitches.get(item.id).next(on);
  Lighting.initAvailable = function () {
    this.intlightCarFunction$ = of(new CarFunction(true, false));
    this.intlightDisabled$ = of({ disabled: false });
    this.individualSettingsDisabled$ = this.intlightDisabled$;
    this.individualConturDisabled$ = this.intlightDisabled$;
    this.individualSurfaceDisabled$ = this.intlightDisabled$;
    this.individualSettingsAvailable$ = of(true);
    this.individualSurfaceAvailable$ = of(true);
    this.individualContourAvailable$ = of(true);
  };
  Lighting.updateActiveProfile = (setting, profile) => {
    active.next(profile);
    remember('ambientProfile', profile.nameID);
  };
  Lighting.updateValueControl = function (item, currentValue) {
    if (item.id === 'ambientBrightness' || Object.values(areas).includes(item.id)) {
      change({ [item.id]: currentValue });
    }
  };
  Lighting.updateContourColor = (setting, color) => change({ ambientContour: hex(color) });
  Lighting.updateSurfaceColor = (setting, color) => change({ ambientColor: hex(color) });
};
