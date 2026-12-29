// 档案由本机 HMI 服务保存，导入文件只能新增，不会覆盖已有档案
window.createGarage = function ({ models, readDraft, isDirty, activate }) {
  const byId = id => document.getElementById('garage-' + id);
  const selector = byId('current');
  const status = byId('status');
  const dialog = byId('dialog');
  const nameInput = byId('name');
  const api = '/_sim/garage.json';
  const defaults = name => ({ name, config: window.mib3Profiles.preset(), vehicle: {}, mmi: {} });
  const vehicleKeys = new Set(['driveMode', 'cockpit', 'ambientColor', 'ambientContour',
    'ambientBrightness', 'ambientSurfaceBrightness', 'ambientContourBrightness']);
  let store = { version: 1, revision: 0, active: '默认', profiles: [defaults('默认')] };
  const current = () => store.profiles.find(item => item.name === store.active);
  let enabled = false;
  let blocked = false;
  let initialized = false;
  let writing;
  let changed = false;
  let busy = false;
  let naming;

  function warning(message) {
    byId('message').hidden = !message;
    byId('message').textContent = message;
  }
  function render() {
    selector.replaceChildren(...store.profiles.map(item => new Option(item.name, item.name)));
    selector.value = store.active;
    selector.disabled = store.profiles.length < 2 || blocked;
    byId('controls').disabled = busy;
    for (const action of ['new', 'import']) byId(action).disabled = blocked || store.profiles.length >= 12;
    byId('delete').disabled = blocked || store.profiles.length < 2;
    byId('rename').disabled = blocked;
    if (!blocked) status.textContent = store.revision ? '已保存到本机' : '自动保存到本机';
  }

  async function request(body) {
    const response = await fetch(api, {
      method: body ? 'POST' : 'GET',
      headers: body ? { 'Content-Type': 'application/json' } : {},
      body, keepalive: Boolean(body), signal: AbortSignal.timeout(5000)
    });
    const result = await response.json();
    if (!response.ok) {
      if (response.status === 409) blocked = true;
      throw new Error(result.error || '无法访问本机档案');
    }
    return result;
  }

  // 只有收到原厂枚举后，才能判断存档是否适合当前 GUI
  function checkModel(item) {
    const config = item?.config;
    const model = models.get(config?.model);
    if (!model) throw new Error('当前固件未提供该车型');
    if (config.mode === 'custom') return;
    const expected = window.mib3Profiles.preset(model, config.mode);
    if (config.mode === 'full') {
      window.mib3Profiles.setPower(expected, config.power);
      window.mib3Profiles.setMonitor(expected, config.equipment?.rs ? 'rs' : 'monitor');
    }
    if (config.power !== expected.power ||
        Object.entries(expected.equipment).some(([key, value]) => config.equipment?.[key] !== value)) {
      throw new Error('车型预设与当前固件不一致');
    }
  }

  async function read() {
    try {
      const saved = await request();
      if (saved.disabled) return;
      enabled = true;
      if (saved.profiles.length) store = saved;
    } catch (error) {
      blocked = true;
      status.textContent = '仅本次会话';
      warning('无法读取档案，已暂停保存 · ' + error.message);
    }
  }

  function connect() {
    if (initialized) return;
    initialized = true;
    if (!enabled && !blocked) return;
    document.getElementById('garage').hidden = false;
    try {
      store.profiles.forEach(checkModel);
    } catch (error) {
      store = { version: 1, revision: 0, active: '默认', profiles: [defaults('默认')] };
      blocked = true;
      status.textContent = '仅本次会话';
      warning(error.message + '，原档案已保留，暂停保存');
    }
    render();
    if (store.revision) return current();
  }

  function failed(error) {
    status.textContent = blocked ? '保存已暂停' : '未保存';
    warning(error.message + (blocked ? '，后续更改仅在本页生效，可导出已应用的设置后刷新' : ''));
    if (blocked) render();
  }

  // 高频拖动只提交最新快照，同一时刻最多一个写请求，避免旧值覆盖新值
  async function flush() {
    while (changed && !blocked) {
      changed = false;
      status.textContent = '保存中…';
      const saved = await request(JSON.stringify(store));
      store.revision = saved.revision;
    }
    status.textContent = '已保存到本机';
  }
  function update(kind, patch) {
    if (!initialized || busy || (!enabled && !blocked)) return;
    const entry = current();
    Object.assign(entry[kind], patch);
    if (patch.ambientColor || patch.ambientContour) entry.mmi.ambientProfile = 1;
    // 冲突仅暂停写盘，导出仍应包含本页后续调整的车辆与 MMI 偏好
    if (blocked) return;
    changed = true;
    if (!writing) {
      warning('');
      writing = flush().catch(failed).finally(() => { writing = null; });
    }
  }

  // 切换、重置和导入均等待服务端完成校验与落盘，失败时保持当前车辆
  async function commit(edit, reload = true) {
    if (busy || blocked) return;
    busy = true;
    byId('controls').disabled = true;
    warning('');
    try {
      await writing;
      if (blocked) return;
      const next = structuredClone(store);
      const index = next.profiles.findIndex(item => item.name === next.active);
      edit(next, index);
      status.textContent = '保存中…';
      store = await request(JSON.stringify(next));
      render();
      if (reload) activate(current());
    } catch (error) {
      selector.value = store.active;
      failed(error);
    } finally {
      busy = false;
      byId('controls').disabled = false;
    }
  }
  async function apply(config, reset = false) {
    if (busy) return;
    if (!enabled && !blocked) {
      activate({ ...defaults('默认'), config });
      return;
    }
    if (reset && !confirm('恢复当前档案的默认车辆和个性化设置？其他档案不会改变')) return;
    function edit(next, index) {
      next.profiles[index] = reset ? defaults(next.active) : { ...next.profiles[index], config };
    }
    if (!blocked) await commit(edit);
    if (blocked) {
      // 本次“应用”也可能是首次发现版本冲突的操作，界面与导出共用同一份本地快照
      edit(store, store.profiles.indexOf(current()));
      activate(current());
    }
  }
  function discardDraft() {
    return !isDirty() || confirm('还有未应用的车辆配置，放弃这些修改并继续？');
  }
  selector.addEventListener('change', () => {
    const name = selector.value;
    selector.value = store.active;
    if (discardDraft()) commit(next => { next.active = name; });
  });

  function askName(title, suggested, description, action) {
    naming = action;
    byId('title').textContent = title;
    byId('description').textContent = description;
    nameInput.value = suggested;
    nameInput.setCustomValidity('');
    dialog.showModal();
    nameInput.select();
  }
  nameInput.addEventListener('input', () => nameInput.setCustomValidity(''));
  byId('cancel').addEventListener('click', () => dialog.close());
  dialog.querySelector('form').addEventListener('submit', event => {
    event.preventDefault();
    const name = nameInput.value.trim();
    if (!name || store.profiles.some(item => item.name === name)) {
      nameInput.setCustomValidity(name ? '该档案名称已使用，请换一个名称' : '请输入档案名称');
      nameInput.reportValidity();
      return;
    }
    dialog.close();
    naming(name);
  });
  function add(entry, name) {
    commit(next => {
      next.active = name;
      next.profiles.push({ ...entry, name });
    });
  }
  byId('new').addEventListener('click', () => {
    askName('另存为新档案', '', '保存当前面板配置与偏好，并切换到新档案', name => {
      add({ ...current(), config: readDraft() }, name);
    });
  });
  byId('rename').addEventListener('click', () => {
    askName('重命名档案', store.active, '仅修改当前档案名称', name => commit((next, index) => {
      next.active = name;
      next.profiles[index].name = name;
    }, false));
  });
  byId('delete').addEventListener('click', () => {
    if (!confirm('删除档案“' + store.active + '”并切换车辆？未应用的修改也会丢失，删除后无法恢复')) return;
    commit((next, index) => {
      next.profiles.splice(index, 1);
      next.active = next.profiles[0].name;
    });
  });

  byId('export').addEventListener('click', () => {
    const json = JSON.stringify({ version: 1, profile: current() }, null, 2);
    const url = URL.createObjectURL(new Blob([json], { type: 'application/json' }));
    const link = document.createElement('a');
    link.download = 'MIB3-' + current().name.replace(/[\\/:*?"<>|]/g, '_') + '.json';
    link.href = url;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    if (isDirty()) warning('已导出当前已应用的档案，不含未应用的修改');
  });
  byId('import').addEventListener('click', () => byId('file').click());
  byId('file').addEventListener('change', async event => {
    const file = event.target.files[0];
    event.target.value = '';
    if (!file) return;
    try {
      if (!file.size || file.size > 65536) throw new Error('请选择不超过 64 KiB 的非空 JSON 档案');
      const data = JSON.parse(await file.text());
      if (data?.version !== 1 || Object.keys(data).length !== 2 ||
          typeof data.profile?.name !== 'string' || !data.profile.name.trim() || data.profile.name.length > 32) {
        throw new Error('请使用模拟器导出的单个车辆档案');
      }
      checkModel(data.profile);
      if (discardDraft()) askName('导入车辆档案', data.profile.name, '将新增档案并切换车辆，不会覆盖原档案',
        name => add(data.profile, name));
    } catch (error) {
      warning(error instanceof SyntaxError ? '导入失败，文件不是有效的 JSON' : '导入失败 · ' + error.message);
    }
  });

  return { read, connect, apply, current, update,
    vehicle(key, value) {
      if (vehicleKeys.has(key)) update('vehicle', { [key]: value });
    }
  };
};
