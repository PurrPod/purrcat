/* 文件管理内置终端：附着到后端常驻会话（与 command_run 共用同一个 shell）。 */
(function () {
  'use strict';

  var SESSION = 'main';

  function wsUrl() {
    var proto = location.protocol === 'https:' ? 'wss://' : 'ws://';
    return proto + location.host + '/api/terminal/ws?session=' + encodeURIComponent(SESSION);
  }

  function dispose(host) {
    if (host && typeof host._termCleanup === 'function') {
      try { host._termCleanup(); } catch (_) { /* 忽略 */ }
      host._termCleanup = null;
    }
  }

  function mount(host) {
    dispose(host);
    host.innerHTML = '';

    var root = document.createElement('div');
    root.className = 'term-root';
    var status = document.createElement('div');
    status.className = 'term-status';
    host.appendChild(root);
    host.appendChild(status);

    var term = new Terminal({
      fontFamily: 'Consolas, "Cascadia Mono", monospace',
      fontSize: 13,
      cursorBlink: true,
      scrollback: 5000,
      theme: {
        background: '#1e1e1e',
        foreground: '#e6e6e6',
        cursor: '#e6e6e6',
        selectionBackground: '#3a3a3a'
      }
    });
    var fit = new FitAddon.FitAddon();
    term.loadAddon(fit);
    term.open(root);
    try { fit.fit(); } catch (_) { /* 隐藏状态下尺寸为 0 */ }

    var ws = null;
    var timer = null;
    var closed = false;

    function setStatus(text, isError) {
      status.textContent = text || '';
      status.classList.toggle('err', !!isError);
      status.style.display = text ? 'block' : 'none';
    }

    function sendResize() {
      if (!ws || ws.readyState !== 1) return;
      try { fit.fit(); } catch (_) { /* 忽略 */ }
      ws.send('\x00' + JSON.stringify({ type: 'resize', cols: term.cols, rows: term.rows }));
    }

    function schedule(ms) {
      if (closed) return;
      if (timer) clearTimeout(timer);
      timer = setTimeout(connect, ms);
    }

    function connect() {
      if (closed) return;
      setStatus('连接终端…');
      try {
        ws = new WebSocket(wsUrl());
      } catch (_) {
        schedule(2000);
        return;
      }
      ws.onopen = function () {
        setStatus('');
        sendResize();
        term.focus();
      };
      ws.onmessage = function (ev) {
        term.write(typeof ev.data === 'string' ? ev.data : '');
      };
      ws.onerror = function () {
        setStatus('终端连接异常，正在重试…', true);
      };
      ws.onclose = function () {
        ws = null;
        if (closed) return;
        setStatus('终端已断开，正在重连…', true);
        schedule(1500);
      };
    }

    var dataSub = term.onData(function (data) {
      if (ws && ws.readyState === 1) ws.send(data);
    });

    var observer = new ResizeObserver(function () { sendResize(); });
    observer.observe(root);

    host._termCleanup = function () {
      closed = true;
      if (timer) { clearTimeout(timer); timer = null; }
      try { dataSub.dispose(); } catch (_) { /* 忽略 */ }
      try { observer.disconnect(); } catch (_) { /* 忽略 */ }
      if (ws) { try { ws.close(); } catch (_) { /* 忽略 */ } ws = null; }
      try { term.dispose(); } catch (_) { /* 忽略 */ }
    };

    connect();
  }

  window.TerminalView = { mount: mount, dispose: dispose };
})();
