(function () {
  'use strict';

  function sanitize(html, baseDir) {
    var doc = new DOMParser().parseFromString(String(html || ''), 'text/html');
    var blocked = doc.querySelectorAll('script,style,iframe,object,embed,link,meta,form');
    for (var i = 0; i < blocked.length; i++) blocked[i].remove();
    var nodes = doc.querySelectorAll('*');
    for (var j = 0; j < nodes.length; j++) {
      var attrs = Array.prototype.slice.call(nodes[j].attributes);
      for (var k = 0; k < attrs.length; k++) {
        var name = attrs[k].name.toLowerCase();
        var value = attrs[k].value;
        if (name.indexOf('on') === 0) nodes[j].removeAttribute(attrs[k].name);
        else if ((name === 'href' || name === 'src' || name === 'xlink:href') && /^\s*javascript:/i.test(value)) {
          nodes[j].removeAttribute(attrs[k].name);
        }
      }
    }
    rewriteImages(doc, baseDir);
    return doc.body.innerHTML;
  }

  function dirOf(path) {
    var s = String(path || '').replace(/\\/g, '/');
    var i = s.lastIndexOf('/');
    return i > 0 ? s.slice(0, i) : '';
  }

  function fileToPath(ref) {
    var s = ref.slice(7);
    if (s.charAt(0) === '/' && s.charAt(2) === ':') s = s.slice(1);
    try { return decodeURIComponent(s); } catch (_) { return s; }
  }

  // 把 Markdown 里的相对/本地图片路径解析为绝对路径；远程与 data 地址原样保留
  function resolveRef(baseDir, ref) {
    var r = String(ref || '').trim();
    if (!r || r.charAt(0) === '#' || r.slice(0, 2) === '//') return r;
    if (/^[A-Za-z]:[\\/]/.test(r)) return r.replace(/\\/g, '/');
    if (/^[a-z][a-z0-9+.-]*:/i.test(r)) return /^file:\/\//i.test(r) ? fileToPath(r) : r;
    var drive = /^[A-Za-z]:/.test(baseDir) ? baseDir.slice(0, 2) : '';
    if (r.charAt(0) === '/') return drive + r;
    if (!baseDir) return r;
    var parts = baseDir.split('/');
    r.split('/').forEach(function (seg) {
      if (!seg || seg === '.') return;
      if (seg === '..') { if (parts.length > 1) parts.pop(); return; }
      parts.push(seg);
    });
    return parts.join('/');
  }

  function rewriteImages(doc, baseDir) {
    if (!baseDir) return;
    var imgs = doc.querySelectorAll('img[src]');
    for (var i = 0; i < imgs.length; i++) {
      var raw = imgs[i].getAttribute('src');
      var abs = resolveRef(baseDir, raw);
      if (!abs || abs === raw) continue;
      if (!/^[A-Za-z]:[\\/]/.test(abs) && /^[a-z][a-z0-9+.-]*:/i.test(abs)) {
        imgs[i].setAttribute('src', abs);
        continue;
      }
      imgs[i].setAttribute('src', window.PreviewFile.previewUrl(abs));
    }
  }

  function render(source, basePath) {
    var text = String(source == null ? '' : source);
    var baseDir = dirOf(basePath);
    if (window.marked && typeof window.marked.parse === 'function') {
      try {
        return sanitize(window.marked.parse(text, { gfm: true, breaks: true }), baseDir);
      } catch (_) { /* 渲染失败退回纯文本 */ }
    }
    var pre = document.createElement('pre');
    pre.textContent = text;
    return pre.outerHTML;
  }

  window.PreviewMarkdown = { render: render };
})();
