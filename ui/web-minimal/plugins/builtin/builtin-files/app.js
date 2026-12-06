(function () {
  'use strict';

  var RESTORE_KEY = 'purrcat.files.restore';
  var MAX_TEXT = 2 * 1024 * 1024;
  var seq = 0;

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

  var tabsEl = document.getElementById('tabList');
  var tabNewBtn = document.getElementById('tabNew');
  var tabTermBtn = document.getElementById('tabTerm');
  var emptyNewBtn = document.getElementById('emptyNew');
  var viewsEl = document.getElementById('views');
  var emptyEl = document.getElementById('empty');
  var toolbarEl = document.getElementById('toolbar');
  var crumbEl = document.getElementById('fCrumb');
  var segEl = document.getElementById('mdSeg');
  var saveBtn = document.getElementById('fSave');
  var reloadBtn = document.getElementById('fReload');
  var extBtn = document.getElementById('fExt');
  var toastEl = document.getElementById('toast');

  var tabs = [];
  var activeId = null;
  var tabSeq = 0;
  var toastTimer = null;

  function toast(msg) {
    toastEl.textContent = msg;
    toastEl.style.display = 'block';
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.style.display = 'none'; }, 2400);
  }

  function normalizePath(raw) {
    var s = String(raw == null ? '' : raw).trim();
    if (!s) return '';
    if (s.indexOf('file://') === 0) {
      s = s.slice(7);
      if (s.charAt(0) === '/' && s.charAt(2) === ':') s = s.slice(1);
      try { s = decodeURIComponent(s); } catch (_) { /* 保留原样 */ }
    }
    return s.replace(/\\/g, '/');
  }

  function pathKey(path) {
    var s = normalizePath(path);
    if (/^[A-Za-z]:/.test(s) || s.indexOf('//') === 0) s = s.toLowerCase();
    return s;
  }

  function findTab(id) {
    for (var i = 0; i < tabs.length; i++) if (tabs[i].id === id) return tabs[i];
    return null;
  }

  function activeTab() { return findTab(activeId); }

  function isEditable(kind) {
    return kind === 'markdown' || kind === 'text' || kind === 'html';
  }

  function hasModeToggle(kind) {
    return kind === 'markdown' || kind === 'html';
  }

  function syncTabs() {
    tabsEl.innerHTML = '';
    tabs.forEach(function (t) {
      var el = document.createElement('div');
      el.className = 'tab' + (t.id === activeId ? ' active' : '');
      el.title = t.path;
      if (t.kind !== 'blank') {
        var badge = document.createElement('span');
        badge.className = 'tab-badge k-' + t.kind;
        badge.textContent = t.kind === 'term' ? '>_' : PreviewFile.badge(t.kind, t.path);
        el.appendChild(badge);
      }
      var title = document.createElement('span');
      title.className = 'tab-title';
      title.textContent = t.name;
      el.appendChild(title);
      var close = document.createElement('button');
      close.type = 'button';
      close.className = 'tab-close';
      close.title = '关闭';
      close.innerHTML = '<svg viewBox="0 0 12 12"><path d="M2 2 10 10"/><path d="M10 2 2 10"/></svg>';
      close.addEventListener('click', function (ev) { ev.stopPropagation(); closeTab(t.id); });
      el.appendChild(close);
      el.addEventListener('click', function () { activate(t.id); });
      tabsEl.appendChild(el);
    });
  }

  function renderCrumb(t) {
    crumbEl.innerHTML = '';
    if (!t) return;
    var parts = String(t.path || '').replace(/\\/g, '/').split('/').filter(Boolean);
    parts.forEach(function (part, i) {
      if (i) {
        var sep = document.createElement('span');
        sep.className = 'c-sep';
        sep.textContent = '›';
        crumbEl.appendChild(sep);
      }
      var seg = document.createElement('span');
      seg.className = 'c-item' + (i === parts.length - 1 ? ' last' : '');
      seg.textContent = part;
      seg.title = part;
      crumbEl.appendChild(seg);
    });
  }

  function syncToolbar() {
    var t = activeTab();
    emptyEl.style.display = tabs.length ? 'none' : 'flex';
    var plain = !t || t.kind === 'blank' || t.kind === 'term';
    toolbarEl.hidden = plain;
    renderCrumb(t);
    if (plain) {
      segEl.hidden = true;
      saveBtn.hidden = true;
      reloadBtn.disabled = true;
      extBtn.disabled = true;
      return;
    }
    reloadBtn.disabled = false;
    extBtn.disabled = false;
    var toggle = hasModeToggle(t.kind);
    segEl.hidden = !toggle;
    if (toggle) {
      Array.prototype.forEach.call(segEl.querySelectorAll('button'), function (b) {
        b.classList.toggle('on', b.getAttribute('data-mode') === (t.mode || 'preview'));
      });
    }
    saveBtn.hidden = !isEditable(t.kind) || !t.dirty;
  }

  function activate(id) {
    if (!findTab(id)) return;
    activeId = id;
    tabs.forEach(function (t) { t.view.style.display = t.id === id ? 'flex' : 'none'; });
    syncTabs();
    syncToolbar();
  }

  function closeTab(id) {
    var idx = -1;
    for (var i = 0; i < tabs.length; i++) { if (tabs[i].id === id) { idx = i; break; } }
    if (idx < 0) return;
    var tab = tabs[idx];
    releaseObjectUrl(tab);
    if (tab.kind === 'term' && window.TerminalView) window.TerminalView.dispose(tab.view);
    if (tab.view && tab.view.parentNode) tab.view.parentNode.removeChild(tab.view);
    tabs.splice(idx, 1);
    if (activeId === id) {
      var next = tabs[idx] || tabs[idx - 1] || null;
      activeId = next ? next.id : null;
      if (next) activate(next.id);
      else { syncTabs(); syncToolbar(); }
    } else {
      syncTabs();
      syncToolbar();
    }
  }

  function showState(tab, text) {
    var box = document.createElement('div');
    box.className = 'file-state';
    box.textContent = text;
    tab.view.appendChild(box);
  }

  function buildCard(tab, note, metaText, actions) {
    tab.view.innerHTML = '';
    var card = document.createElement('div');
    card.className = 'file-card';
    var head = document.createElement('div');
    head.className = 'file-card-head';
    var badge = document.createElement('div');
    badge.className = 'file-card-badge';
    badge.textContent = PreviewFile.badge(tab.kind, tab.path);
    head.appendChild(badge);
    var info = document.createElement('div');
    info.style.minWidth = '0';
    var nm = document.createElement('div');
    nm.className = 'file-card-name';
    nm.textContent = tab.name;
    nm.title = tab.path;
    info.appendChild(nm);
    var meta = document.createElement('div');
    meta.className = 'file-card-meta';
    meta.textContent = metaText || tab.path;
    info.appendChild(meta);
    head.appendChild(info);
    card.appendChild(head);
    if (note) {
      var p = document.createElement('div');
      p.className = 'file-card-note';
      p.textContent = note;
      card.appendChild(p);
    }
    var row = document.createElement('div');
    row.className = 'file-card-actions';
    (actions || []).forEach(function (a) {
      if (a.href) {
        var link = document.createElement('a');
        link.href = a.href;
        link.textContent = a.label;
        if (a.download) link.setAttribute('download', a.download);
        if (a.primary) link.className = 'primary';
        row.appendChild(link);
      } else {
        var btn = document.createElement('button');
        btn.type = 'button';
        btn.textContent = a.label;
        if (a.primary) btn.className = 'primary';
        btn.addEventListener('click', a.onClick);
        row.appendChild(btn);
      }
    });
    card.appendChild(row);
    tab.view.appendChild(card);
  }

  function openExternal(tab) {
    callAction('browser.openExternal', { url: PreviewFile.absolutePreviewUrl(tab.path) })
      .catch(function (e) { toast('打开失败：' + (e && e.message || '')); });
  }

  // Markdown 预览里的网页链接交给内置浏览器：不拦截的话整个插件 iframe 会被导航成目标网页
  function openWebLink(href) {
    callAction('browser.openUrl', { url: href })
      .catch(function (e) { toast('打开失败：' + (e && e.message || '')); });
  }

  function fileUrl(path) {
    return 'file:///' + encodeURI(normalizePath(path).replace(/^\/+/, ''));
  }

  function openWithSystem(tab) {
    callAction('browser.openExternal', { url: fileUrl(tab.path) })
      .catch(function (e) { toast('打开失败：' + (e && e.message || '')); });
  }

  function binaryCard(tab, size) {
    var meta = size ? PreviewFile.sizeText(size) : tab.path;
    buildCard(tab, '该类型暂不支持直接渲染，可交给系统浏览器打开，或按文本查看。', meta, [
      { label: '系统浏览器打开', primary: true, onClick: function () { openExternal(tab); } },
      { label: '下载', href: PreviewFile.previewUrl(tab.path), download: tab.name },
      { label: '按文本预览', onClick: function () { tab.kind = 'text'; tab.mode = 'edit'; renderTab(tab); syncToolbar(); } }
    ]);
  }

  function tooLargeCard(tab, size, what) {
    buildCard(tab, '文件较大，已跳过' + what + '（上限 2 MB）。', PreviewFile.sizeText(size), [
      { label: '系统浏览器打开', primary: true, onClick: function () { openExternal(tab); } },
      { label: '下载', href: PreviewFile.previewUrl(tab.path), download: tab.name }
    ]);
  }

  function readText(tab, token, onText) {
    PreviewFile.stat(tab.path).then(function (st) {
      if (token !== tab.loadSeq) return;
      if (st && st.size > MAX_TEXT) { tooLargeCard(tab, st.size, '文本渲染'); return; }
      PreviewFile.read(tab.path).then(function (text) {
        if (token !== tab.loadSeq) return;
        tab.content = text;
        tab.saved = text;
        tab.dirty = false;
        tab.loadedText = true;
        onText(text);
        syncToolbar();
      }).catch(function (e) {
        if (token !== tab.loadSeq) return;
        showState(tab, '读取失败：' + (e && e.message || ''));
      });
    });
  }

  function makeEditor(tab) {
    var ed = document.createElement('textarea');
    ed.className = 'md-editor';
    ed.spellcheck = false;
    ed.value = tab.content || '';
    ed.addEventListener('input', function () {
      tab.content = ed.value;
      tab.dirty = tab.content !== tab.saved;
      if (tab.kind === 'markdown' && tab.previewEl) tab.previewEl.innerHTML = PreviewMarkdown.render(tab.content, tab.path);
      syncToolbar();
    });
    ed.addEventListener('keydown', function (e) {
      if ((e.ctrlKey || e.metaKey) && (e.key === 's' || e.key === 'S')) {
        e.preventDefault();
        saveTab(tab);
      }
    });
    tab.editorEl = ed;
    return ed;
  }

  function renderMarkdown(tab, token) {
    var body = document.createElement('div');
    body.className = 'md-body';
    var editor = makeEditor(tab);
    tab.previewEl = body;
    tab.view.appendChild(body);
    tab.view.appendChild(editor);
    syncMarkdownView(tab);
    body.innerHTML = '<div class="file-state">加载中…</div>';
    readText(tab, token, function (text) {
      editor.value = text;
      body.innerHTML = PreviewMarkdown.render(text, tab.path);
    });
  }

  function syncMarkdownView(tab) {
    var editing = tab.mode === 'edit';
    if (tab.editorEl) tab.editorEl.style.display = editing ? 'block' : 'none';
    if (tab.previewEl) tab.previewEl.style.display = editing ? 'none' : 'block';
  }

  function renderText(tab, token) {
    var editor = makeEditor(tab);
    tab.mode = 'edit';
    editor.value = '';
    editor.placeholder = '加载中…';
    tab.view.appendChild(editor);
    readText(tab, token, function (text) {
      editor.value = text;
      editor.placeholder = '';
    });
  }

  function renderHtml(tab, token, editing) {
    if (!editing) {
      var frame = document.createElement('iframe');
      frame.className = 'file-frame';
      frame.title = tab.name;
      frame.setAttribute('sandbox', 'allow-scripts allow-forms allow-popups allow-modals');
      if (tab.dirty && tab.content) frame.srcdoc = tab.content;
      else frame.src = PreviewFile.previewUrl(tab.path);
      tab.view.appendChild(frame);
      return;
    }
    var editor = makeEditor(tab);
    tab.view.appendChild(editor);
    if (tab.loadedText) {
      editor.value = tab.content || '';
      return;
    }
    editor.placeholder = '加载中…';
    readText(tab, token, function (text) {
      editor.value = text;
      editor.placeholder = '';
    });
  }

  // 先用本地 LibreOffice 转 PDF（版式最接近原生应用）；不可用时回退 Markdown
  function renderDocument(tab, token) {
    var body = document.createElement('div');
    body.className = 'md-body doc-body';
    body.innerHTML = '<div class="file-state">加载中…</div>';
    tab.view.appendChild(body);
    fetch(PreviewFile.officePdfUrl(tab.path), { cache: 'no-store' })
      .then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.blob();
      })
      .then(function (blob) {
        if (token !== tab.loadSeq) return;
        var url = URL.createObjectURL(blob);
        tab.objectUrl = url;
        tab.view.innerHTML = '';
        var frame = document.createElement('iframe');
        frame.className = 'file-pdf';
        frame.title = tab.name;
        frame.src = url;
        tab.view.appendChild(frame);
      })
      .catch(function () {
        if (token !== tab.loadSeq) return;
        renderDocumentMarkdown(tab, token, body);
      });
  }

  function renderDocumentMarkdown(tab, token, body) {
    fetch(PreviewFile.documentUrl(tab.path), { cache: 'no-store' })
      .then(function (r) {
        if (!r.ok) throw new Error(r.status === 413 ? '文件过大' : 'HTTP ' + r.status);
        return r.json();
      })
      .then(function (d) {
        if (token !== tab.loadSeq) return;
        var md = String((d && d.content) || '');
        if (!md.trim()) throw new Error('空文档');
        body.innerHTML = PreviewMarkdown.render(md);
      })
      .catch(function () {
        if (token !== tab.loadSeq) return;
        tab.view.innerHTML = '';
        buildCard(tab, '无法生成文档预览，可用系统应用打开。', tab.path, [
          { label: '用系统应用打开', primary: true, onClick: function () { openWithSystem(tab); } },
          { label: '下载', href: PreviewFile.previewUrl(tab.path), download: tab.name }
        ]);
      });
  }

  function releaseObjectUrl(tab) {
    if (tab && tab.objectUrl) {
      try { URL.revokeObjectURL(tab.objectUrl); } catch (_) { /* 忽略 */ }
      tab.objectUrl = null;
    }
  }

  function renderTab(tab) {
    tab.loadSeq = (tab.loadSeq || 0) + 1;
    var token = tab.loadSeq;
    releaseObjectUrl(tab);
    tab.view.innerHTML = '';
    tab.editorEl = null;
    tab.previewEl = null;

    if (tab.kind === 'image') {
      var img = document.createElement('img');
      img.className = 'file-img';
      img.alt = tab.name;
      img.src = PreviewFile.previewUrl(tab.path);
      img.onerror = function () { if (token === tab.loadSeq) showState(tab, '图片加载失败'); };
      tab.view.appendChild(img);
      return;
    }

    if (tab.kind === 'video') {
      var video = document.createElement('video');
      video.className = 'file-video';
      video.src = PreviewFile.previewUrl(tab.path);
      video.controls = true;
      video.onerror = function () { if (token === tab.loadSeq) showState(tab, '视频加载失败'); };
      tab.view.appendChild(video);
      return;
    }

    if (tab.kind === 'audio') {
      var audio = document.createElement('audio');
      audio.className = 'file-audio';
      audio.src = PreviewFile.previewUrl(tab.path);
      audio.controls = true;
      tab.view.appendChild(audio);
      return;
    }

    if (tab.kind === 'pdf') {
      var pdf = document.createElement('iframe');
      pdf.className = 'file-pdf';
      pdf.title = tab.name;
      pdf.src = PreviewFile.previewUrl(tab.path);
      tab.view.appendChild(pdf);
      return;
    }

    if (tab.kind === 'html') {
      renderHtml(tab, token, tab.mode === 'edit');
      return;
    }

    if (tab.kind === 'document') {
      renderDocument(tab, token);
      return;
    }

    if (tab.kind === 'markdown') {
      renderMarkdown(tab, token);
      return;
    }

    if (tab.kind === 'text') {
      renderText(tab, token);
      return;
    }

    PreviewFile.stat(tab.path).then(function (st) {
      if (token !== tab.loadSeq) return;
      binaryCard(tab, st && st.size);
    });
  }

  function setMode(mode) {
    var tab = activeTab();
    if (!tab || !hasModeToggle(tab.kind)) return;
    if (tab.editorEl) {
      tab.content = tab.editorEl.value;
      tab.dirty = tab.content !== tab.saved;
      tab.loadedText = true;
    }
    tab.mode = mode === 'edit' ? 'edit' : 'preview';
    if (tab.kind === 'markdown') {
      if (tab.mode === 'preview' && tab.previewEl) tab.previewEl.innerHTML = PreviewMarkdown.render(tab.content, tab.path);
      syncMarkdownView(tab);
    } else {
      renderTab(tab);
    }
    syncToolbar();
  }

  function saveTab(tab) {
    if (!tab || !isEditable(tab.kind)) return;
    var text = tab.editorEl ? tab.editorEl.value : tab.content;
    fetch('/api/filesystem/write', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path: tab.path, content: text })
    }).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      tab.content = text;
      tab.saved = text;
      tab.dirty = false;
      tab.loadedText = true;
      if (tab.kind === 'markdown' && tab.previewEl) tab.previewEl.innerHTML = PreviewMarkdown.render(text, tab.path);
      if (tab.kind === 'html' && tab.mode === 'preview') renderTab(tab);
      syncToolbar();
      toast('已保存');
    }).catch(function (e) { toast('保存失败：' + (e && e.message || '')); });
  }

  // 新建标签页：空白占位，输入路径或从左侧选文件后转成真实预览标签
  function newBlankTab() {
    var id = 'b' + (++tabSeq);
    var view = document.createElement('div');
    view.className = 'file-view blank-view';
    view.dataset.id = id;
    var pane = document.createElement('div');
    pane.className = 'blank-pane';
    var input = document.createElement('input');
    input.type = 'text';
    input.className = 'blank-input';
    input.placeholder = '输入文件或文件夹路径';
    input.spellcheck = false;
    pane.appendChild(input);
    view.appendChild(pane);
    viewsEl.appendChild(view);
    var tab = { id: id, path: '', name: '新标签页', kind: 'blank', mode: 'preview', view: view, dirty: false };
    tabs.push(tab);
    activate(id);
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') { closeTab(id); return; }
      if (e.key !== 'Enter') return;
      jumpTo(input.value, id);
    });
    setTimeout(function () { input.focus(); }, 0);
  }

  // 路径直达：目录交给资源管理器，文件在当前标签打开（无法识别时提示）
  function jumpTo(raw, blankId) {
    var p = normalizePath(raw);
    if (!p) return;
    fetch('/api/filesystem/stat?path=' + encodeURIComponent(p), { cache: 'no-store' })
      .then(function (r) {
        if (!r.ok) throw new Error('not found');
        return r.json();
      })
      .then(function (d) {
        var real = (d && d.real_path) || p;
        if (d && d.is_dir) {
          if (blankId) closeTab(blankId);
          // 只打开资源管理器，不动文件管理器的目录标签与网格
          if (window.FileTree) window.FileTree.openFolder(real, { fm: false });
          return;
        }
        openFile(real);
      })
      .catch(function () { toast('路径不存在：' + p); });
  }

  function openFile(raw) {
    var path = normalizePath(raw);
    if (!path) return;
    var want = pathKey(path);
    // 当前是空白标签时先移除占位，避免每打开一个文件都多留一个空标签
    var blank = activeTab();
    var blankId = blank && blank.kind === 'blank' ? blank.id : null;
    for (var i = 0; i < tabs.length; i++) {
      if (pathKey(tabs[i].path) === want) {
        var hit = tabs[i];
        if (blankId) closeTab(blankId);   // closeTab 会改动数组，先取到目标再关空白标签
        activate(hit.id);
        return;
      }
    }
    if (blankId) closeTab(blankId);
    var kind = PreviewFile.kindOf(path);
    var tab = {
      id: 'f' + (++tabSeq),
      path: path,
      name: PreviewFile.baseName(path),
      kind: kind,
      mode: kind === 'text' ? 'edit' : 'preview',
      content: '',
      saved: '',
      dirty: false,
      loadedText: false,
      loadSeq: 0
    };
    var view = document.createElement('div');
    view.className = 'file-view';
    view.dataset.id = tab.id;
    tab.view = view;
    viewsEl.appendChild(view);
    tabs.push(tab);
    activate(tab.id);
    renderTab(tab);
  }

  function openTerminal() {
    for (var i = 0; i < tabs.length; i++) {
      if (tabs[i].kind === 'term') { activate(tabs[i].id); return; }
    }
    var tab = {
      id: 't' + (++tabSeq),
      path: '',
      name: '终端',
      kind: 'term',
      mode: 'preview',
      dirty: false
    };
    var view = document.createElement('div');
    view.className = 'file-view term-view';
    view.dataset.id = tab.id;
    tab.view = view;
    viewsEl.appendChild(view);
    tabs.push(tab);
    activate(tab.id);
    if (window.TerminalView) window.TerminalView.mount(view);
  }

  // 预览区所有网页链接统一接管（含 Markdown 自动链接与 HTML 片段），避免插件自身跳走
  document.addEventListener('click', function (ev) {
    if (ev.defaultPrevented || ev.button !== 0) return;
    var a = ev.target && ev.target.closest ? ev.target.closest('a[href]') : null;
    if (!a || a.hasAttribute('download')) return;
    var href = a.getAttribute('href') || '';
    if (!/^(?:https?:\/\/|\/\/)/i.test(href)) return;
    ev.preventDefault();
    try { href = new URL(href, location.href).href; } catch (_) { /* 保留原值 */ }
    openWebLink(href);
  });

  tabNewBtn.addEventListener('click', newBlankTab);
  if (tabTermBtn) tabTermBtn.addEventListener('click', openTerminal);
  if (emptyNewBtn) emptyNewBtn.addEventListener('click', newBlankTab);
  segEl.addEventListener('click', function (e) {
    var btn = e.target && e.target.closest ? e.target.closest('button[data-mode]') : null;
    if (!btn) return;
    setMode(btn.getAttribute('data-mode'));
  });
  saveBtn.addEventListener('click', function () { saveTab(activeTab()); });
  reloadBtn.addEventListener('click', function () {
    var tab = activeTab();
    if (tab) { tab.loadedText = false; renderTab(tab); syncToolbar(); }
  });
  extBtn.addEventListener('click', function () {
    var tab = activeTab();
    if (tab) openExternal(tab);
  });

  window.addEventListener('message', function (e) {
    var m = e.data;
    if (!m || typeof m !== 'object') return;
    if (m.type !== 'event') return;
    if (m.event === 'preview.openFile') {
      // 只打开右侧预览，不定位/展开左侧树；面板过窄时收起侧栏让预览可见
      openFile((m.data || {}).path);
      if (window.FileTree && window.FileTree.ensurePreviewVisible) window.FileTree.ensurePreviewVisible();
      return;
    }
    if (m.event === 'preview.openFolder') {
      // 目录链接：在资源管理器里打开该目录，不占用右侧编辑区
      if (window.FileTree) window.FileTree.openFolder((m.data || {}).path);
      return;
    }
    if (m.event === 'host.unmount') {
      // 宿主重挂帧（布局切换/容器重建）会先发 unmount：把当前文件暂存，
      // 新实例加载后恢复，避免「点蓝链瞬间面板被清空」的竞态。
      var cur = activeTab();
      if (cur && cur.path) {
        try {
          sessionStorage.setItem(RESTORE_KEY, JSON.stringify({ path: cur.path, mode: cur.mode, ts: Date.now() }));
        } catch (_) { /* 隐私模式等场景忽略 */ }
      }
      tabs.forEach(function (t) {
        if (t.kind === 'term' && window.TerminalView) window.TerminalView.dispose(t.view);
        releaseObjectUrl(t);
      });
      tabs = [];
      activeId = null;
      viewsEl.innerHTML = '';
      syncTabs();
      syncToolbar();
    }
  });

  // 读取最近一次被 unmount 打断的预览（6 秒内有效），供新实例自愈恢复
  function takeRestore() {
    try {
      var raw = sessionStorage.getItem(RESTORE_KEY);
      if (!raw) return null;
      sessionStorage.removeItem(RESTORE_KEY);
      var d = JSON.parse(raw);
      if (!d || !d.path || Date.now() - Number(d.ts) > 6000) return null;
      return d;
    } catch (_) { return null; }
  }

  function consumePending() {
    callAction('preview.takePendingFile').then(function (d) {
      var p = d && d.path;
      if (p) { openFile(p); return; }
      return callAction('preview.takePendingFolder').then(function (fd) {
        var folder = fd && fd.path;
        if (folder && window.FileTree) { window.FileTree.openFolder(folder); return; }
        if (tabs.length) return;
        var restore = takeRestore();
        if (restore) openFile(restore.path);
      });
    }).catch(function () {});
  }

  syncTabs();
  syncToolbar();
  if (window.FileTree) window.FileTree.init({ onOpen: openFile });
  consumePending();
  document.addEventListener('visibilitychange', function () {
    if (!document.hidden) consumePending();
  });
  window.addEventListener('focus', consumePending);
  window.PreviewApp = { toast: toast, openTerminal: openTerminal };
})();
