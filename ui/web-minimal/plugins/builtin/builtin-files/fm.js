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
  var viewBtn = document.getElementById('fmViewToggle');
  var editPathBtn = document.getElementById('fmEditPath');
  var tabListEl = document.getElementById('fmTabList');
  var tabNewBtn = document.getElementById('fmTabNew');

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

  // ---- 多标签：每个标签保存自己的路径、前进/后退栈与滚动位置 ----
  var fmTabs = [];
  var fmActive = '';
  var fmTabSeq = 0;
  var pendingScroll = null;

  function findFmTab(id) {
    for (var i = 0; i < fmTabs.length; i++) if (fmTabs[i].id === id) return fmTabs[i];
    return null;
  }
  function tabLabel(path) {
    var parts = norm(path).split('/').filter(Boolean);
    return parts.length ? parts[parts.length - 1] : '此电脑';
  }
  function renderTabs() {
    if (!tabListEl) return;
    tabListEl.innerHTML = '';
    fmTabs.forEach(function (t) {
      var el = document.createElement('div');
      el.className = 'fm-tab' + (t.id === fmActive ? ' active' : '');
      el.title = t.path || '此电脑';
      var name = document.createElement('span');
      name.className = 'fm-tab-name';
      name.textContent = tabLabel(t.path);
      el.appendChild(name);
      // 只剩一个标签时不显示关闭按钮，避免把面板关空
      if (fmTabs.length > 1) {
        var x = document.createElement('button');
        x.type = 'button';
        x.className = 'fm-tab-x';
        x.title = '关闭标签';
        x.innerHTML = '<svg viewBox="0 0 12 12"><path d="M2 2 10 10"/><path d="M10 2 2 10"/></svg>';
        x.addEventListener('click', function (ev) { ev.stopPropagation(); closeFmTab(t.id); });
        el.appendChild(x);
      }
      el.addEventListener('click', function () { switchFmTab(t.id); });
      tabListEl.appendChild(el);
    });
  }
  function saveActiveTab() {
    var t = findFmTab(fmActive);
    if (!t) return;
    t.path = current;
    t.history = history.slice();
    t.index = index;
    t.scrollTop = gridEl.scrollTop;
  }
  function switchFmTab(id) {
    if (id === fmActive || !findFmTab(id)) return;
    saveActiveTab();
    var t = findFmTab(id);
    fmActive = id;
    current = t.path;
    history = t.history.slice();
    index = t.index;
    pendingScroll = t.scrollTop;
    renderTabs();
    navigate(t.path, false);
  }
  function newFmTab() {
    saveActiveTab();
    var t = { id: 't' + (++fmTabSeq), path: '', history: [''], index: 0, scrollTop: 0 };
    fmTabs.push(t);
    fmActive = t.id;
    current = '';
    history = [''];
    index = 0;
    pendingScroll = 0;
    renderTabs();
    navigate('', false);
  }
  function closeFmTab(id) {
    if (fmTabs.length <= 1) return;
    var i = -1;
    for (var k = 0; k < fmTabs.length; k++) if (fmTabs[k].id === id) { i = k; break; }
    if (i < 0) return;
    var wasActive = fmActive === id;
    if (wasActive) saveActiveTab();
    fmTabs.splice(i, 1);
    if (wasActive) {
      var next = fmTabs[i] || fmTabs[i - 1];
      fmActive = '';
      switchFmTab(next.id);
    } else {
      renderTabs();
    }
  }

  function navigate(path, push) {
    var target = norm(path);
    if (push && pathKey(target) !== pathKey(current)) {
      history = history.slice(0, index + 1);
      history.push(target);
      index = history.length - 1;
    }
    current = target;
    if (push) pendingScroll = 0;
    try { localStorage.setItem(PATH_KEY, current); } catch (_) { /* 忽略 */ }
    saveActiveTab();
    renderTabs();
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
        if (pendingScroll != null) {
          gridEl.scrollTop = pendingScroll;
          pendingScroll = null;
          saveActiveTab();
        }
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

  // 地址栏：把面包屑切成输入框，目录直接跳转，文件在右侧预览并定位到所在文件夹
  function toast(msg) {
    if (window.PreviewApp && window.PreviewApp.toast) window.PreviewApp.toast(msg);
  }
  function editPath() {
    var input = document.createElement('input');
    input.type = 'text';
    input.className = 'fm-path-input';
    input.value = current || '';
    input.spellcheck = false;
    crumbEl.innerHTML = '';
    crumbEl.appendChild(input);
    input.focus();
    input.select();
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') { e.preventDefault(); input.blur(); return; }
      if (e.key !== 'Enter') return;
      var v = input.value.trim();
      if (!v) { input.blur(); return; }
      fetch('/api/filesystem/stat?path=' + encodeURIComponent(v), { cache: 'no-store' })
        .then(function (r) {
          if (!r.ok) throw new Error('not found');
          return r.json();
        })
        .then(function (d) {
          var real = (d && d.real_path) || v;
          if (d && d.is_dir) { navigate(real, true); return; }
          if (onOpen) onOpen(real);
          var dir = norm(real).replace(/\/[^/]*$/, '');
          if (dir && dir !== norm(real)) navigate(dir, true);
          else syncCrumb();
        })
        .catch(function () { toast('路径不存在：' + v); syncCrumb(); });
    });
    input.addEventListener('blur', syncCrumb);
  }
  editPathBtn.addEventListener('click', editPath);
  if (tabNewBtn) tabNewBtn.addEventListener('click', newFmTab);

  backBtn.addEventListener('click', goBack);
  forwardBtn.addEventListener('click', goForward);
  upBtn.addEventListener('click', goUp);
  homeBtn.addEventListener('click', function () { navigate('', true); });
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
      if (!fmTabs.length) {
        fmTabs.push({ id: 't' + (++fmTabSeq), path: current, history: history.slice(), index: 0, scrollTop: 0 });
        fmActive = fmTabs[0].id;
      }
      renderTabs();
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
