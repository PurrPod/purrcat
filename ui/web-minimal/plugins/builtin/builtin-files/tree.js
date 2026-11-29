(function () {
  'use strict';

  var LIST_API = '/api/filesystem/list?path=';
  var ROOTS_API = '/api/filesystem/roots';
  var CHUNK = 300;
  var COMPUTER_KEY = '@computer';
  var SIDE_KEY = 'purrcat.files.sideWidth';
  var COLLAPSE_KEY = 'purrcat.files.sideCollapsed';
  var MODE_KEY = 'purrcat.files.mode';
  var seq = 0;

  var appEl = document.querySelector('.app');
  var sideEl = document.querySelector('.side');
  var resizerEl = document.getElementById('sideResizer');
  var sideToggle = document.getElementById('sideToggle');
  var treeEl = document.getElementById('tree');
  var btnSideMenu = document.getElementById('btnSideMenu');
  var sideMenu = document.getElementById('sideMenu');
  var sideTitle = document.getElementById('sideTitle');
  var fmView = document.getElementById('fmView');
  var treeView = document.getElementById('treeView');
  var actButtons = document.querySelectorAll('.act-btn[data-mode]');

  var ICON_CHEV = '<svg viewBox="0 0 12 12"><path d="M4 2l4 4-4 4"/></svg>';

  var roots = [];
  var emptyEl = null;
  var nodeIndex = Object.create(null);
  var selectedRow = null;
  var selectedPath = '';
  var onOpen = null;
  var mode = 'tree';

  function callAction(actionId, payload) {
    return new Promise(function (resolve, reject) {
      var id = ++seq;
      function onMsg(e) {
        var m = e.data;
        if (m && m.type === 'callActionResult' && m.id === id) {
          window.removeEventListener('message', onMsg);
          if (m.ok) resolve(m.data); else reject(new Error(m.error || '调用失败'));
        }
      }
      window.addEventListener('message', onMsg);
      window.parent.postMessage({ type: 'callAction', id: id, actionId: actionId, payload: payload || {} }, '*');
    });
  }

  function notify(msg) {
    if (window.PreviewApp && window.PreviewApp.toast) window.PreviewApp.toast(msg);
  }

  function normalizePath(raw) {
    var s = String(raw == null ? '' : raw).trim();
    if (!s) return '';
    if (s.indexOf('file://') === 0) {
      s = s.slice(7);
      if (s.charAt(0) === '/' && s.charAt(2) === ':') s = s.slice(1);
      try { s = decodeURIComponent(s); } catch (_) { /* 保留原样 */ }
    }
    s = s.replace(/\\/g, '/');
    while (s.length > 1 && s.charAt(s.length - 1) === '/') s = s.slice(0, -1);
    if (/^[A-Za-z]:$/.test(s)) s += '/';
    return s;
  }

  function key(path) {
    var s = normalizePath(path);
    if (/^[A-Za-z]:/.test(s) || s.indexOf('//') === 0) s = s.toLowerCase();
    return s;
  }

  function nodeKey(node) {
    return node.kind === 'computer' ? COMPUTER_KEY : key(node.path);
  }

  // 空态：未打开任何文件夹时给出唯一入口，而不是自动铺开全部盘符
  function renderEmpty() {
    treeEl.innerHTML = '';
    emptyEl = document.createElement('div');
    emptyEl.className = 'tree-empty';
    var text = document.createElement('div');
    text.className = 'te-text';
    text.textContent = '选择一个文件夹打开';
    emptyEl.appendChild(text);
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'te-btn';
    btn.textContent = '打开文件夹…';
    btn.addEventListener('click', openFolderDialog);
    emptyEl.appendChild(btn);
    treeEl.appendChild(emptyEl);
  }

  function clearEmpty() {
    if (emptyEl && emptyEl.parentNode) emptyEl.parentNode.removeChild(emptyEl);
    emptyEl = null;
  }

  function makeNode(entry, depth, kind) {
    return {
      path: normalizePath(entry.path),
      name: String(entry.name || ''),
      isDir: !!entry.isDir,
      kind: kind || '',
      depth: depth,
      parent: null,
      expanded: false,
      loaded: false,
      loading: false,
      failed: false,
      loadPromise: null,
      entries: null,
      rendered: 0,
      children: [],
      row: null,
      kids: null,
      chev: null,
      moreRow: null,
      stateRow: null
    };
  }

  function createNodeEl(node) {
    var wrap = document.createElement('div');
    wrap.className = 'tnode';

    var row = document.createElement('div');
    row.className = 'trow' + (node.isDir ? ' dir' : ' file') + (node.kind === 'computer' ? ' computer' : '');
    row.dataset.key = nodeKey(node);
    row.style.paddingLeft = (6 + node.depth * 12) + 'px';
    if (node.kind !== 'computer') row.title = node.path;
    row.draggable = node.kind !== 'computer';
    node.row = row;

    if (node.isDir) {
      var chev = document.createElement('span');
      chev.className = 'chev' + (node.expanded ? ' open' : '');
      chev.innerHTML = ICON_CHEV;
      row.appendChild(chev);
      node.chev = chev;
    } else {
      var spacer = document.createElement('span');
      spacer.className = 'chev-spacer';
      row.appendChild(spacer);
    }

    var ico = document.createElement('span');
    ico.className = 't-ico' + (node.isDir ? ' dir' : '');
    ico.innerHTML = PreviewFile.iconSvg(node.path, node.isDir);
    row.appendChild(ico);

    var name = document.createElement('span');
    name.className = 't-name';
    name.textContent = node.name;
    row.appendChild(name);

    row.addEventListener('click', function () {
      if (node.isDir) toggleNode(node);
      else selectFile(node);
    });
    row.addEventListener('dragstart', function (e) {
      if (node.kind === 'computer') { e.preventDefault(); return; }
      var payload = JSON.stringify({ path: node.path, name: node.name, isDir: node.isDir });
      e.dataTransfer.setData('application/x-purrcat-file', payload);
      e.dataTransfer.setData('text/plain', node.path);
      e.dataTransfer.effectAllowed = 'copy';
    });

    var kids = document.createElement('div');
    kids.className = 'tkids';
    kids.hidden = !node.expanded;
    node.kids = kids;

    wrap.appendChild(row);
    wrap.appendChild(kids);
    nodeIndex[nodeKey(node)] = node;
    return wrap;
  }

  function setExpanded(node, expanded) {
    if (!node.isDir) return;
    node.expanded = !!expanded;
    if (node.chev) node.chev.classList.toggle('open', node.expanded);
    if (node.kids) node.kids.hidden = !node.expanded;
    if (node.expanded && !node.loaded) loadChildren(node);
  }

  function toggleNode(node) {
    setExpanded(node, !node.expanded);
  }

  function clearState(node) {
    if (node.stateRow && node.stateRow.parentNode) node.stateRow.parentNode.removeChild(node.stateRow);
    node.stateRow = null;
  }

  function stateRow(node, text, onClick) {
    clearState(node);
    var row = document.createElement('div');
    row.className = 't-state';
    row.textContent = text;
    row.style.paddingLeft = (6 + (node.depth + 1) * 12) + 'px';
    if (onClick) {
      row.classList.add('clickable');
      row.addEventListener('click', onClick);
    }
    node.kids.appendChild(row);
    node.stateRow = row;
  }

  function loadChildren(node) {
    if (node.loaded) return Promise.resolve(node);
    if (node.loadPromise) return node.loadPromise;
    node.loading = true;
    if (node.kind !== 'computer') stateRow(node, '加载中…');
    var url = node.kind === 'computer'
      ? ROOTS_API
      : LIST_API + encodeURIComponent(node.path) + '&include_hidden=true';
    node.loadPromise = fetch(url, { cache: 'no-store' })
      .then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      })
      .then(function (list) {
        node.entries = Array.isArray(list) ? list : [];
        node.loaded = true;
        node.failed = false;
      })
      .catch(function () {
        node.entries = [];
        node.loaded = true;
        node.failed = true;
      })
      .then(function () {
        node.loading = false;
        node.loadPromise = null;
        clearState(node);
        if (!node.expanded) return node;
        if (node.failed) {
          stateRow(node, '无法读取 · 重试', function () {
            node.loaded = false;
            node.failed = false;
            loadChildren(node);
          });
          return node;
        }
        appendNextChunk(node);
        return node;
      });
    return node.loadPromise;
  }

  function appendNextChunk(node) {
    if (!node.entries) return;
    if (node.moreRow) {
      if (node.moreRow.parentNode) node.moreRow.parentNode.removeChild(node.moreRow);
      node.moreRow = null;
    }
    var end = Math.min(node.rendered + CHUNK, node.entries.length);
    for (; node.rendered < end; node.rendered++) {
      var child = makeNode(node.entries[node.rendered], node.depth + 1);
      child.parent = node;
      node.children.push(child);
      node.kids.appendChild(createNodeEl(child));
    }
    if (node.rendered < node.entries.length) {
      var more = document.createElement('div');
      more.className = 'trow more';
      more.style.paddingLeft = (6 + (node.depth + 1) * 12) + 'px';
      more.textContent = '更多…';
      more.addEventListener('click', function () { appendNextChunk(node); });
      node.kids.appendChild(more);
      node.moreRow = more;
    }
  }

  function selectNode(node) {
    if (selectedRow && selectedRow !== node.row) selectedRow.classList.remove('sel');
    selectedRow = node.row;
    selectedPath = node.path;
    if (selectedRow) {
      selectedRow.classList.add('sel');
      if (selectedRow.scrollIntoView) selectedRow.scrollIntoView({ block: 'nearest' });
    }
  }

  function selectFile(node) {
    selectNode(node);
    if (onOpen) onOpen(node.path);
  }

  // 聊天里的目录链接：展开侧栏、把它设成唯一项目并切到资源管理器，
  // 同时在文件管理器网格里同步该目录，方便稍后切回网格视图。
  function openFolder(rawPath, opts) {
    var p = normalizePath(rawPath);
    if (!p) return;
    setCollapsed(false);
    addRoot(p);
    setMode('tree');
    // opts.fm === false：只开资源管理器，不联动文件管理器网格（右侧空白标签跳转用）
    if ((!opts || opts.fm !== false) && window.FileManager) window.FileManager.navigate(p, false);
  }

  function addRoot(dirPath) {
    var p = normalizePath(dirPath);
    if (!p) return null;
    for (var i = 0; i < roots.length; i++) {
      if (key(roots[i].path) === key(p)) return roots[i];
    }
    // 单项目模式：新开文件夹时关闭上一个根，树里始终只有一个项目
    if (roots.length) {
      roots = [];
      treeEl.innerHTML = '';
      nodeIndex = Object.create(null);
      selectedRow = null;
      selectedPath = '';
    }
    clearEmpty();
    var node = makeNode({ name: PreviewFile.baseName(p) || p, path: p, isDir: true }, 0);
    node.expanded = true;
    roots.push(node);
    treeEl.appendChild(createNodeEl(node));
    loadChildren(node);
    return node;
  }

  function refresh() {
    var dirs = roots.map(function (r) { return r.path; });
    treeEl.innerHTML = '';
    nodeIndex = Object.create(null);
    selectedRow = null;
    selectedPath = '';
    roots = [];
    emptyEl = null;
    if (!dirs.length) { renderEmpty(); return; }
    addRoot(dirs[dirs.length - 1]);   // 树一次只承载一个项目
  }

  // ---- 对话框 ----
  function openFolderDialog() {
    callAction('dialog.folder').then(function (res) {
      var picked = PreviewFile.pickPaths(res);
      if (!picked.length) return;
      picked.forEach(function (p) {
        addRoot(p);
        if (mode === 'fm' && window.FileManager) window.FileManager.navigate(p, true);
      });
    }).catch(function (err) { notify('打开文件夹失败：' + (err && err.message || '')); });
  }

  function openFileDialog() {
    callAction('dialog.files').then(function (res) {
      PreviewFile.pickPaths(res).forEach(function (p) {
        var path = normalizePath(p);
        if (!path) return;
        if (onOpen) onOpen(path);   // 只在右侧打开，不改变左侧树
      });
    }).catch(function (err) { notify('打开文件失败：' + (err && err.message || '')); });
  }

  btnSideMenu.addEventListener('click', function (e) {
    e.stopPropagation();
    sideMenu.hidden = !sideMenu.hidden;
  });
  document.addEventListener('click', function (e) {
    if (!sideMenu.hidden && !sideMenu.contains(e.target)) sideMenu.hidden = true;
  });
  sideMenu.addEventListener('click', function (e) {
    var btn = e.target && e.target.closest ? e.target.closest('button[data-act]') : null;
    if (!btn) return;
    sideMenu.hidden = true;
    var act = btn.getAttribute('data-act');
    if (act === 'folder') openFolderDialog();
    else if (act === 'file') openFileDialog();
    else if (act === 'collapse') collapseAll();
    else refreshCurrent();
  });

  function refreshCurrent() {
    if (mode === 'fm' && window.FileManager) window.FileManager.refresh();
    else refresh();
  }

  function collapseAll() {
    Object.keys(nodeIndex).forEach(function (k) {
      var n = nodeIndex[k];
      if (n.isDir) setExpanded(n, false);
    });
  }

  // ---- 视图模式 ----
  function setMode(next) {
    mode = next === 'fm' ? 'fm' : 'tree';
    try { localStorage.setItem(MODE_KEY, mode); } catch (_) { /* 忽略 */ }
    Array.prototype.forEach.call(actButtons, function (b) {
      b.classList.toggle('active', b.getAttribute('data-mode') === mode);
    });
    fmView.hidden = mode !== 'fm';
    treeView.hidden = mode !== 'tree';
    sideTitle.textContent = mode === 'fm' ? '文件管理器' : '资源管理器';
    if (mode === 'fm' && window.FileManager) window.FileManager.ensure();
    syncSideToggleTitle();
  }
  Array.prototype.forEach.call(actButtons, function (b) {
    b.addEventListener('click', function () {
      var next = b.getAttribute('data-mode');
      if (mode === next && !appEl.classList.contains('side-collapsed')) {
        setCollapsed(true);
        return;
      }
      setCollapsed(false);
      setMode(next);
    });
  });

  // ---- 侧栏收起 / 宽度 ----
  var expandedWidth = 300;
  function syncSideToggleTitle() {
    if (!sideToggle) return;
    var collapsed = appEl.classList.contains('side-collapsed');
    var label = mode === 'fm' ? '文件管理器' : '资源管理器';
    sideToggle.title = collapsed ? '展开' + label : '收起' + label;
  }
  // 侧栏宽度受面板总宽约束：始终给右侧预览留出空间，避免窄面板里预览被挤成 0
  function clampWidth(w) {
    var avail = appEl.clientWidth || 0;
    var maxSide = avail ? Math.max(160, avail - 44 - 260) : 560;
    return Math.max(160, Math.min(560, Math.min(w, maxSide)));
  }
  function applyWidth(w) {
    expandedWidth = clampWidth(w);
    sideEl.style.width = expandedWidth + 'px';
  }
  function setCollapsed(collapsed) {
    var isCollapsed = !!collapsed;
    if (!isCollapsed) expandedWidth = clampWidth(expandedWidth);
    appEl.classList.toggle('side-collapsed', isCollapsed);
    sideEl.style.width = isCollapsed ? '44px' : expandedWidth + 'px';
    if (sideToggle) {
      sideToggle.classList.toggle('collapsed', isCollapsed);
      sideToggle.setAttribute('aria-pressed', isCollapsed ? 'true' : 'false');
    }
    syncSideToggleTitle();
    try { localStorage.setItem(COLLAPSE_KEY, isCollapsed ? '1' : '0'); } catch (_) { /* 忽略 */ }
  }
  function initSideWidth() {
    var saved = 0;
    try { saved = parseInt(localStorage.getItem(SIDE_KEY) || '0', 10); } catch (_) { saved = 0; }
    expandedWidth = saved >= 260 && saved <= 560 ? saved : 300;
    var collapsed = false;
    try { collapsed = localStorage.getItem(COLLAPSE_KEY) === '1'; } catch (_) { collapsed = false; }
    setCollapsed(collapsed);
  }
  if (sideToggle) {
    sideToggle.addEventListener('click', function () {
      setCollapsed(!appEl.classList.contains('side-collapsed'));
    });
  }
  if (resizerEl) {
    resizerEl.addEventListener('pointerdown', function (e) {
      if (e.button !== 0) return;
      e.preventDefault();
      var startX = e.clientX;
      var startW = sideEl.offsetWidth;
      // 指针捕获：拖出 iframe 或被别处抢焦点时仍能继续收到 move/up，不会「拖一半断掉」
      try { resizerEl.setPointerCapture(e.pointerId); } catch (_) { /* 忽略 */ }
      document.body.classList.add('resizing');
      resizerEl.classList.add('dragging');
      function onMove(ev) {
        if (ev.pointerId !== e.pointerId) return;
        applyWidth(startW + ev.clientX - startX);
      }
      function onUp(ev) {
        if (ev && ev.pointerId !== e.pointerId) return;
        try { resizerEl.releasePointerCapture(e.pointerId); } catch (_) { /* 忽略 */ }
        document.body.classList.remove('resizing');
        resizerEl.classList.remove('dragging');
        resizerEl.removeEventListener('pointermove', onMove);
        resizerEl.removeEventListener('pointerup', onUp);
        resizerEl.removeEventListener('pointercancel', onUp);
        try { localStorage.setItem(SIDE_KEY, String(expandedWidth)); } catch (_) { /* 忽略 */ }
      }
      resizerEl.addEventListener('pointermove', onMove);
      resizerEl.addEventListener('pointerup', onUp);
      resizerEl.addEventListener('pointercancel', onUp);
    });
  }

  window.FileTree = {
    init: function (opts) {
      onOpen = (opts && opts.onOpen) || null;
      if (window.FileManager) window.FileManager.init({ onOpen: onOpen });
      var saved = 'fm';
      try { saved = localStorage.getItem(MODE_KEY) || 'fm'; } catch (_) { saved = 'fm'; }
      setMode(saved);
    },
    addRoot: addRoot,
    openFolder: openFolder,
    // 面板过窄时收起侧栏，保证右侧预览可见（仅视觉收起，不动树数据）
    ensurePreviewVisible: function () {
      if (appEl.clientWidth && appEl.clientWidth < 480) setCollapsed(true);
    },
    refresh: refresh,
    setMode: setMode,
    currentMode: function () { return mode; }
  };

  // 面板尺寸变化后重新夹紧侧栏：iframe 首次布局前 clientWidth 可能为 0，
  // 只在加载时夹紧会把旧宽度（如 560）带进窄面板，右侧标签栏被挤到看不见。
  function reclampSide() {
    if (document.body.classList.contains('resizing')) return;
    if (appEl.classList.contains('side-collapsed')) return;
    var next = clampWidth(expandedWidth);
    if (next !== expandedWidth) applyWidth(next);
  }
  if (window.ResizeObserver) new ResizeObserver(reclampSide).observe(appEl);
  else window.addEventListener('resize', reclampSide);

  initSideWidth();
  reclampSide();
  refresh();
})();
