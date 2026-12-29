// 播放器由宿主页持有，切换车型只替换 MMI，不会中断音频或重新申请文件权限
(() => {
  const ui = name => document.getElementById('music-' + name);
  const audio = ui('audio');
  const list = ui('queue');
  const files = ui('files');
  const artFile = ui('art-file');
  const cover = ui('art').querySelector('img');
  const listeners = new Set();
  const queue = [];
  let tracks = [];
  let current = null;
  let source = '';
  let interrupted = '';
  let error = '';
  let serial = 0;
  let pickingFor = null;
  let reading = false;
  audio.volume = 0.5;

  function clock(value) {
    const seconds = Math.floor(value);
    return Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
  }

  function state() {
    return {
      tracks, index: queue.indexOf(current), playing: !audio.paused && !audio.ended && !audio.error,
      position: audio.currentTime, duration: Number.isFinite(audio.duration) ? audio.duration : 0,
      volume: audio.volume, error
    };
  }

  function publish() {
    const info = state();
    const label = info.playing ? '暂停' : '播放';
    if (ui('play').title !== label) {
      ui('play').title = label;
      ui('play').setAttribute('aria-label', label);
      ui('play').querySelector('path').setAttribute('d', info.playing
        ? 'M6 5h3v14H6zM15 5h3v14h-3z' : 'M6 4v16l14-8z');
    }
    ui('position').textContent = clock(info.position);
    ui('duration').textContent = clock(info.duration);
    ui('seek').disabled = !info.duration;
    ui('seek').max = info.duration;
    ui('seek').value = info.position;
    ui('seek').setAttribute('aria-valuetext', clock(info.position) + ' / ' + clock(info.duration));
    ui('volume').value = Math.round(audio.volume * 100);
    ui('level').value = ui('volume').value + '%';
    ui('error').hidden = !error;
    if (ui('error').textContent !== error) ui('error').textContent = error;
    for (const notify of listeners) notify(info);
  }

  function warning(message) {
    ui('warning').textContent = message;
    ui('warning').hidden = !message;
  }

  // 公开快照不含 File 或音频 URL，时间更新复用同一个曲目数组
  function updateQueue() {
    tracks = queue.map(({ id, title, artist, album, cover }) => ({ id, title, artist, album, cover }));
    const title = current?.title || '尚未选择音乐';
    ui('title').textContent = title;
    ui('title').title = title;
    ui('artist').textContent = current?.artist || '';
    ui('album').textContent = current?.album || '';
    ui('art').disabled = !current;
    ui('change-art').hidden = !current;
    const image = current?.cover;
    if (image && cover.getAttribute('src') !== image) cover.src = image;
    if (!image) cover.removeAttribute('src');
    cover.hidden = !image;
    ui('art').querySelector('svg').toggleAttribute('hidden', Boolean(image));
    ui('play').disabled = !current;
    ui('prev').disabled = ui('next').disabled = queue.length < 2;
    ui('clear').disabled = !queue.length;
    ui('count').textContent = queue.length;
    queue.forEach((item, i) => {
      const row = item.row;
      row.querySelector('small').textContent = String(i + 1).padStart(2, '0');
      row.querySelector('span').textContent = item.title;
      row.firstElementChild.title = item.title;
      row.firstElementChild.setAttribute('aria-current', String(item === current));
      row.lastElementChild.setAttribute('aria-label', '移除 ' + item.title);
    });
    publish();
  }

  // 仅恢复本次通话暂停的同一音源，用户手动控制、清空或换曲会取消恢复
  function interrupt() {
    interrupted = state().playing ? source : '';
    if (interrupted) audio.pause();
  }

  function resume() {
    const previous = interrupted;
    interrupted = '';
    if (previous && previous === source && audio.paused && !audio.error && !audio.ended) play();
  }

  function pause() {
    interrupted = '';
    audio.pause();
  }

  async function play() {
    interrupted = '';
    if (!current) return;
    if (audio.error) audio.load();
    const requested = source;
    error = '';
    try {
      await audio.play();
    } catch (reason) {
      if (requested !== source || reason.name === 'AbortError') return;
      error = reason.name === 'NotAllowedError' ? '请点击播放按钮以允许浏览器播放' : '无法播放此文件，请检查格式或重新选择';
    }
    publish();
  }

  function load(item, autoPlay) {
    pause();
    if (source) URL.revokeObjectURL(source);
    current = item;
    error = '';
    source = item ? URL.createObjectURL(item.file) : '';
    if (source) audio.src = source;
    else audio.removeAttribute('src');
    audio.load();
    updateQueue();
    if (item && autoPlay) play();
  }

  function select(index) {
    if (!Number.isInteger(index) || !queue[index]) return;
    if (queue[index] === current) play();
    else load(queue[index], true);
  }

  function move(offset) {
    if (queue.length > 1) select((queue.indexOf(current) + offset + queue.length) % queue.length);
  }

  function release(item) {
    if (pickingFor === item) pickingFor = null;
    item.row.remove();
  }

  function remove(item) {
    const index = queue.indexOf(item);
    queue.splice(index, 1);
    release(item);
    if (current === item) load(queue[Math.min(index, queue.length - 1)] || null, !audio.paused);
    else updateQueue();
  }

  function clear() {
    queue.splice(0).forEach(release);
    warning('');
    load(null, false);
  }

  async function setCover(item, file) {
    const request = ++item.artVersion;
    try {
      const thumbnail = await window.mib3Tags.thumbnail(file);
      if (!queue.includes(item) || item.artVersion !== request) return;
      item.cover = thumbnail;
      updateQueue();
    } catch (reason) {
      if (!queue.includes(item) || item.artVersion !== request) return;
      warning(reason instanceof DOMException ? '无法读取封面，请重新选择图片' : reason.message);
    }
  }

  // 序列化标签解析，避免同时解码多张大封面。用户自选的图片优先于异步返回的内嵌图
  async function readTags() {
    if (reading) return;
    reading = true;
    try {
      let item;
      while ((item = queue.find(entry => !entry.read))) {
        item.read = true;
        try {
          const { art, ...tags } = await window.mib3Tags.read(item.file);
          if (!queue.includes(item)) continue;
          Object.assign(item, tags);
          updateQueue();
          if (art && !item.artVersion) await setCover(item, art);
        } catch {
          if (queue.includes(item)) warning('部分音频标签读取失败，已使用文件名');
        }
      }
    } finally {
      reading = false;
    }
  }

  function append(file) {
    const row = document.createElement('li');
    row.innerHTML = '<button type="button"><small></small><span></span></button>' +
      '<button type="button" title="移除"><svg viewBox="0 0 24 24" aria-hidden="true">' +
      '<path d="M6 6l12 12M6 18 18 6"/></svg></button>';
    const item = {
      id: String(++serial), file, row, title: file.name.replace(/\.[^.]+$/, '') || file.name,
      artist: '', album: '', cover: '', artVersion: 0, read: false
    };
    row.firstElementChild.addEventListener('click', () => select(queue.indexOf(item)));
    row.lastElementChild.addEventListener('click', () => remove(item));
    queue.push(item);
    list.append(row);
  }

  files.addEventListener('change', () => {
    const initial = queue.length;
    let rejected = 0;
    for (const file of files.files) {
      if (queue.length >= 100 || !file.size ||
          !(file.type.startsWith('audio/') || /\.(mp3|flac|wav|ogg|m4a|opus|aac)$/i.test(file.name))) {
        rejected++;
      } else append(file);
    }
    files.value = '';
    warning(rejected ? `跳过 ${rejected} 个文件，仅支持非空音频，队列最多 100 首` : '');
    if (!initial && queue.length) load(queue[0], false);
    else updateQueue();
    readTags();
  });
  artFile.addEventListener('change', () => {
    const file = artFile.files[0];
    artFile.value = '';
    warning('');
    if (file && pickingFor) setCover(pickingFor, file);
    pickingFor = null;
  });

  window.mib3Media = {
    subscribe(notify) {
      listeners.add(notify);
      notify(state());
      return () => listeners.delete(notify);
    },
    select, play, pause, interrupt, resume, toggle: () => audio.paused ? play() : pause(),
    previous: () => move(-1), next: () => move(1), pick: () => files.click(),
    seek(seconds) {
      if (Number.isFinite(seconds) && Number.isFinite(audio.duration)) {
        interrupted = '';
        audio.currentTime = Math.min(audio.duration, Math.max(0, seconds));
        publish();
      }
    },
    setVolume(value) {
      if (Number.isFinite(value)) audio.volume = Math.min(1, Math.max(0, value));
    }
  };
  const api = window.mib3Media;
  ui('art').addEventListener('click', () => {
    pickingFor = current;
    artFile.click();
  });
  ui('change-art').addEventListener('click', () => ui('art').click());
  ui('add').addEventListener('click', api.pick);
  ui('play').addEventListener('click', api.toggle);
  ui('prev').addEventListener('click', api.previous);
  ui('next').addEventListener('click', api.next);
  ui('clear').addEventListener('click', clear);
  ui('seek').addEventListener('input', event => api.seek(event.target.valueAsNumber));
  ui('volume').addEventListener('input', event => api.setVolume(event.target.valueAsNumber / 100));
  for (const type of ['loadedmetadata', 'durationchange', 'play', 'pause', 'timeupdate', 'volumechange']) {
    audio.addEventListener(type, publish);
  }
  audio.addEventListener('ended', () => {
    if (!audio.ended) return;
    if (queue.indexOf(current) + 1 < queue.length) api.next();
    else publish();
  });
  audio.addEventListener('error', () => {
    if (!audio.error || !source) return;
    error = '无法播放此文件，请检查格式或重新选择';
    publish();
  });
  window.addEventListener('pagehide', event => {
    if (event.persisted) pause();
    else {
      listeners.clear();
      clear();
    }
  });
  updateQueue();
})();
