// 仅在外层页面维护离线车辆，切换配置时丢弃上一辆车的状态与监听器
(() => {
  const corners = { FL: '左前', FR: '右前', RL: '左后', RR: '右后' };
  const zones = Object.keys(corners);
  const doors = zones.map(zone => 'door' + zone);
  const modes = ['舒适', '自动', '动态', '个性化'];
  const layouts = ['经典', 'S 性能', '动态'];
  let previous;

  function initialState(config) {
    const state = {
      ignition: true, engine: false, speed: 0, rpm: 0, reverse: false,
      fuel: 75, battery: 80, temperature: 26, lights: '自动',
      headLightAssistance: true, glidingHeadLight: false, daylight: true,
      comingHomeLight: true, leavingHomeLight: true,
      driveMode: '自动', cockpit: '经典', height: '标准',
      climateOn: true, fanSpeed: 3, circulateAuto: true, ionizer: false,
      cabinAqi: 32, outsideAqi: 86,
      auxiliaryHeating: false, indirectVentilation: false, footwellLeft: 0, footwellRight: 0,
      easyEntryDriver: false, easyEntryPassenger: false, savePositionOnKey: false,
      heat: 0, vent: 0, massage: 0, ambientColor: '#72c1ff', ambientBrightness: 60,
      ambientContour: '#72c1ff', ambientSurfaceBrightness: 60, ambientContourBrightness: 60,
      assist: config.equipment.assist, acc: false, cruiseSpeed: 90, distance: 3,
      autoParking: true, trackGuiding: false, predictiveHints: true,
      parking: false, parkingByReverse: false, cameraView: '全景', obstacle: 120, steeringAngle: 0,
      eco: false, regen: 2, charging: false, target: 90, electric: false,
      oil: 90, coolant: 85, throttle: 0
    };
    for (const zone of zones) {
      state['door' + zone] = false;
      state['climate' + zone] = 22;
      state['pressure' + zone] = 2.4;
    }
    return state;
  }

  // 俯视图使用本地轮廓，开门、前灯与倒车灯由同一份状态驱动
  const vehicle = `<svg class="vs-car" viewBox="0 0 124 156" aria-hidden="true">
    <g stroke="#8294a6" stroke-width="1.4" fill="#29323c" stroke-linejoin="round">
      <path d="M43 9 Q62 5 81 9 Q91 12 92 31 L94 119 Q94 144 82 147
        Q62 151 42 147 Q30 144 30 119 L32 31 Q33 12 43 9Z"/>
      <path d="M34 50 Q62 38 90 50 L82 72 Q62 66 42 72Z M42 105 Q62 109 82 105
        L89 128 Q62 134 35 128Z" fill="#10151c"/>
      <path d="M43 72V104M81 72V104M39 41L44 20M85 41L80 20" fill="none"/>
      <g class="vs-headlights"><path d="M36 24L39 15L54 12L49 19Z M88 24L85 15L70 12L75 19Z"/></g>
      <path class="vs-tail" d="M35 134L54 137V142L40 140Z M89 134L70 137V142L84 140Z"/>
      <path data-door="doorFL" d="M32 51L39 71V84H31Z"/>
      <path data-door="doorFR" d="M92 51L85 71V84H93Z"/>
      <path data-door="doorRL" d="M31 87H39V105L31 121Z"/>
      <path data-door="doorRR" d="M93 87H85V105L93 121Z"/>
    </g>
  </svg>`;

  function group(title, content, open = false) {
    return `<details class="vs-group" ${open ? 'open' : ''}>
      <summary>${title}</summary><div class="vs-fields">${content}</div></details>`;
  }

  function dashboard() {
    return `<div class="vs-overview">
      <div class="vs-speed"><strong data-read="speed"></strong> km/h</div>
      <div class="vs-status" data-read="motion"></div>
      <div class="vs-status" data-read="doors"></div>
      ${vehicle}
    </div>`;
  }

  function metrics(items) {
    return `<div class="vs-metrics">${Object.entries(items).map(([key, label]) =>
      `<div><span>${label}</span><strong data-read="${key}"></strong></div>`).join('')}</div>`;
  }

  // 输入约束同时用于筛选来自原厂页面的变更，只接受当前配置中存在的字段
  function controls(config, rules) {
    const has = config.equipment;
    const ev = config.power === 'ev';
    const battery = config.power !== 'ice';
    function toggle(key, label) {
      rules[key] = value => typeof value === 'boolean';
      return `<label class="vs-toggle">${label}
        <input type="checkbox" role="switch" data-key="${key}"></label>`;
    }
    function range(key, label, min, max, unit = '', step = 1) {
      rules[key] = value => Number.isFinite(value) && value >= min && value <= max &&
        Math.abs((value - min) / step - Math.round((value - min) / step)) < 1e-8;
      return `<label class="vs-range"><span>${label}</span>
        <output data-read="${key}" data-unit="${unit}"></output>
        <input type="range" aria-label="${label}" data-key="${key}"
          min="${min}" max="${max}" step="${step}"></label>`;
    }
    function choice(key, label, options) {
      rules[key] = value => options.includes(value);
      return `<label class="vs-choice">${label}<select data-key="${key}">
        ${options.map(value => `<option>${value}</option>`).join('')}</select></label>`;
    }

    const trip = `<section class="vs-trip" aria-label="模拟行程">
      <label class="vs-choice">模拟行程<select id="trip-scenario">
        <option value="city">城市道路</option><option value="highway">高速巡航</option>
      </select></label>
      <div class="vs-trip-actions">
        <button type="button" id="trip-toggle">开始行驶</button>
        <button type="button" id="trip-stop" disabled>结束行程</button>
      </div>
      ${metrics({ journey: '本次里程', elapsed: '行驶时间', consumption: '百公里能耗', range: '模拟续航',
        ...(!ev ? { petrol: '已用燃油' } : {}), ...(battery ? { electricity: '已用电量' } : {}),
        ...(config.power !== 'phev' ? { averageSpeed: '平均车速' } : {}) })}
      <p class="vs-note" id="trip-note"></p>
    </section>`;
    let html = dashboard() + trip + group('行驶状态',
      toggle('ignition', '点火') + toggle('engine', ev ? '驱动就绪' : '发动机') +
      toggle('reverse', '倒车') + range('speed', '车速', 0, 300, ' km/h') +
      (ev ? '' : range('rpm', '发动机转速', 0, 8500, ' rpm', 50)) +
      (has.drive ? choice('driveMode', '驾驶模式', modes) : '') +
      (has.cockpit ? choice('cockpit', '仪表布局', layouts) : ''), true);

    const doorSwitches = zones.map(zone => toggle('door' + zone, corners[zone] + '门')).join('');
    html += group('车身与环境', `<div class="vs-pairs">${doorSwitches}</div>` +
      range('temperature', '车外温度', -30, 50, ' °C') +
      (ev ? '' : range('fuel', '燃油余量', 0, 100, '%')) +
      (battery ? range('battery', '电池电量', 0, 100, '%') : ''));

    if (has.lights) {
      html += group('车外照明', choice('lights', '车灯', ['关闭', '自动', '近光', '远光']) +
        toggle('daylight', '日间行车灯') + toggle('headLightAssistance', '远光灯辅助') +
        toggle('glidingHeadLight', '自适应远光灯') +
        toggle('comingHomeLight', '回家照明') + toggle('leavingHomeLight', '离家照明'));
    }
    if (has.climate) {
      const temperatures = zones.map(zone =>
        range('climate' + zone, corners[zone], 16, 30, ' °C', 0.5)).join('');
      html += group('四区空调', toggle('climateOn', '空调') +
        '<div class="vs-note" data-read="cabinReading"></div>' +
        `<fieldset data-requires="climateOn"><div class="vs-pairs">${temperatures}</div>` +
        range('fanSpeed', '风量', 1, 6, ' 档') + toggle('circulateAuto', '自动内循环') +
        toggle('ionizer', '离子发生器') + toggle('auxiliaryHeating', '辅助加热') +
        toggle('indirectVentilation', '间接通风') +
        range('footwellLeft', '左侧脚部温差', -2, 2, ' 档') +
        range('footwellRight', '右侧脚部温差', -2, 2, ' 档') + '</fieldset>' +
        range('cabinAqi', '车内 AQI（模拟）', 0, 300) + range('outsideAqi', '车外 AQI（模拟）', 0, 300));
    }
    if (has.heat || has.vent || has.massage) {
      html += group('前排座椅', (has.heat ? range('heat', '驾驶席加热', 0, 3, ' 档') : '') +
        (has.vent ? range('vent', '驾驶席通风', 0, 3, ' 档') : '') +
        (has.massage ? range('massage', '驾驶席按摩', 0, 3, ' 档') : '') +
        toggle('easyEntryDriver', '驾驶席便捷进入') + toggle('easyEntryPassenger', '副驾驶席便捷进入') +
        toggle('savePositionOnKey', '将座椅位置保存到钥匙'));
    }
    if (has.ambient) {
      rules.ambientColor = value => typeof value === 'string' && /^#[0-9a-f]{6}$/i.test(value);
      rules.ambientContour = rules.ambientColor;
      html += group('氛围灯', `<div class="vs-light" aria-hidden="true"></div>
        <label class="vs-choice">表面灯颜色<input type="color" data-key="ambientColor"></label>
        <label class="vs-choice">轮廓灯颜色<input type="color" data-key="ambientContour"></label>` +
        range('ambientBrightness', '总亮度', 0, 100, '%') +
        range('ambientSurfaceBrightness', '表面灯亮度', 0, 100, '%') +
        range('ambientContourBrightness', '轮廓灯亮度', 0, 100, '%'));
    }

    if (has.assist || has.acc) {
      html += group('驾驶辅助', (has.assist ? toggle('assist', '车道偏离预警') : '') +
        (has.acc ? toggle('trackGuiding', '车道引导') + toggle('acc', '自适应巡航') +
          range('cruiseSpeed', '设定车速', 30, 210, ' km/h') +
          range('distance', '跟车距离', 1, 5, ' 档') +
          '<div class="vs-note" data-read="cruise"></div>' : ''));
    }
    if (has.parking || has.camera) {
      html += group('泊车辅助', toggle('autoParking', '自动启用') + toggle('parking', '泊车辅助') +
        (has.camera ? choice('cameraView', '360° 示意', ['全景', '前方', '后方', '侧方']) : '') +
        `<div class="vs-park">${vehicle}<div class="vs-barrier"></div></div>
          <div class="vs-note" data-read="parkingStatus"></div>` +
        range('obstacle', '障碍物距离', 0, 200, ' cm') +
        range('steeringAngle', '转向角度', -45, 45, '°'));
    }
    if (has.suspension) {
      html += group('空气悬架', choice('height', '车身高度', ['降低', '标准', '升高']) +
        '<div class="vs-note" data-read="clearance"></div>');
    }
    if (has.tpms) {
      html += group('轮胎压力', `<div class="vs-pairs">${zones.map(zone =>
        range('pressure' + zone, corners[zone] + '轮', 1, 4, ' bar', 0.1)).join('')}</div>` +
        '<div class="vs-note" data-read="tyres"></div>');
    }
    if (has.monitor || has.rs) {
      html += group(has.rs ? 'RS 车辆监视' : '车辆监视',
        metrics({ power: '输出功率', torque: '扭矩', ...(has.rs ? { boost: ev ? '电机负载' : '增压压力', acceleration: '纵向加速度' } : {}) }) +
        range('throttle', '加速踏板', 0, 100, '%') +
        (ev ? '' : range('oil', '机油温度', 20, 140, ' °C')) +
        range('coolant', '冷却液温度', 0, 120, ' °C'));
    }
    if (has.efficiency || (has.etron && battery)) {
      html += group(battery && has.etron ? '能耗与充电' : '节能辅助',
        (has.efficiency ? toggle('eco', '节能模式') : '') +
        (has.efficiency || config.power === 'phev' ? toggle('predictiveHints', '预测提示') : '') +
        (battery && has.etron ?
          (ev ? '' : toggle('electric', '优先纯电行驶')) +
          range('regen', '能量回收', 0, 3, ' 档') + range('target', '充电上限', 50, 100, '%') +
          toggle('charging', '连接充电桩') + '<div class="vs-note" data-read="charge"></div>' : ''));
    }
    return html + '<p class="vs-note">仅本机模拟，读数与示意图不代表实车</p>';
  }

  // 只提供可复现的场景联动，车速、转速等可在模拟面板中分别调整
  function apply(state, key, value, config) {
    // 高速拒绝新的升高请求，保留用户先前选定的低位或标准位
    if (key === 'height' && value === '升高' && state.speed > 80) return;
    const wasElectric = window.mib3Drive.electric(state, config);
    const wasRunning = state.engine;
    const previousSpeed = state.speed;
    state[key] = value;
    if (key === 'heat' && value) state.vent = 0;
    if (key === 'vent' && value) state.heat = 0;
    // 退出倒车时仅撤销由倒挡触发的探测，手动开关有独立的生命周期
    if (key === 'parking') state.parkingByReverse = false;
    if (key === 'reverse' && value) {
      if (!state.parking && state.autoParking && (config.equipment.parking || config.equipment.camera)) {
        state.parkingByReverse = true;
        state.parking = true;
      }
      state.acc = false;
      state.speed = 0;
      state.cameraView = '后方';
    }
    if (key === 'acc' && value) {
      state.reverse = false;
      state.parking = false;
    }
    if (state.acc && (key === 'cruiseSpeed' || key === 'acc')) state.speed = state.cruiseSpeed;
    if (key === 'speed' && value !== state.cruiseSpeed) state.acc = false;
    if (key === 'charging' && value) {
      state.engine = false;
      state.parking = false;
    }
    if (key === 'ignition' && !value) state.engine = false;
    if (key === 'rpm') state.engine = value > 0;
    if (['speed', 'reverse', 'acc', 'throttle'].includes(key) && value) state.engine = true;
    if (state.engine) {
      state.ignition = true;
      state.charging = false;
      if (state.reverse) state.speed = Math.min(state.speed, 20);
      if (window.mib3Drive.electric(state, config)) state.rpm = 0;
      else if (key !== 'rpm' && (!wasRunning || state.speed !== previousSpeed || key === 'driveMode' || wasElectric)) {
        const ratio = state.driveMode === '动态' ? 25 : 17;
        state.rpm = Math.min(8500, 800 + Math.round(state.speed * ratio / 50) * 50);
      }
    } else {
      Object.assign(state, { speed: 0, rpm: 0, throttle: 0, reverse: false, acc: false });
    }
    if (state.parkingByReverse && (!state.reverse || !state.autoParking)) state.parking = false;
    if (!state.ignition || state.speed > 20) state.parking = false;
    if (!state.parking) state.parkingByReverse = false;
    if (state.speed > 80 && state.height === '升高') state.height = '标准';
  }

  // 功率、能耗、续航等由面板输入估算，参数仅用于演示，不对应任何量产车型
  function readings(s, config) {
    const ev = config.power === 'ev';
    const useBattery = window.mib3Drive.electric(s, config);
    const count = doors.filter(key => s[key]).length;
    const gear = s.reverse ? 'R' : s.speed ? 'D' : 'P';
    const low = zones.filter(zone => s['pressure' + zone] < 2.1);
    const effort = s.engine ? s.throttle / 100 : 0;
    const { fuelUse, powerUse, capacity } = window.mib3Drive.demand(s, config);
    const fuelRange = ev ? 0 : 54 * s.fuel / fuelUse;
    const energyRange = capacity * s.battery / powerUse;
    let motion = s.ignition ? '已点火' : '已熄火';
    if (s.engine) motion = useBattery ? '电驱运行' : s.rpm + ' rpm';
    const seconds = Math.floor(s.tripSeconds);
    const clock = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60];
    const live = ['running', 'paused'].includes(s.tripStatus);
    const direction = config.equipment.camera ? s.cameraView + ' · ' : '';
    return {
      ...s,
      fuel: Number(s.fuel.toFixed(2)), battery: Number(s.battery.toFixed(2)),
      journey: s.tripKm.toFixed(3) + ' km', elapsed: clock.map(v => String(v).padStart(2, '0')).join(':'),
      averageSpeed: (s.tripSeconds ? s.tripKm * 3600 / s.tripSeconds : 0).toFixed(1) + ' km/h',
      petrol: s.tripFuel.toFixed(3) + ' L', electricity: s.tripEnergy.toFixed(3) + ' kWh',
      cabinReading: '当前车内温度 ' + s.cabinTemperature.toFixed(1) + ' °C',
      motion: gear + ' · ' + motion + (live ? ' · ' + s.driveMode : ''), doors: count ? count + ' 扇车门开启' : '车门已关闭',
      cruise: s.acc ? '巡航中 · ' + s.distance + ' 档车距' : '开启巡航会按设定车速模拟行驶',
      parkingStatus: s.parking ? direction + (s.obstacle < 40 ? '距离过近' : '探测中') :
        s.autoParking ? '待机 · 倒车时自动开启，超过 20 km/h 关闭' : '待机 · 点火后可在低速时手动开启',
      clearance: s.speed > 80 ? '高速行驶时不可升高' :
        '模拟离地间隙 ' + ({ 降低: 110, 标准: 140, 升高: 175 })[s.height] + ' mm',
      tyres: (low.length ? low.map(zone => corners[zone]).join('、') + '轮模拟低压' : '模拟胎压正常') +
        ' · 胎温 ' + Math.round(s.tyreTemperature) + ' °C',
      power: Math.round(effort * (ev ? 220 : 185)) + ' kW',
      torque: Math.round(effort * (ev ? 420 : 370)) + ' Nm',
      boost: ev ? s.throttle + '%' : (effort * 1.5).toFixed(2) + ' bar',
      acceleration: (live ? s.accelerationG : effort * 0.74).toFixed(2) + ' g',
      consumption: useBattery ? powerUse.toFixed(1) + ' kWh' : fuelUse.toFixed(1) + ' L',
      range: Math.round(fuelRange + energyRange) + ' km',
      charge: !s.charging ? '未连接' : s.battery >= s.target ? '已达充电上限' :
        '已连接 · 还需充入 ' + ((s.target - s.battery) * capacity / 100).toFixed(1) + ' kWh'
    };
  }

  function paint(element, state, config) {
    const data = readings(state, config);
    for (const input of element.querySelectorAll('[data-key]')) {
      const value = state[input.dataset.key];
      if (input.dataset.key === 'speed') input.max = state.reverse ? 20 : 300;
      if (input.type === 'checkbox') input.checked = value;
      else input.value = value;
      if (input.type === 'range') {
        const progress = (value - input.min) / (input.max - input.min);
        input.style.setProperty('--progress', progress * 100 + '%');
      }
      if (input.dataset.key === 'rpm') input.disabled = window.mib3Drive.electric(state, config);
      if (input.dataset.key === 'parking') input.disabled = !state.ignition || state.speed > 20;
      if (input.dataset.key === 'height') {
        for (const option of input.options) {
          if (option.value === '升高') option.disabled = state.speed > 80;
        }
      }
    }
    for (const node of element.querySelectorAll('[data-read]')) {
      const text = data[node.dataset.read] + (node.dataset.unit || '');
      if (node.textContent !== text) node.textContent = text;
    }
    for (const field of element.querySelectorAll('[data-requires]')) {
      field.disabled = !state[field.dataset.requires];
    }
    for (const door of element.querySelectorAll('[data-door]')) {
      door.classList.toggle('is-open', state[door.dataset.door]);
    }
    element.classList.toggle('vs-reverse', state.reverse);
    element.classList.toggle('vs-lit', config.equipment.lights &&
      (state.lights === '近光' || state.lights === '远光' ||
        (state.lights === '自动' && state.ignition && state.daylight)));
    element.style.setProperty('--ambient', state.ambientColor);
    element.style.setProperty('--contour', state.ambientContour);
    element.style.setProperty('--surface', state.ambientBrightness * state.ambientSurfaceBrightness / 10000);
    element.style.setProperty('--edge', state.ambientBrightness * state.ambientContourBrightness / 10000);
    const park = element.querySelector('.vs-park');
    if (park) {
      park.dataset.view = state.cameraView;
      park.classList.toggle('is-active', state.parking);
      park.style.setProperty('--steer', state.steeringAngle / 2 + 'deg');
      park.style.setProperty('--space', 3 + state.obstacle * 0.09 + '%');
      park.style.setProperty('--signal', state.obstacle < 40 ? '#ff786d' : state.obstacle < 80 ? '#f2bd62' : '#76d7b4');
    }
  }

  window.mountSimulation = function (element, config, preferences, remember) {
    previous?.abort();
    previous = new AbortController();
    const options = { signal: previous.signal };
    const frame = document.getElementById('mmi');
    const state = initialState(config);
    const rules = Object.create(null);
    element.innerHTML = controls(config, rules);
    // 仅恢复当前装备支持的偏好，切换车辆时不携带行程和传感器快照
    for (const [key, value] of Object.entries(preferences)) {
      if (rules[key]?.(value)) state[key] = value;
    }
    element.scrollTop = 0;
    window.mib3State = state;
    function publish() {
      paint(element, state, config);
      frame.contentWindow.postMessage({ type: 'mib3-state', state }, location.origin);
    }
    const driveChanged = window.mib3Drive.mount(element, state, config, publish, options);

    function change(patch) {
      for (const [key, value] of Object.entries(patch)) {
        if (rules[key]?.(value) && state[key] !== value) {
          apply(state, key, value, config);
          driveChanged(key);
          remember(key, state[key]);
        }
      }
    }
    element.addEventListener('input', event => {
      const input = event.target;
      if (!input.dataset.key) return;
      let value = input.value;
      if (input.type === 'checkbox') value = input.checked;
      if (input.type === 'range') value = input.valueAsNumber;
      change({ [input.dataset.key]: value });
    }, options);
    window.addEventListener('message', event => {
      if (event.origin !== location.origin || event.source !== frame.contentWindow) return;
      if (event.data?.type === 'mib3-change' && event.data.patch && typeof event.data.patch === 'object') {
        change(event.data.patch);
      }
    }, options);
  };
})();
