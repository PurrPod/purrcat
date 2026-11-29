(function () {
  'use strict';

  var IMAGE = ['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'ico', 'avif', 'svg'];
  var VIDEO = ['mp4', 'webm', 'mov', 'm4v', 'ogv', 'ogg', 'avi', 'mkv'];
  var AUDIO = ['mp3', 'wav', 'flac', 'm4a', 'aac', 'oga', 'opus'];
  var PDF = ['pdf'];
  var DOCUMENT = ['docx', 'xlsx', 'xls', 'pptx'];
  var MARKDOWN = ['md', 'markdown', 'mdx'];
  var HTML = ['html', 'htm'];
  var TEXT = [
    'txt', 'text', 'log', 'csv', 'tsv', 'json', 'jsonc', 'json5', 'yaml', 'yml', 'toml', 'ini', 'cfg', 'conf',
    'env', 'properties', 'xml', 'sql', 'graphql', 'gql',
    'py', 'pyw', 'js', 'mjs', 'cjs', 'jsx', 'ts', 'tsx', 'mts', 'cts', 'vue', 'svelte',
    'css', 'scss', 'sass', 'less', 'styl', 'stylus',
    'sh', 'bash', 'zsh', 'fish', 'bat', 'cmd', 'ps1', 'psm1',
    'go', 'rs', 'java', 'kt', 'kts', 'c', 'cc', 'cpp', 'cxx', 'h', 'hh', 'hpp', 'cs',
    'php', 'rb', 'swift', 'lua', 'pl', 'r', 'dart', 'scala', 'clj', 'ex', 'exs', 'erl', 'hs', 'ml', 'fs', 'vb',
    'asm', 's', 'tex', 'diff', 'patch', 'gitignore', 'dockerignore', 'editorconfig'
  ];
  var PLAIN_NAMES = ['dockerfile', 'makefile', 'license', 'readme', 'changelog', '.gitignore', '.env'];

  function baseName(path) {
    var s = String(path || '').replace(/\\/g, '/').replace(/\/+$/, '');
    return s.split('/').pop() || s;
  }

  function extOf(path) {
    var name = baseName(path);
    var i = name.lastIndexOf('.');
    return i >= 0 ? name.slice(i + 1).toLowerCase() : '';
  }

  function kindOf(path) {
    var ext = extOf(path);
    if (MARKDOWN.indexOf(ext) >= 0) return 'markdown';
    if (IMAGE.indexOf(ext) >= 0) return 'image';
    if (VIDEO.indexOf(ext) >= 0) return 'video';
    if (AUDIO.indexOf(ext) >= 0) return 'audio';
    if (PDF.indexOf(ext) >= 0) return 'pdf';
    if (DOCUMENT.indexOf(ext) >= 0) return 'document';
    if (HTML.indexOf(ext) >= 0) return 'html';
    if (TEXT.indexOf(ext) >= 0) return 'text';
    var name = baseName(path).toLowerCase();
    if (PLAIN_NAMES.indexOf(name) >= 0) return 'text';
    return 'binary';
  }

  // ---- 彩色资源图标（参考系统资源管理器的着色习惯） ----
  var ARCHIVE = ['zip', 'rar', '7z', 'tar', 'gz', 'bz2', 'xz', 'tgz'];
  var FOLDER_SVG =
    '<svg class="ic" viewBox="0 0 32 32" aria-hidden="true">'
    + '<path d="M3 9.5A2.5 2.5 0 0 1 5.5 7h7l3 3h10.5A2.5 2.5 0 0 1 28.5 12.5V24a2.5 2.5 0 0 1-2.5 2.5H5.5A2.5 2.5 0 0 1 3 24z" fill="#f5c33b"/>'
    + '<path d="M3 12h25.5v2.2H3z" fill="#e3a92c" opacity=".55"/>'
    + '</svg>';
  var DRIVE_SVG =
    '<svg class="ic" viewBox="0 0 32 32" aria-hidden="true">'
    + '<rect x="3.5" y="9" width="25" height="14" rx="3" fill="#9aa4b2"/>'
    + '<rect x="6.5" y="12" width="19" height="4.2" rx="1.6" fill="#d6dde7"/>'
    + '<circle cx="24.5" cy="19.6" r="1.7" fill="#3ecf6a"/>'
    + '</svg>';
  var ICON_COLOR = {
    word: '#2b579a', excel: '#217346', ppt: '#c43e1c', pdf: '#d93025',
    markdown: '#5b8def', html: '#e8710a', image: '#2ea44f', video: '#8e44ad',
    audio: '#e5487a', archive: '#b8860b', code: '#0e9888', text: '#8a94a6', binary: '#8a94a6'
  };
  function isDrivePath(path) { return /^[A-Za-z]:\/$/.test(String(path || '').replace(/\\/g, '/')); }
  // 图标分类比 kindOf 更细：Office 三种、压缩包、代码各自着色
  function iconKind(path) {
    var ext = extOf(path);
    if (ext === 'docx' || ext === 'doc') return 'word';
    if (ext === 'xlsx' || ext === 'xls') return 'excel';
    if (ext === 'pptx' || ext === 'ppt') return 'ppt';
    if (ARCHIVE.indexOf(ext) >= 0) return 'archive';
    if (IMAGE.indexOf(ext) >= 0) return 'image';
    if (VIDEO.indexOf(ext) >= 0) return 'video';
    if (AUDIO.indexOf(ext) >= 0) return 'audio';
    if (PDF.indexOf(ext) >= 0) return 'pdf';
    if (MARKDOWN.indexOf(ext) >= 0) return 'markdown';
    if (HTML.indexOf(ext) >= 0) return 'html';
    var k = kindOf(path);
    if (k === 'text') return 'code';
    return k;
  }
  function labelOf(ik, path) {
    if (ik === 'word') return 'W';
    if (ik === 'excel') return 'X';
    if (ik === 'ppt') return 'P';
    if (ik === 'pdf') return 'PDF';
    if (ik === 'markdown') return 'M';
    if (ik === 'html' || ik === 'code') return '</>';
    if (ik === 'archive') return 'ZIP';
    var ext = extOf(path).toUpperCase();
    return ext ? ext.slice(0, 3) : '';
  }
  function iconSvg(path, isDir) {
    if (isDir) return isDrivePath(path) ? DRIVE_SVG : FOLDER_SVG;
    var ik = iconKind(path);
    var label = labelOf(ik, path);
    var color = ICON_COLOR[ik] || ICON_COLOR.binary;
    var size = label.length > 2 ? 6.5 : 9;
    return '<svg class="ic" viewBox="0 0 32 32" aria-hidden="true">'
      + '<path d="M7 3h11l7 7v19a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z" fill="' + color + '"/>'
      + '<path d="M18 3l7 7h-7z" fill="#ffffff" opacity=".45"/>'
      + (label
        ? '<text x="15" y="24.5" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-size="' + size
          + '" font-weight="700" fill="#ffffff">' + label.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;') + '</text>'
        : '')
      + '</svg>';
  }

  function badge(kind, path) {
    if (kind === 'image') return 'IMG';
    if (kind === 'video') return 'VID';
    if (kind === 'audio') return 'AUD';
    if (kind === 'pdf') return 'PDF';
    if (kind === 'document') {
      var ext = extOf(path).toUpperCase();
      return ext ? ext.slice(0, 4) : 'DOC';
    }
    if (kind === 'markdown') return 'MD';
    if (kind === 'html') return '<>';
    if (kind === 'text') {
      var ext = extOf(path).toUpperCase();
      return ext ? ext.slice(0, 4) : 'TXT';
    }
    var e = extOf(path).toUpperCase();
    return e ? e.slice(0, 4) : 'FILE';
  }

  function previewUrl(path) {
    return '/api/filesystem/preview?path=' + encodeURIComponent(path);
  }

  function documentUrl(path) {
    return '/api/filesystem/document?path=' + encodeURIComponent(path);
  }

  // 本地 Office 引擎转 PDF（未安装 LibreOffice 时接口返回 501，调用方回退 Markdown）
  function officePdfUrl(path) {
    return '/api/filesystem/office-pdf?path=' + encodeURIComponent(path);
  }

  function absolutePreviewUrl(path) {
    return window.location.origin + previewUrl(path);
  }

  function read(path) {
    return fetch('/api/filesystem/read?path=' + encodeURIComponent(path), { cache: 'no-store' })
      .then(function (r) {
        if (!r.ok) throw new Error(r.status === 404 ? '文件不存在，可能已被移动或重命名' : 'HTTP ' + r.status);
        return r.json();
      })
      .then(function (d) { return String((d && d.content) || ''); });
  }

  function stat(path) {
    return fetch('/api/filesystem/stat?path=' + encodeURIComponent(path), { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; });
  }

  // 原生对话框返回值结构不固定（数组 / filePaths / paths / path），统一拆成路径数组
  function pickPaths(input) {
    if (!input) return [];
    if (typeof input === 'string') return [input];
    if (Array.isArray(input)) {
      var out = [];
      input.forEach(function (item) {
        pickPaths(item).forEach(function (p) { out.push(p); });
      });
      return out;
    }
    if (Array.isArray(input.filePaths)) return input.filePaths.slice();
    if (Array.isArray(input.paths)) return input.paths.slice();
    if (typeof input.path === 'string') return [input.path];
    return [];
  }

  function sizeText(bytes) {
    var n = Number(bytes);
    if (!isFinite(n) || n < 0) return '';
    if (n < 1024) return n + ' B';
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + ' KB';
    if (n < 1024 * 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + ' MB';
    return (n / 1024 / 1024 / 1024).toFixed(2) + ' GB';
  }

  window.PreviewFile = {
    baseName: baseName,
    extOf: extOf,
    kindOf: kindOf,
    iconKind: iconKind,
    iconSvg: iconSvg,
    badge: badge,
    previewUrl: previewUrl,
    documentUrl: documentUrl,
    officePdfUrl: officePdfUrl,
    absolutePreviewUrl: absolutePreviewUrl,
    read: read,
    stat: stat,
    pickPaths: pickPaths,
    sizeText: sizeText
  };
})();
