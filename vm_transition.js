
// In the VM a delayed resource can leave the new route at the initial fade opacity.
(() => {
  const retried = new WeakSet();
  document.addEventListener('error', event => {
    const img = event.target;
    if (!(img instanceof HTMLImageElement) || retried.has(img) || !img.getAttribute('src')) return;
    const url = new URL(img.src, location.href);
    if (url.origin !== location.origin || !url.pathname.startsWith('/icons/')) return;
    retried.add(img);
    url.searchParams.set('retry', '1');
    setTimeout(() => {
      if (img.isConnected && !img.naturalWidth && new URL(img.src).pathname === url.pathname) {
        img.src = url.href;
      }
    }, 250);
  }, true);
  const hidden = new WeakMap();
  setInterval(() => {
    const screens = document.querySelectorAll('au3-app-outlet.context');
    for (const node of screens) {
      if (node.style.opacity !== '0' || !node.querySelector('au3-car-main') ||
          !location.hash.endsWith('/car/main') || node.getAnimations().some(a => a.playState === 'running')) {
        hidden.delete(node);
        continue;
      }
      if (!hidden.has(node)) hidden.set(node, performance.now());
      if (performance.now() - hidden.get(node) > 1400) node.style.removeProperty('opacity');
    }
  }, 400);
})();
