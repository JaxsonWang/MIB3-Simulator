// 离线行程以浏览器前台时间推进，参数只用于观察界面联动，不对应量产车标定
window.mib3Drive = (() => {
  const wheels = ['FL', 'FR', 'RL', 'RR'];
  const clamp = (value, min, max) => Math.max(min, Math.min(max, value));

  function electric(state, config) {
    return config.power === 'ev' ||
      (config.power === 'phev' && state.battery > 0 && (state.electric || state.fuel === 0));
  }

  function demand(s, config) {
    const capacity = { ice: 0, phev: 16, ev: 80 }[config.power];
    const target = (s.climateFL + s.climateFR + s.climateRL + s.climateRR) / 4;
    const climate = config.equipment.climate && s.climateOn;
    const airLoad = climate ? s.fanSpeed * 0.06 + Math.abs(target - s.temperature) * 0.05 : 0;
    const load = (1 + s.speed ** 2 / 38000 + s.throttle * 0.003) *
      (s.eco ? 0.86 : 1) * (s.driveMode === '动态' ? 1.12 : 1);
    return {
      capacity, target, climate, airLoad,
      fuelUse: 6.8 * load + airLoad * 0.6,
      powerUse: (19 - s.regen * 0.6) * load + airLoad * 2
    };
  }

  function reset(s) {
    Object.assign(s, {
      tripKm: 0, tripSeconds: 0, tripElectricKm: 0, tripFuel: 0, tripEnergy: 0,
      accelerationG: 0, peakLeft: 0, peakRight: 0, peakBrake: 0, peakDrive: 0,
      intervalKm: 0, intervalElectricKm: 0, intervalHistory: []
    });
  }

  // 按原厂 5 km 的柱宽累计短期电驱占比，最多保留前 29 根柱，不填造历史行程
  function travel(s, km, onBattery) {
    s.tripKm += km;
    if (onBattery) s.tripElectricKm += km;
    const part = Math.min(km, 5 - s.intervalKm);
    s.intervalKm += part;
    if (onBattery) s.intervalElectricKm += part;
    if (s.intervalKm >= 5) {
      s.intervalHistory.unshift(Math.round(s.intervalElectricKm * 20));
      s.intervalHistory.length = Math.min(29, s.intervalHistory.length);
      s.intervalKm = km - part;
      s.intervalElectricKm = onBattery ? s.intervalKm : 0;
    }
  }

  function mount(element, s, config, publish, options) {
    reset(s);
    s.tripStatus = 'idle';
    s.tyreTemperature = s.temperature;
    s.cabinTemperature = s.temperature;
    const toggle = element.querySelector('#trip-toggle');
    const stop = element.querySelector('#trip-stop');
    const scenario = element.querySelector('#trip-scenario');
    const note = element.querySelector('#trip-note');
    let speed, lastTime, timer, phase;
    let automaticThrottle = false;
    let oil = s.oil, coolant = s.coolant, air = s.cabinAqi;
    const pressures = {};
    for (const wheel of wheels) pressures[wheel] = s['pressure' + wheel];

    function clear() {
      clearInterval(timer);
    }

    function refresh() {
      // 两项百分比必须基于同一时刻的分子和分母，避免原厂图表绘制中间值
      s.tripStats = {
        km: Math.round(s.tripKm),
        total: s.tripKm ? Math.round(s.tripElectricKm * 100 / s.tripKm) : null,
        current: s.intervalKm ? Math.round(s.intervalElectricKm * 100 / s.intervalKm) : null
      };
      const active = s.tripStatus === 'running';
      const paused = s.tripStatus === 'paused';
      const action = active ? '暂停行驶' : paused ? '继续行驶' : '开始行驶';
      if (toggle.textContent !== action) toggle.textContent = action;
      stop.disabled = !active && !paused;
      const blocked = s.charging ? '请先断开充电桩' : s.reverse ? '请先退出倒车' :
        (electric(s, config) ? !s.battery : !s.fuel) ? '请先补充模拟能源' : '';
      toggle.disabled = Boolean(blocked) && !active;
      const message = blocked || (paused ? '已暂停 · 可手动调整，继续后自动接管车速' :
        active ? '自动行驶中 · 手动车速、转速或踏板会暂停' :
        s.tripStatus === 'finished' ? '行程已结束 · 再次开始会清零本次统计' : '仅模拟车辆数据，不连接实车');
      if (note.textContent !== message) note.textContent = message;
      publish();
    }

    function pause() {
      clear();
      s.tripStatus = 'paused';
    }

    function end() {
      clear();
      Object.assign(s, { tripStatus: 'finished', speed: 0, rpm: 0, engine: false,
        throttle: 0, accelerationG: 0, acc: false });
    }

    function start() {
      if (s.tripStatus !== 'paused') {
        reset(s);
        phase = 0;
      }
      speed = s.speed;
      lastTime = performance.now();
      Object.assign(s, { tripStatus: 'running', ignition: true, engine: true,
        parking: false, parkingByReverse: false, acc: false });
      s.rpm = electric(s, config) ? 0 : Math.max(800, s.rpm);
      timer = setInterval(tick, 250);
    }

    // 温度、胎压与空气质量采用渐进变化，手动修正的读数作为后续模拟起点
    function sensors(dt, onBattery, load) {
      const effort = s.throttle / 100;
      oil += ((onBattery ? s.temperature : 96 + effort * 18) - oil) * dt / 32;
      coolant += ((onBattery ? 42 + effort * 20 : 93 + effort * 10) - coolant) * dt / 25;
      s.oil = Math.round(Math.max(20, oil));
      s.coolant = Math.round(coolant);
      const target = load.climate ? load.target : s.temperature;
      s.cabinTemperature += (target - s.cabinTemperature) * dt * (load.climate ? s.fanSpeed / 55 : 1 / 70);
      const clean = load.climate && (s.circulateAuto || s.ionizer);
      air += (s.outsideAqi * (clean ? (s.ionizer ? 0.16 : 0.3) : 1) - air) * dt / 24;
      s.cabinAqi = Math.round(air);
      const delta = (s.temperature + Math.min(32, speed * 0.32) - s.tyreTemperature) * dt / 32;
      s.tyreTemperature += delta;
      for (const wheel of wheels) {
        pressures[wheel] = clamp(pressures[wheel] + delta * 0.011, 1, 4);
        s['pressure' + wheel] = Number(pressures[wheel].toFixed(1));
      }
    }

    function tick() {
      const now = performance.now();
      // 不用页面休眠期间的长时间差推算车速与能耗
      const dt = Math.min(1, (now - lastTime) / 1000);
      lastTime = now;
      if (dt <= 0) return;
      s.tripSeconds += dt;
      phase += dt;
      const city = scenario.value === 'city';
      const t = phase % 42;
      const target = city ? (t < 13 ? 48 : t < 24 ? 28 : t < 33 ? 0 : 35) : 105 + 6 * Math.sin(phase / 8);
      const limit = s.driveMode === '动态' ? 3.6 : s.driveMode === '舒适' ? 1.6 : 2.4;
      const before = speed;
      speed += clamp(target - speed, -3.2 * 3.6 * dt, limit * 3.6 * dt);
      const acceleration = (speed - before) / 3.6 / dt;
      s.accelerationG = acceleration / 9.81;
      const lateral = Math.sin(phase / 3) * (city ? 0.21 : 0.08) * Math.min(1, speed / 35);
      s.peakLeft = Math.max(s.peakLeft, lateral);
      s.peakRight = Math.max(s.peakRight, -lateral);
      s.peakBrake = Math.max(s.peakBrake, -s.accelerationG);
      s.peakDrive = Math.max(s.peakDrive, s.accelerationG);
      s.speed = Math.round(speed);
      if (s.speed > 20) s.parking = false;
      if (s.speed > 80 && s.height === '升高') s.height = '标准';
      automaticThrottle = true;
      s.throttle = Math.round(clamp(speed * 0.18 + acceleration * 21, 0, 100));
      const onBattery = electric(s, config);
      const ratio = s.driveMode === '动态' ? 25 : 17;
      s.rpm = onBattery ? 0 : 800 + Math.round((speed * ratio + s.throttle * 14) / 50) * 50;
      const load = demand(s, config);
      const km = (before + speed) / 2 * dt / 3600;
      const percent = onBattery ? s.battery : s.fuel;
      const capacity = onBattery ? load.capacity : 54;
      const use = onBattery ? load.powerUse : load.fuelUse;
      const idle = onBattery ? load.airLoad : 0.7 + load.airLoad * 0.25;
      const remaining = percent * capacity / 100;
      const used = Math.min(remaining, km ? km * use / 100 : idle * dt / 3600);
      const left = used === remaining ? 0 : percent - used * 100 / capacity;
      if (onBattery) {
        s.tripEnergy += used;
        s.battery = left;
      } else {
        s.tripFuel += used;
        s.fuel = left;
      }
      travel(s, km, onBattery);
      sensors(dt, onBattery, load);
      if (electric(s, config) ? !s.battery : !s.fuel) end();
      refresh();
    }

    toggle.addEventListener('click', () => {
      if (s.tripStatus === 'running') pause();
      else start();
      refresh();
    }, options);
    stop.addEventListener('click', () => { end(); refresh(); }, options);
    scenario.addEventListener('change', () => { phase = 0; }, options);
    options.signal.addEventListener('abort', clear, { once: true });
    window.addEventListener('pagehide', () => {
      if (s.tripStatus === 'running') { pause(); refresh(); }
    }, options);

    refresh();
    return function changed(key) {
      if (key === 'throttle') automaticThrottle = false;
      if (key === 'oil') oil = s.oil;
      if (key === 'coolant') coolant = s.coolant;
      if (key === 'cabinAqi') air = s.cabinAqi;
      if (key.startsWith('pressure')) pressures[key.slice(8)] = s[key];
      if (s.tripStatus === 'running' || s.tripStatus === 'paused') {
        const takeover = !s.engine || s.charging || s.reverse || s.acc;
        if (takeover || ['speed', 'rpm', 'throttle'].includes(key)) {
          clear();
          s.tripStatus = takeover ? 'finished' : 'paused';
          s.accelerationG = 0;
          // 倒车、巡航和手动调节接管后，不能沿用上一帧自动生成的踏板开度
          if (automaticThrottle) s.throttle = 0;
          automaticThrottle = false;
        } else if (electric(s, config) ? !s.battery : !s.fuel) end();
      }
      refresh();
    };
  }

  return { mount, demand, electric };
})();
