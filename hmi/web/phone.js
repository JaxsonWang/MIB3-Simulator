// 会话内的虚拟手机，与原厂电话页共用一份状态，不接入蓝牙、麦克风或真实通信服务
(() => {
  const device = {
    connected: false, deviceName: 'MMI Phone', battery: 85, signal: 4,
    contacts: ['林晓', '陈默', '周雨', '顾言'].map((name, i) => ({
      id: String(i + 1), name, number: '555010' + (i + 1)
    })),
    call: null, history: [], messages: []
  };
  const listeners = new Set();
  let serial = 0;
  let callTimer;
  function publish() {
    const value = { ...device };
    for (const notify of listeners) notify(value);
    return true;
  }

  function person(number) {
    if (typeof number !== 'string' || !/^\+?[\d*#]{1,20}$/.test(number)) return null;
    const contact = device.contacts.find(item => item.number === number);
    return { name: contact?.name || '未知联系人', number };
  }

  function begin(number, direction) {
    const target = person(number);
    if (!target || !device.connected || device.call) return false;
    const outgoing = direction === 'outgoing';
    device.call = {
      id: String(++serial), ...target, direction, startedAt: 0, muted: false,
      status: outgoing ? 'dialing' : 'ringing'
    };
    window.mib3Media.interrupt();
    callTimer = outgoing ? setTimeout(answer, 1500) : setTimeout(() => finish('missed'), 30000);
    return publish();
  }

  function answer() {
    if (!device.call || device.call.status === 'active') return false;
    clearTimeout(callTimer);
    device.call = { ...device.call, status: 'active', startedAt: Date.now() };
    return publish();
  }

  function elapsed(call) {
    return call.startedAt ? Math.max(0, Math.floor((Date.now() - call.startedAt) / 1000)) : 0;
  }

  function finish(reason) {
    const call = device.call;
    if (!call) return false;
    clearTimeout(callTimer);
    const result = call.startedAt ? 'answered' : call.direction === 'outgoing' ? 'cancelled' : reason;
    const { id, name, number, direction } = call;
    device.history = [{
      id, name, number, direction, result, duration: elapsed(call), time: Date.now()
    }, ...device.history.slice(0, 49)];
    device.call = null;
    window.mib3Media.resume();
    return publish();
  }

  const api = window.mib3Phone = {
    subscribe(notify) {
      listeners.add(notify);
      notify({ ...device });
      return () => listeners.delete(notify);
    },
    connect() {
      if (device.connected) return false;
      device.connected = true;
      return publish();
    },
    disconnect() {
      if (!device.connected) return false;
      device.connected = false;
      return device.call ? finish('missed') : publish();
    },
    incoming: number => begin(number, 'incoming'),
    dial: number => begin(number, 'outgoing'),
    answer: () => device.call?.status === 'ringing' && answer(),
    reject: () => device.call?.status === 'ringing' && finish('rejected'),
    hangup: () => finish('rejected'),
    mute(muted) {
      if (device.call?.status !== 'active' || typeof muted !== 'boolean') return false;
      device.call = { ...device.call, muted };
      return publish();
    },
    receive(number, message) {
      const sender = person(number);
      if (!device.connected || !sender || typeof message !== 'string' || !message.trim() || message.length > 160) {
        return false;
      }
      device.messages = [{
        id: String(++serial), ...sender, text: message.trim(), time: Date.now(), read: false
      }, ...device.messages.slice(0, 49)];
      return publish();
    },
    read(id) {
      if (!device.connected || !device.messages.some(item => item.id === id && !item.read)) return false;
      device.messages = device.messages.map(item => item.id === id ? { ...item, read: true } : item);
      return publish();
    }
  };

  // 工具栏提供模拟事件入口，通话和短信提醒放在 MMI 显示区域以兼容全屏
  const panel = document.getElementById('phone');
  const overlay = document.getElementById('phone-overlay');
  const ui = id => document.getElementById('phone-' + id);
  const handset = `<svg viewBox="0 0 24 24" aria-hidden="true">
    <path d="M5 3h3l2 5-2.5 2a14 14 0 0 0 6.5 6.5l2-2.5 5 2v3q0 2-2 2A17 17 0 0 1 3 5q0-2 2-2Z"/>
  </svg>`;
  panel.innerHTML = `
    <div class="ph-device">
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <rect x="5" y="2" width="14" height="20" rx="3"/><path d="M10 5h4m-3 14h2"/>
      </svg>
      <div><strong>MMI Phone</strong><div id="phone-status" role="status"></div></div>
      <button id="phone-connect"></button>
    </div>
    <p class="note">仅模拟蓝牙、通话和短信，不读取手机数据或拨打真实号码</p>
    <fieldset id="phone-controls">
      <div class="ph-levels">
        <label>电量 <output id="phone-battery-level"></output>
          <input type="range" aria-label="手机电量" id="phone-battery" min="0" max="100"></label>
        <label>信号 <output id="phone-signal-level"></output>
          <input type="range" aria-label="手机信号" id="phone-signal" min="0" max="5"></label>
      </div>
      <label class="field">模拟联系人<select id="phone-source"></select></label>
      <input type="text" id="phone-text" aria-label="模拟短信内容" maxlength="160" autocomplete="off"
        value="我已经到了，在门口等你" placeholder="输入模拟短信内容">
      <div class="ph-events">
        <button id="phone-incoming">${handset}模拟来电</button>
        <button id="phone-receive"><svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M5 4h14q2 0 2 2v10q0 2-2 2H9l-6 4V6q0-2 2-2Zm3 5h8m-8 4h5"/></svg>模拟短信</button>
      </div>
      <div class="choices ph-tabs" role="group" aria-label="虚拟手机应用">
        <button data-view="contacts">联系人</button><button data-view="dial">拨号</button>
        <button data-view="history">记录</button><button data-view="messages">短信</button>
      </div>
      <div id="phone-list"></div>
      <div id="phone-pad" hidden>
        <div class="ph-number"><input type="text" id="phone-number" inputmode="tel" maxlength="21"
          aria-label="模拟电话号码" placeholder="输入模拟号码" autocomplete="off">
          <button id="phone-backspace" aria-label="退格">⌫</button></div>
        <div class="ph-keys">${Array.from('123456789*0#', digit => `<button>${digit}</button>`).join('')}</div>
        <button id="phone-dial">${handset}模拟拨号</button>
      </div>
    </fieldset>`;
  overlay.innerHTML = `
    <section id="phone-call" aria-label="模拟通话" hidden>
      <div class="ph-party"><div class="ph-mark">${handset}</div>
        <div><strong id="phone-caller"></strong><div id="phone-caller-number"></div></div>
        <span id="phone-phase" role="status"></span><span id="phone-time"></span>
      </div>
      <div class="ph-events">
        <button id="phone-answer">接听</button><button id="phone-reject">拒接</button>
        <button id="phone-mute">静音</button><button id="phone-hangup">挂断</button>
      </div>
    </section>
    <button id="phone-notice" hidden><strong role="status"></strong><span></span></button>`;
  for (const { name, number } of device.contacts) ui('source').add(new Option(name + ' · ' + number, number));
  const results = { missed: '未接', rejected: '已拒接', cancelled: '已取消' };
  let view = 'contacts';
  let lastNotice;
  let noticeTimer;
  let clock;
  const duration = seconds => [Math.floor(seconds / 60), seconds % 60].map(v => String(v).padStart(2, '0')).join(':');
  const time = value => new Date(value).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });

  function renderList() {
    const unread = device.messages.filter(item => !item.read).length;
    for (const button of panel.querySelectorAll('[data-view]')) {
      button.setAttribute('aria-pressed', String(button.dataset.view === view));
      if (button.dataset.view === 'messages') button.textContent = unread ? '短信 ' + unread : '短信';
    }
    ui('pad').hidden = view !== 'dial';
    ui('list').hidden = view === 'dial';
    if (view === 'dial') return;
    const items = device[view];
    ui('list').textContent = items.length ? '' : view === 'messages' ? '暂无短信' : '暂无通话记录';
    for (const item of items) {
      const row = document.createElement('button');
      row.innerHTML = '<span><strong></strong><small></small></span>';
      row.querySelector('strong').textContent = item.name;
      if (view === 'messages') {
        row.classList.toggle('ph-unread', !item.read);
        row.querySelector('strong').textContent += ' · ' + time(item.time) + (item.read ? ' · 已读' : ' · 未读');
        row.querySelector('small').textContent = item.text;
        row.addEventListener('click', () => api.read(item.id));
      } else {
        let text = item.number;
        if (view === 'history') {
          const detail = item.result === 'answered'
            ? (item.direction === 'incoming' ? '接听 ' : '拨出 ') + duration(item.duration) : results[item.result];
          text += ' · ' + detail + ' · ' + time(item.time);
        }
        row.querySelector('small').textContent = text;
        row.insertAdjacentHTML('beforeend', handset);
        row.setAttribute('aria-label', '模拟拨号 ' + item.name + ' ' + text);
        row.disabled = Boolean(device.call);
        row.addEventListener('click', () => api.dial(item.number));
      }
      ui('list').append(row);
    }
  }

  function updateDial() {
    ui('dial').disabled = Boolean(device.call) || !person(ui('number').value);
    ui('backspace').disabled = !ui('number').value;
  }

  // 呼叫计时仅刷新文本，避免每秒重建原厂列表或中断输入
  function renderCall(call) {
    clearInterval(clock);
    ui('call').hidden = !call;
    if (!call) return;
    const incoming = call.status === 'ringing';
    const active = call.status === 'active';
    ui('caller').textContent = call.name;
    ui('caller-number').textContent = call.number;
    ui('phase').textContent = incoming ? '模拟来电' : active ? '通话中' : '模拟呼出中';
    ui('answer').hidden = ui('reject').hidden = !incoming;
    ui('mute').hidden = !active;
    ui('mute').setAttribute('aria-pressed', String(call.muted));
    ui('mute').textContent = call.muted ? '取消静音' : '静音';
    ui('hangup').hidden = incoming;
    ui('time').hidden = !active;
    if (active) {
      const tick = () => { ui('time').textContent = duration(elapsed(call)); };
      tick();
      clock = setInterval(tick, 1000);
    }
  }

  function dismissNotice() {
    clearTimeout(noticeTimer);
    ui('notice').hidden = true;
    overlay.hidden = !device.call;
  }

  function render() {
    ui('status').textContent = device.connected ? '已连接' : '未连接';
    ui('connect').textContent = device.connected ? '断开' : '连接';
    ui('controls').disabled = !device.connected;
    ui('incoming').disabled = Boolean(device.call);
    for (const field of ['battery', 'signal']) {
      ui(field).value = device[field];
      ui(field + '-level').textContent = device[field] + (field === 'battery' ? '%' : ' / 5');
    }
    renderList();
    renderCall(device.call);
    updateDial();
    const latest = device.messages[0];
    if (!device.connected || latest?.read) dismissNotice();
    else if (latest && latest.id !== lastNotice) {
      lastNotice = latest.id;
      ui('notice').querySelector('strong').textContent = latest.name + ' · 新短信';
      ui('notice').querySelector('span').textContent = latest.text;
      ui('notice').hidden = false;
      clearTimeout(noticeTimer);
      noticeTimer = setTimeout(dismissNotice, 6000);
    }
    overlay.hidden = !device.call && ui('notice').hidden;
  }

  ui('connect').onclick = () => device.connected ? api.disconnect() : api.connect();
  for (const field of ['battery', 'signal']) {
    ui(field).oninput = () => { device[field] = ui(field).valueAsNumber; publish(); };
  }
  ui('incoming').onclick = () => api.incoming(ui('source').value);
  ui('text').oninput = () => { ui('receive').disabled = !ui('text').value.trim(); };
  ui('receive').onclick = () => api.receive(ui('source').value, ui('text').value);
  for (const button of panel.querySelectorAll('[data-view]')) {
    button.onclick = () => { view = button.dataset.view; renderList(); };
  }
  ui('number').oninput = updateDial;
  ui('backspace').onclick = () => { ui('number').value = ui('number').value.slice(0, -1); updateDial(); };
  for (const button of panel.querySelectorAll('.ph-keys button')) {
    button.onclick = () => {
      if (ui('number').value.length < ui('number').maxLength) ui('number').value += button.textContent;
      updateDial();
    };
  }
  ui('dial').onclick = () => api.dial(ui('number').value);
  ui('notice').onclick = async () => {
    if (document.fullscreenElement) await document.exitFullscreen();
    if (panel.hidden) document.querySelector('[data-pane="phone"]').click();
    view = 'messages';
    api.read(lastNotice);
    ui('list').scrollIntoView({ block: 'nearest' });
  };
  ui('answer').onclick = api.answer;
  ui('reject').onclick = api.reject;
  ui('hangup').onclick = api.hangup;
  ui('mute').onclick = () => api.mute(!device.call.muted);
  window.addEventListener('pagehide', () => {
    clearTimeout(callTimer);
    clearInterval(clock);
    dismissNotice();
    if (device.call) finish('missed');
  });
  api.subscribe(render);
})();
