// 4420 播放器适配，队列和播放时钟只由外层页面持有，不访问真实的车机媒体服务
window.installNativeMedia = function (load, usb, types) {
  const media = parent.mib3Media;
  const Source = load('HzcT').a;
  const Subject = load('C05f').a;
  const of = load('ROBh').a;
  const combine = load('HM3f').b;
  const map = load('YtkY').a;
  const delay = load('BwBJ').a;
  const player = load('I7iC').a.prototype;
  const model = load('2A1T');
  const metadata = load('ximB');
  const Entry = load('E10J').a;
  const capability = model.a;
  const playback = model.d;
  const capabilities = [
    capability.DETAILINFOS, capability.PAUSEANDRESUME, capability.PLAYTIME,
    capability.TOTALPLAYTIME, capability.SETCURRENTPLAYTIME,
    capability.PLAYVIEW, capability.SETENTRY
  ];
  const multiple = [...capabilities, capability.SETPLAYLISTENTRYINDEX];
  const current = new Subject(null);
  const queue = new Subject([]);
  const source = new Subject(usb);
  const ready = new Source({
    ...usb, sourceState: types.f.ACTIVE, activationState: types.a.ACTIVE,
    deviceName: '本地音乐', player: { id: 'local-audio' }
  });

  // 让宿主生成的 JPEG 缩略图直接进入图标组件，避免补上车机域名或图标目录
  const images = load('Yi6/').Mb.prototype;
  const icons = load('B3Zb').b.prototype;
  const transform = images.transform;
  const filenameToUri = icons.filenameToUri;
  const thumbnail = value => typeof value === 'string' && value.startsWith('data:image/jpeg;base64,');
  images.transform = function (value) {
    return thumbnail(value) ? value : transform.call(this, value);
  };
  icons.filenameToUri = function (file, category) {
    return thumbnail(file) ? file : filenameToUri.call(this, file, category);
  };

  function describe(track) {
    return {
      id: track.id, type: metadata.B.AUDIO, image: track.cover,
      titleOriginalText: track.title, artistOriginalText: track.artist, albumOriginalText: track.album,
      titleInternationalKey: metadata.s.KEYNOTINTERNATIONALIZED,
      artistInternationalKey: metadata.b.KEYNOTINTERNATIONALIZED,
      albumInternationalKey: metadata.a.KEYNOTINTERNATIONALIZED
    };
  }

  // 原生播放控件只呈现本地播放器具备的功能，不显示车机专用的更多选项
  class LocalPlayer extends model.f {
    hasFunctionality(name) {
      return name === model.c.PLAYVIEWLIST;
    }
  }

  function sync({ tracks, index, playing, position, duration }) {
    const track = tracks[index];
    if (tracks !== queue.value) queue.next(tracks);
    if (!track) {
      if (source.value !== usb) source.next(usb);
      current.next(null);
      return;
    }
    current.next(new LocalPlayer({
      ...describe(track), id: ready.player.id, capabilities: tracks.length > 1 ? multiple : capabilities,
      trackDataState: [metadata.r.DETAILINFOVALID],
      playbackState: playing ? playback.PLAYING : playback.PAUSED,
      currentPlaytime: position, totalPlayTime: duration,
      currentPlayviewListEntryId: track.id, playviewListEntryIndex: index,
      numberOfPlayviewListEntries: tracks.length
    }));
    if (source.value !== ready) source.next(ready);
  }

  player.getPlayer$ = () => current;
  player.skip = direction => direction === load('66tY').a.FORWARD ? media.next() : media.previous();
  player.updatePlaybackState = state => {
    if (state === playback.PLAYING) media.play();
    if (state === playback.PAUSED) media.pause();
  };
  player.setTimePosition = async seconds => media.seek(seconds);
  player.selectTitle = entry => {
    const index = queue.value.findIndex(track => track.id === entry.id);
    if (index >= 0) media.select(index);
    return of(index >= 0);
  };
  // 原厂列表在视图初始化时发起分页请求，同步回包会在从详情返回时早于列表挂载
  player.createPlayviewList$ = requests => combine(requests, queue).pipe(
    delay(0),
    map(([request, tracks]) => ({
      request, paging: { startIndex: request.offset, total: tracks.length },
      data: tracks.slice(request.offset, request.offset + request.limit).map(track => new Entry(describe(track)))
    }))
  );

  // 宿主音频事件在 iframe 的 Angular 区域之外，回到播放器所属区域后再更新界面
  const setup = player.setupCurrentPlayer$;
  let notify = sync;
  player.setupCurrentPlayer$ = function () {
    const zone = this.mediaService.injector.get(load('kZht').z);
    notify = state => zone.run(() => sync(state));
    return setup.call(this);
  };
  const unsubscribe = media.subscribe(state => notify(state));
  window.addEventListener('pagehide', event => {
    if (!event.persisted) unsubscribe();
  });
  return source;
};
