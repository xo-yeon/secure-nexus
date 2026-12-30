(() => {
  const script = document.currentScript;
  if (!script || document.getElementById('securenexus-widget')) return;
  const moduleUrl = new URL('./embed.html', script.src);
  if (moduleUrl.origin === window.location.origin) return;
  moduleUrl.hash = encodeURIComponent(window.location.origin);

  const host = document.createElement('div');
  host.id = 'securenexus-widget';
  const shadow = host.attachShadow({ mode: 'open' });
  const stylesheet = new CSSStyleSheet();
  stylesheet.replaceSync(`
    :host { position: fixed; right: 14px; bottom: max(14px, env(safe-area-inset-bottom));
      z-index: 2147483000; display: grid; justify-items: end; gap: 10px; }
    button { font: 650 15px system-ui, sans-serif; box-sizing: border-box; color: white;
      background: #054840; padding: 12px 19px; border-radius: 30px; border: 1px solid #e0f4ef;
      cursor: pointer; box-shadow: 0 4px 18px #12383133; }
    button:focus-visible { outline: 3px solid #2c8c7d; outline-offset: 3px; }
    iframe { width: min(660px, calc(100vw - 28px)); height: min(680px, calc(100dvh - 85px));
      border-radius: 14px; background: #fff; border: 1px solid #cbdad6; box-shadow: 0 8px 38px #12383133; }
    iframe[hidden] { display: none; }
  `);
  shadow.adoptedStyleSheets = [stylesheet];
  const button = document.createElement('button');
  button.type = 'button';
  button.setAttribute('aria-controls', 'securenexus-question-frame');
  const frame = document.createElement('iframe');
  frame.id = 'securenexus-question-frame';
  frame.title = 'SecureNexus 문서 질문 창';
  frame.referrerPolicy = 'no-referrer';
  frame.setAttribute('sandbox', 'allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox');

  function setOpen(open) {
    button.textContent = open ? '문서 질문 닫기' : '문서에 질문하기';
    button.setAttribute('aria-expanded', String(open));
    frame.hidden = !open;
    if (open) {
      if (!frame.hasAttribute('src')) frame.src = moduleUrl.href;
      frame.focus();
    } else if (host.isConnected) button.focus();
  }

  setOpen(false);
  button.addEventListener('click', () => setOpen(frame.hidden));
  frame.addEventListener('load', () => { if (!frame.hidden) frame.focus(); });
  shadow.addEventListener('keydown', event => { if (event.key === 'Escape' && !frame.hidden) setOpen(false); });
  window.addEventListener('message', event => {
    if (!frame.hidden && event.origin === moduleUrl.origin && event.source === frame.contentWindow &&
        event.data?.type === 'securenexus:close') setOpen(false);
  });
  shadow.append(frame, button);
  (document.body || document.documentElement).append(host);
})();
