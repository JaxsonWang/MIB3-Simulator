// 从本地 ID3v2.3 / v2.4 读取常用标签，音频解码交给浏览器，不读取整首曲目
(() => {
  const limits = 8 * 1024 * 1024;
  const fields = { TIT2: 'title', TPE1: 'artist', TALB: 'album' };
  const encodings = ['windows-1252', 'utf-16le', 'utf-16be', 'utf-8'];
  const ascii = new TextDecoder('ascii');

  function size(bytes, offset, safe) {
    let value = 0;
    for (const byte of bytes.subarray(offset, offset + 4)) {
      if (safe && byte > 127) return 0;
      value = value * (safe ? 128 : 256) + byte;
    }
    return value;
  }

  function text(bytes) {
    const encoding = bytes[0] === 1 && bytes[1] === 254 ? 'utf-16be' : encodings[bytes[0]];
    if (!encoding) return '';
    return new TextDecoder(encoding).decode(bytes.subarray(1, 4097)).split('\0')[0].trim().slice(0, 200);
  }

  function picture(bytes) {
    const mimeEnd = bytes.indexOf(0, 1);
    if (mimeEnd < 2 || mimeEnd > 64 || !encodings[bytes[0]]) return null;
    const type = ascii.decode(bytes.subarray(1, mimeEnd)).toLowerCase();
    if (!['image/png', 'image/jpeg', 'image/webp'].includes(type)) return null;
    const step = bytes[0] === 1 || bytes[0] === 2 ? 2 : 1;
    for (let i = mimeEnd + 2; i + step < bytes.length; i += step) {
      if (bytes[i] === 0 && (step === 1 || bytes[i + 1] === 0)) {
        return new Blob([bytes.subarray(i + step)], { type });
      }
    }
    return null;
  }

  async function read(file) {
    const head = new Uint8Array(await file.slice(0, 10).arrayBuffer());
    if (ascii.decode(head.subarray(0, 3)) !== 'ID3' || ![3, 4].includes(head[3])) return {};
    const length = size(head, 6, true);
    if (!length || length > limits || length + 10 > file.size || head[5] & 0x80) return {};
    const data = new Uint8Array(await file.slice(10, length + 10).arrayBuffer());
    const v4 = head[3] === 4;
    let offset = 0;
    if (head[5] & 0x40) offset = size(data, 0, v4) + (v4 ? 0 : 4);
    const tags = {};
    for (let frames = 0; frames < 512 && offset + 10 <= length; frames++) {
      const id = ascii.decode(data.subarray(offset, offset + 4));
      const bytes = size(data, offset + 4, v4);
      const flags = data[offset + 9];
      offset += 10;
      if (!bytes || offset + bytes > length) break;
      const payload = data.subarray(offset, offset + bytes);
      offset += bytes;
      // 带压缩、分组等附加字段的帧不按普通文本或图片读取
      if (flags) continue;
      if (Object.hasOwn(fields, id)) {
        const value = text(payload);
        if (value) tags[fields[id]] = value;
      } else if (id === 'APIC' && !tags.art) {
        tags.art = picture(payload);
      }
    }
    return tags;
  }

  // 队列只保留缩略图，用户手动选择与标签内嵌图共用相同限制
  async function thumbnail(blob) {
    if (!['image/png', 'image/jpeg', 'image/webp'].includes(blob.type) || !blob.size || blob.size > limits) {
      throw new Error('请选择不超过 8 MB 的 JPG、PNG 或 WebP 图片');
    }
    const bitmap = await createImageBitmap(blob, { resizeWidth: 480, resizeQuality: 'high' });
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 480;
    const side = Math.min(bitmap.width, bitmap.height);
    try {
      canvas.getContext('2d').drawImage(bitmap, (bitmap.width - side) / 2, (bitmap.height - side) / 2,
        side, side, 0, 0, 480, 480);
    } finally {
      bitmap.close();
    }
    // 原厂图像组件只接受本地图片数据，始终重新编码为静态 JPEG
    const result = canvas.toDataURL('image/jpeg', 0.85);
    if (!result.startsWith('data:image/jpeg;')) throw new Error('无法生成封面');
    return result;
  }

  window.mib3Tags = { read, thumbnail };
})();
