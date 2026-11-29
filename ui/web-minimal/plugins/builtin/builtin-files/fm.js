(function () {
  'use strict';

  var CHUNK = 300;
  var PATH_KEY = 'purrcat.files.fmPath';
  var VIEW_KEY = 'purrcat.files.fmView';
  var FILE_DRAG = 'application/x-purrcat-file';

  var gridEl = document.getElementById('fmGrid');
  var crumbEl = document.getElementById('fmCrumb');
  var countEl = document.getElementById('fmCount');
  var backBtn = document.getElementById('fmBack');
  var forwardBtn = document.getElementById('fmForward');
  var upBtn = document.getElementById('fmUp');
  var homeBtn = document.getElementById('fmHome');
  var refreshBtn = document.getElementById('fmRefresh');
  var viewBtn = document.getElementById('fmViewToggle');

  var onOpen = null;
  var loaded = false;
  var current = '';
  var history = [''];
  var index = 0;
  var entries = [];
  var rendered = 0;
  var seq = 0;
  var listMode = false;
  try { listMode = localStorage.getItem(VIEW_KEY) === 'list'; } catch (_) { listMode = false; }

  function norm(p) {
    var s = String(p == null ? '' : p).trim().replace(/\\/g, '/');
    while (s.length > 1 && s.charAt(s.length - 1) === '/') s = s.slice(0, -1);
    if (/^[A-Za-z]:$/.test(s)) s += '/';
    return s;
  }

  function pathKey(p) {
    var s = norm(p);
    if (/^[A-Za-z]:/.test(s) || s.indexOf('//') === 0) s = s.toLowerCase();
    return s;
  }

  function parentOf(p) {
    var s = norm(p);
    var i = s.lastIndexOf('/');
    if (i < 0) return '';
    var dir = s.slice(0, i);
    if (/^[A-Za-z]:$/.test(dir)) return dir + '/';
    return dir || '/';
  }

  function setStatus(text) {
    countEl.textContent = text;
  }

  function makeItem(entry) {
    var item = document.createElement('div');
    item.className = 'fm-item';
    item.title = entry.path || '';
    item.draggable = true;

    var thumb = document.createElement('div');
    thumb.className = 'fm-thumb';
    var kind = entry.isDir ? '' : PreviewFile.kindOf(entry.path);
    if (entry.isDir) {
      thumb.innerHTML = PreviewFile.iconSvg(entry.path, true);
    } else if (kind === 'image') {
      var img = document.createElement('img');
      img.loading = 'lazy';
      img.decoding = 'async';
      img.alt = entry.name;
      img.src = PreviewFile.previewUrl(entry.path);
      img.addEventListener('error', function () {
        thumb.innerHTML = PreviewFile.iconSvg(entry.path, false);
      });
      thumb.appendChild(img);
    } else {
      thumb.innerHTML = PreviewFile.iconSvg(entry.path, false);
    }
    item.appendChild(thumb);

    var name = document.createElement('span');
    name.className = 'fm-name';
    name.textContent = entry.name;
    item.appendChild(name);

    item.addEventListener('click', function () {
      if (entry.isDir) navigate(entry.path, true);
      else if (onOpen) onOpen(entry.path);
    });
    item.addEventListener('dragstart', function (e) {
      var payload = JSON.stringify({ path: entry.path, name: entry.name, isDir: !!entry.isDir });
      e.dataTransfer.setData(FILE_DRAG, payload);
      e.dataTransfer.setData('text/plain', entry.path);
      e.dataTransfer.effectAllowed = 'copy';
    });

    return item;
  }

  function clearMore() {
    var more = gridEl.querySelector('.fm-more');
    if (more && more.parentNode) more.parentNode.removeChild(more);
  }

  function renderChunk() {
    clearMore();
    var end = Math.min(rendered + CHUNK, entries.length);
    var frag = document.createDocumentFragment();
    for (; rendered < end; rendered++) frag.appendChild(makeItem(entries[rendered]));
    gridEl.appendChild(frag);
    if (rendered < entries.length) {
      var more = document.createElement('button');
      more.type = 'button';
      more.className = 'fm-more';
      more.textContent = '更多…';
      more.addEventListener('click', renderChunk);
      gridEl.appendChild(more);
    }
  }

  function renderEntries() {
    gridEl.innerHTML = '';
    rendered = 0;
    renderChunk();
    setStatus(entries.length + ' 个项目');
  }

  function syncNav() {
    backBtn.disabled = index <= 0;
    forwardBtn.disabled = index >= history.length - 1;
    upBtn.disabled = !current || current === '/';
  }

  function syncCrumb() {
    crumbEl.innerHTML = '';
    var home = document.createElement('button');
    home.type = 'button';
    home.textContent = '此电脑';
    home.addEventListener('click', function () { navigate('', true); });
    crumbEl.appendChild(home);
    if (!current) return;
    var parts = norm(current).split('/').filter(Boolean);
    var acc = current.charAt(0) === '/' ? '/' : '';
    parts.forEach(function (part, i) {
      var sep = document.createElement('span');
      sep.className = 'fm-sep';
      sep.textContent = '›';
      crumbEl.appendChild(sep);
      if (i === 0 && /^[A-Za-z]:$/.test(part)) acc = part + '/';
      else if (acc === '/') acc = '/' + part;
      else acc = acc ? acc.replace(/\/+$/, '') + '/' + part : part;
      var path = acc;
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.textContent = part;
      btn.title = path;
      btn.addEventListener('click', function () { navigate(path, true); });
      crumbEl.appendChild(btn);
    });
  }

  function syncView() {
    gridEl.classList.toggle('list', listMode);
    viewBtn.title = listMode ? '切换网格视图' : '切换列表视图';
    viewBtn.innerHTML = listMode
      ? '<svg viewBox="0 0 24 24"><path d="M4 6h16M4 12h16M4 18h16"/></svg>'
      : '<svg viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></svg>';
  }

  function navigate(path, push) {
    var target = norm(path);
    if (push && pathKey(target) !== pathKey(current)) {
      history = history.slice(0, index + 1);
      history.push(target);
      index = history.length - 1;
    }
    current = target;
    try { localStorage.setItem(PATH_KEY, current); } catch (_) { /* 忽略 */ }
    syncCrumb();
    syncNav();
    loaded = true;

    var token = ++seq;
    gridEl.innerHTML = '';
    setStatus('加载中…');

    var url = current
      ? '/api/filesystem/list?path=' + encodeURIComponent(current) + '&include_hidden=true'
      : '/api/filesystem/roots';

    fetch(url, { cache: 'no-store' })
      .then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      })
      .then(function (data) {
        if (token !== seq) return;
        entries = Array.isArray(data) ? data : [];
        renderEntries();
      })
      .catch(function () {
        if (token !== seq) return;
        entries = [];
        gridEl.innerHTML = '';
        setStatus('无法读取');
        var retry = document.createElement('button');
        retry.type = 'button';
        retry.className = 'fm-more';
        retry.textContent = '重试';
        retry.addEventListener('click', function () { navigate(current, false); });
        gridEl.appendChild(retry);
      });
  }

  function goBack() {
    if (index <= 0) return;
    index -= 1;
    navigate(history[index], false);
  }

  function goForward() {
    if (index >= history.length - 1) return;
    index += 1;
    navigate(history[index], false);
  }

  function goUp() {
    if (!current || current === '/') return;
    if (/^[A-Za-z]:\/$/.test(current)) navigate('', true);
    else navigate(parentOf(current), true);
  }

  backBtn.addEventListener('click', goBack);
  forwardBtn.addEventListener('click', goForward);
  upBtn.addEventListener('click', goUp);
  homeBtn.addEventListener('click', function () { navigate('', true); });
  refreshBtn.addEventListener('click', function () { navigate(current, false); });
  viewBtn.addEventListener('click', function () {
    listMode = !listMode;
    try { localStorage.setItem(VIEW_KEY, listMode ? 'list' : 'grid'); } catch (_) { /* 忽略 */ }
    syncView();
  });

  window.FileManager = {
    init: function (opts) {
      onOpen = (opts && opts.onOpen) || null;
      try {
        var saved = localStorage.getItem(PATH_KEY);
        if (saved) { current = norm(saved); history = [current]; }
      } catch (_) { /* 忽略 */ }
      syncView();
      syncCrumb();
      syncNav();
    },
    ensure: function () {
      if (!loaded) navigate(current, false);
    },
    navigate: navigate,
    refresh: function () { navigate(current, false); },
    currentPath: function () { return current; }
  };
})();
