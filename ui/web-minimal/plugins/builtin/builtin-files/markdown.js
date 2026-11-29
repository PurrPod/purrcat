(function () {
  'use strict';

  function sanitize(html) {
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
    return doc.body.innerHTML;
  }

  function render(source) {
    var text = String(source == null ? '' : source);
    if (window.marked && typeof window.marked.parse === 'function') {
      try {
        return sanitize(window.marked.parse(text, { gfm: true, breaks: true }));
      } catch (_) { /* 渲染失败退回纯文本 */ }
    }
    var pre = document.createElement('pre');
    pre.textContent = text;
    return pre.outerHTML;
  }

  window.PreviewMarkdown = { render: render };
})();
