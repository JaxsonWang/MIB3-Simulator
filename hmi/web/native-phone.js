// 仅为 4420 的电话、通讯录和信息服务提供本次会话中的虚拟手机数据
window.installNativePhone = function (load, localStream) {
  const phone = parent.mib3Phone;
  const Subject = load('C05f').a;
  const of = load('ROBh').a;
  const map = load('YtkY').a;
  const delay = load('BwBJ').a;
  const calls = load('YEFf').c;
  const bluetooth = load('J7Kz').a;
  const messaging = load('AGsL').a;
  const book = load('6xFL');
  const phones = new Subject([]);
  const devices = new Subject([]);
  const links = new Subject([]);
  const recent = new Subject([]);
  const contacts = new Subject([]);
  const profile = new Subject(null);
  const accounts = new Subject([]);
  const inbox = new Subject(null);
  const messages = new Subject([]);
  const node = {
    id: 'offline', type: load('vSuY').f.CLASSIC, name: 'MMI Simulator',
    isActive: true, isAudioPlayerActive: true, isVisible: false, isInquiryActive: false
  };
  localStream(load('2DZl').a, 'devices$', links);
  localStream(bluetooth, 'nodes$', [node]);
  localStream(bluetooth, 'allPairings$', []);
  localStream(bluetooth, 'initialized$', true);
  localStream(bluetooth, 'devices$', devices);
  localStream(bluetooth, 'connectedDevices$', devices);
  bluetooth.prototype.searchForDevices = function () {
    this.nodes$.next([{ ...node, isInquiryActive: true }]);
    this.nodes$.next([node]);
    return Promise.resolve();
  };

  localStream(calls, 'initialized$', true);
  calls.prototype.subscribeToGroupedRecentCalls$ = function () {
    this.groupedRecentCalls$ = recent.pipe(delay(0));
    this.deviceName$ = phones.pipe(map(list => list.focusDevice?.name || ''));
    phones.pipe(load('kuMc').a(this.destroyed$$)).subscribe(list => {
      this.phoneDevices = list;
      this.focusDeviceId = list.focusDevice?.id;
      this.phones$$.next(list);
    });
    this.recentCalls$ = recent;
  };
  calls.prototype.initSubscriptions = function () {};
  calls.prototype.dialNumber = number => Promise.resolve(phone.dial(number));
  calls.prototype.callContact = (contact, index) => Promise.resolve(phone.dial(contact.phoneNumberList[index]?.number));
  calls.prototype.deleteMissedCalls = () => Promise.resolve();
  calls.prototype.getGroupedRecentCall$ = id => of(recent.value.find(item => item.id === id));
  calls.prototype.getBluetoothDeviceOfFocusedPhone$ = () => devices.pipe(map(list => list[0]));

  const input = load('u0hB').c;
  // 车机的通用文字输入后台离线，只有本机电话页的数字键盘具备输入环境
  const available = of(true);
  Object.defineProperty(input.prototype, 'initialized$', {
    set(original) {
      Object.defineProperty(this, 'initialized$', {
        get() {
          return location.hash === '#/main/phone/main' ? available : original;
        }
      });
    }
  });
  const originalField = input.prototype.getInputField;
  const update = input.prototype.updateInputField;
  let numberField;
  input.prototype.getInputField = function (name, contextId, text = '') {
    if (name !== 'dial-number') return originalField.apply(this, arguments);
    numberField = new Subject({
      id: 'local-number', name, contextId, text, cursorPosition: text.length, active: true, previousText: '',
      alternativeCandidates: [], transliterations: [], unconfirmedIndices: [0, 0]
    });
    return numberField;
  };
  input.prototype.updateInputField = function (patch, id) {
    if (id !== 'local-number') return update.call(this, patch, id);
    const current = numberField.value;
    const start = current.cursorPosition;
    const previousText = current.text;
    const left = previousText.slice(0, start);
    const right = previousText.slice(start);
    const action = patch.inputAction;
    let text = patch.inputContent?.text ?? previousText;
    let cursorPosition = patch.inputContent?.cursorPosition ?? start;
    if (action?.inputType === 'INSERT') {
      text = left + action.inputString + right;
      cursorPosition += action.inputString.length;
    } else if (action?.inputType === 'DELETE') {
      text = left.slice(0, -1) + right;
      cursorPosition = Math.max(0, start - 1);
    } else if (action?.inputType === 'CLEAR') {
      text = '';
      cursorPosition = 0;
    } else if (action?.inputType === 'REPLACE') {
      text = action.inputString;
      cursorPosition = text.length;
    }
    if (/^\+?[0-9*#]{0,20}$/.test(text)) {
      numberField.next({ ...current, text, previousText, cursorPosition });
    }
    return Promise.resolve();
  };
  const addressbook = book.a.prototype;
  addressbook.checkAllResourcesInitialized = function () {
    this.initialized$ = of(true);
  };
  addressbook.subscribeToResources = function () {
    this.profiles$ = profile.pipe(map(item => item ? [item] : []));
    this.focusDeviceProfileWithReload$ = profile;
    this.publicProfile$ = of(null);
    this.profileConfidentialModeActive$ = of(false);
    this.state$ = profile.pipe(map(item => item ? book.b.HasContacts : book.b.NotAvailable));
    this.publicProfileState$ = of(book.b.Empty);
    this.operations$ = of([]);
    this.favorites$$.next([]);
  };
  addressbook.getCurrentFocusDeviceProfile = () => profile.value;
  addressbook.contacts$ = requests => load('HM3f').b(requests, contacts).pipe(
    delay(0), map(([request, items]) => ({
      request, data: items.slice(request.offset, request.offset + request.limit),
      paging: { startIndex: request.offset, total: items.length }, containsDeletableContacts: false
    })));
  addressbook.contact$ = id => contacts.pipe(map(items => items.find(item => item.id === id)));

  localStream(messaging, 'accounts$', accounts);
  localStream(messaging, 'initialized$', true);
  const sms = messaging.prototype;
  sms.account$ = () => accounts.pipe(map(items => items[0]));
  sms.folder$ = () => inbox;
  sms.message$ = id => messages.pipe(map(items => items.find(item => item.id === id)));
  sms.content$ = id => messages.pipe(map(items => items.find(item => item.id === id)?.content));
  const page = (items, range) => {
    const offset = range?.offset || 0;
    const limit = range?.limit ?? items.length;
    return { data: items.slice(offset, offset + limit), total: items.length, requestedOffset: offset, requestedLimit: limit };
  };
  load('d3LF').a.prototype.hasNewMessages = () => inbox.pipe(map(item => !!item?.unreadCount));
  sms.getFoldersFor$ = (account, folder, range) => inbox.pipe(map(item =>
    page(!folder && item ? [item.parentFolder, item] : [], range)));
  sms.getMessagesFor$ = function (folder, range) {
    return messages.pipe(map(items => {
      const data = page(items, range);
      this._folderMessagesSnapshot = { folderId: folder.id, messages: data.data.map(item => item.id), offset: data.requestedOffset };
      return data;
    }));
  };
  load('rJ2r').e.prototype.markAsRead = item => of(phone.read(item.id));

  let previous;
  function sync(state) {
    const { connected, deviceName, battery, signal } = state;
    const device = { id: 'offline', name: deviceName, uri: '/offline/device', batteryLevel: battery };
    const handset = {
      id: 'phone', uri: '/offline/phone', name: deviceName, device, isVisible: true,
      isCallPossible: true, isConfidentialModeActive: false, isPrioritized: true,
      signalStrength: signal * 20, connectionState: 'ATTACHED', registrationState: 'REGISTERED'
    };
    const account = {
      id: 'sms', name: deviceName, device, uri: '/offline/sms',
      accountType: 'SMS', state: 'AVAILABLE', sendSupport: false, inboxSyncState: 'IDLE'
    };
    // 已读回执可以在本次推送中同步触发第二次状态更新
    const old = previous;
    previous = state;
    const link = !old || connected !== old.connected;
    if (link || battery !== old.battery || signal !== old.signal) {
      devices.next(connected ? [{
        ...device, isTrusted: true, nodes: [node], connectionState: 'CONNECTED',
        connectedServices: ['TELEPHONY_HFP', 'ADDRESSBOOK', 'MAP'], offeredServices: ['TELEPHONY_HFP']
      }] : []);
      links.next(connected ? [{ ...device, bluetoothDevice: devices.value[0] }] : []);
      phones.next(connected ? Object.assign([handset], { focusDevice: handset }) : []);
      if (connected) document.documentElement.style.setProperty('--phone-battery', '"' + battery + '%"');
      else document.documentElement.style.removeProperty('--phone-battery');
    }
    if (link) {
      profile.next(connected ? {
        id: 'contacts', name: deviceName, profileId: 1, device, state: 'COMPLETE',
        favorites: [], usedContacts: state.contacts.length, viewsContainingDeletableContacts: []
      } : null);
      contacts.next(connected ? Array.from(state.contacts, item => ({
        id: item.id, name: item.name, firstName: item.name, uri: '/offline/contacts/' + item.id,
        profile: profile.value, phoneNumberList: [{ number: item.number, type: 'MOBILE' }]
      })) : []);
      accounts.next(connected ? [account] : []);
    }
    if (link || state.history !== old.history) {
      // 原厂列表会检查数组所属窗口，需在 MMI 页面中构造通话记录
      recent.next(connected ? Array.from(state.history, item => {
        const type = item.direction === 'outgoing' ? 'DIALED' : item.result === 'answered' ? 'RECEIVED' : 'MISSED';
        const number = { type, phoneNumber: item.number, phoneNumberType: 'MOBILE', timestamp: new Date(item.time) };
        return { ...number, id: item.id, name: item.name, phoneDevice: handset, entries: [number] };
      }) : []);
    }
    if (link || state.messages !== old.messages) {
      const folder = {
        id: 'inbox', account, name: '收件箱', folderType: 'INBOX', messageCount: state.messages.length,
        parentFolder: { id: 'root', name: deviceName, folderType: 'ROOT', account },
        unreadCount: state.messages.filter(item => !item.read).length
      };
      inbox.next(connected ? folder : null);
      messages.next(connected ? Array.from(state.messages, item => {
        const sender = { type: 'SENDER', address: item.number, name: item.name, hasPhoneNumbers: true };
        const fields = {
          id: item.id, type: 'SMS', status: item.read ? 'READ' : 'UNREAD', subject: item.text,
          dateTime: new Date(item.time), folder
        };
        return { ...fields, account, sender, recipients: [], content: { ...fields, contacts: [sender], body: item.text } };
      }) : []);
    }
  }
  const unsubscribe = phone.subscribe(sync);
  window.addEventListener('pagehide', event => {
    if (!event.persisted) unsubscribe();
  });
};
