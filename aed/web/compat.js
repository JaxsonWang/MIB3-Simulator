// 仅供 Android 9 WebView 66 的联动页及其 4420 子页使用
(() => {
  // 桌面模拟器传入的偏好和车辆配置只包含可序列化数据
  if (!window.structuredClone) window.structuredClone = value => JSON.parse(JSON.stringify(value));
  if (!Object.hasOwn) Object.hasOwn = (object, key) => Object.prototype.hasOwnProperty.call(object, key);
  if (!Element.prototype.replaceChildren) {
    Element.prototype.replaceChildren = function (...items) {
      this.textContent = '';
      this.append(...items);
    };
  }
  if (!Element.prototype.toggleAttribute) {
    Element.prototype.toggleAttribute = function (name, enabled = !this.hasAttribute(name)) {
      if (enabled) this.setAttribute(name, '');
      else this.removeAttribute(name);
      return Boolean(enabled);
    };
  }
  if (!MediaQueryList.prototype.addEventListener) {
    MediaQueryList.prototype.addEventListener = function (type, callback) {
      if (type === 'change') this.addListener(callback);
    };
  }
  if (!AbortSignal.timeout) {
    AbortSignal.timeout = milliseconds => {
      const controller = new AbortController();
      setTimeout(() => controller.abort(), milliseconds);
      return controller.signal;
    };
  }
})();
