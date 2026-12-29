// 从当前固件的车型表派生模拟预设，不保存车辆或用户数据
window.mib3Profiles = (() => {
  const names = {
    SEDAN: '三厢', SPORTBACK: 'Sportback', AVANT: 'Avant', COUPE: 'Coupé',
    CABRIO: '敞篷', ALLROAD: 'allroad', CITY: 'City', CARVER: 'Carver',
    ETRON: 'e-tron', LIMO: '三厢', PLUS: '+'
  };
  const features = {
    drive: '驾驶模式', cockpit: '虚拟驾驶舱', climate: '空调', heat: '座椅加热',
    vent: '座椅通风', massage: '座椅按摩', ambient: '氛围灯', lights: '车灯',
    assist: '驾驶辅助', acc: '自适应巡航', parking: '驻车辅助', camera: '摄像头',
    suspension: '悬架', tpms: '胎压监测', efficiency: '节能辅助', etron: 'e-tron',
    maintenance: '保养示例', wiper: '雨刷设置', joker: '方向盘按键'
  };
  const initial = { id: 49100, name: 'A4_SEDAN', power: 'ice', rs: false };

  function label(model) {
    return model.name.split('_').map(part => names[part] || part).join(' ');
  }

  function setPower(config, power) {
    // 自定义时保留两种动力都支持的选项，只初始化新出现的装备
    const { equipment, power: previous } = config;
    const initialize = config.mode !== 'custom' || !previous;
    if (initialize || previous === 'phev' || power === 'phev') {
      equipment.efficiency = power !== 'phev';
    }
    if (initialize || previous === 'ice' || power === 'ice') {
      equipment.etron = power !== 'ice';
    }
    config.power = power;
  }

  function setMonitor(config, monitor) {
    config.equipment.monitor = monitor === 'monitor';
    config.equipment.rs = monitor === 'rs';
  }

  function preset(model = initial, mode = 'full') {
    const name = model.name;
    const full = mode === 'full';
    const compact = /^(A1|A3|Q3|Q4)(_|$)/.test(name);
    const premium = /^(A6|A7L?|A8|Q7|Q8|CBEV|CSUV|R_ETRON)(_|$)/.test(name);
    const equipment = {
      drive: true, cockpit: true, climate: true, heat: true,
      vent: full || premium, massage: full || premium,
      ambient: full || !compact, lights: true,
      assist: true, acc: full || !compact, parking: true,
      camera: full || !compact, suspension: full || premium || model.rs, tpms: true,
      maintenance: true, wiper: true, joker: true
    };
    const config = { mode, model: model.id, region: 'CN', steering: 'left', equipment };
    setPower(config, model.power);
    setMonitor(config, model.rs ? 'rs' : 'monitor');
    return config;
  }

  return { features, initial, label, preset, setPower, setMonitor };
})();
