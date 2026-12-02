/* ============================================================================
 * 「MCP」标签：左侧测试记录 + 右侧 l0/l1/l2 报告
 * 阶段 JSON 由后端串行流水线产出，前端复用 skill.js 暴露的 EV.report 渲染。
 * ========================================================================== */
(function () {
  'use strict';
  var EV = window.EV;
  var R = EV.report;

  var STAGES = [
    { id: 'l0', label: 'l0' },
    { id: 'l1', label: 'l1' },
    { id: 'l2', label: 'l2' }
  ];

  var state = {
    workplaces: [],
    activeWp: null,
    evalsContent: '',
    iterations: [],
    iterStages: {},
    iterHtml: {},
    activeIteration: null,
    stageTab: 'l0',
    running: false
  };

  var sideBodyEl, bodyEl;
  var pollTimer = null;

  /* ---------------- 数据 ---------------- */
  async function loadWorkplaces() {
    try {
      var list = await EV.api.get('/api/evolve/list?type=mcp');
      state.workplaces = Array.isArray(list) ? list : [];
    } catch (e) {
      state.workplaces = [];
    }
    if (state.activeWp && !state.workplaces.some(function (w) { return w.workplace_id === state.activeWp.workplace_id; })) {
      state.activeWp = null;
    }
    renderSide();
    renderMain();
  }

  async function fetchStages(iter, wp) {
    try {
      var data = await EV.api.get('/api/evolve/test/report' + EV.qs({
        workplace_id: wp.workplace_id, name: wp.name, iteration: iter, type: 'mcp'
      }));
      return { stages: data.stages || {}, html: data.report_html || '' };
    } catch (e) {
      return { stages: {}, html: '' };
    }
  }

  async function loadIterations() {
    var wp = state.activeWp;
    if (!wp) return;
    var iters = [];
    try {
      iters = (await EV.api.get('/api/evolve/test/iterations' + EV.qs({
        workplace_id: wp.workplace_id, type: 'mcp'
      }))) || [];
    } catch (e) {
      iters = [];
    }
    if (!state.activeWp || state.activeWp.workplace_id !== wp.workplace_id) return;
    state.iterations = iters;
    state.iterStages = {};
    state.iterHtml = {};
    for (var i = 0; i < iters.length; i += 1) {
      var rep = await fetchStages(iters[i], wp);
      state.iterStages[iters[i]] = rep.stages;
      state.iterHtml[iters[i]] = rep.html;
    }
    if (!state.activeWp || state.activeWp.workplace_id !== wp.workplace_id) return;
    if (iters.length) {
      state.activeIteration = iters[iters.length - 1];
      var stages = state.iterStages[state.activeIteration] || {};
      if (!stages[state.stageTab]) state.stageTab = firstStage(stages);
    } else {
      state.activeIteration = null;
      state.stageTab = 'l0';
    }
    renderBody();
  }

  async function selectIteration(iter) {
    state.activeIteration = iter;
    if (!state.iterStages[iter]) {
      var rep = await fetchStages(iter, state.activeWp);
      state.iterStages[iter] = rep.stages;
      state.iterHtml[iter] = rep.html;
    }
    var stages = state.iterStages[iter] || {};
    if (!stages[state.stageTab]) state.stageTab = firstStage(stages);
    renderBody();
  }

  function firstStage(stages) {
    for (var i = 0; i < STAGES.length; i += 1) {
      if (stages && stages[STAGES[i].id]) return STAGES[i].id;
    }
    return 'l0';
  }

  function iterationStatus(stages) {
    if (!stages || (!stages.l0 && !stages.l1 && !stages.l2)) return 'pending';
    if (stages.l0 && stages.l0.passed === false) return 'fail';
    if (stages.l1 && stages.l1.passed === false) return 'fail';
    if (stages.l2 && stages.l2.passed === false) return 'fail';
    return 'pass';
  }

  function runTest() {
    if (!state.activeWp || state.running) return;
    var before = state.iterations.length;
    state.running = true;
    renderMain();
    EV.api.post('/api/evolve/test/run', {
      type: 'mcp', workplace_id: state.activeWp.workplace_id, name: state.activeWp.name
    }).then(function () {
      EV.toast('已启动 l0 → l1 → l2 串行测试，完成后自动跳转到对应迭代');
      pollNewIteration(before);
    }).catch(function (e) {
      state.running = false;
      renderMain();
      EV.toast('触发测试失败：' + e.message, true);
    });
  }

  function stopPoll() {
    if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
  }

  function pollNewIteration(before) {
    stopPoll();
    var wp = state.activeWp;
    if (!wp) { state.running = false; renderMain(); return; }
    var tries = 0;
    pollTimer = setInterval(function () {
      if (!state.activeWp || state.activeWp.workplace_id !== wp.workplace_id) {
        stopPoll(); state.running = false; renderMain(); return;
      }
      tries += 1;
      EV.api.get('/api/evolve/test/iterations' + EV.qs({
        workplace_id: wp.workplace_id, type: 'mcp'
      })).then(function (iters) {
        iters = iters || [];
        if (iters.length > before) {
          var latest = iters[iters.length - 1];
          EV.api.get('/api/evolve/test/report' + EV.qs({
            workplace_id: wp.workplace_id, name: wp.name, iteration: latest, type: 'mcp'
          })).then(function (data) {
            var stages = data.stages || {};
            var terminal = !!stages.l2 ||
              (stages.l0 && stages.l0.passed === false) ||
              (stages.l1 && stages.l1.passed === false);
            if (!terminal && tries < 60) return;
            stopPoll();
            state.running = false;
            EV.toast('测试完成，已载入 Iteration ' + latest);
            loadIterations();
          }).catch(function () {
            stopPoll();
            state.running = false;
            loadIterations();
          });
        } else if (tries >= 60) {
          stopPoll();
          state.running = false;
          EV.toast('测试仍在后台运行，可稍后点刷新查看', true);
          loadIterations();
        }
      }).catch(function () {
        if (tries >= 60) { stopPoll(); state.running = false; renderMain(); }
      });
    }, 5000);
  }

  async function loadEvalsJson() {
    if (!state.activeWp) return;
    try {
      var data = await EV.api.get('/api/evolve/file' + EV.qs({
        workplace_id: state.activeWp.workplace_id, name: state.activeWp.name,
        filename: 'evals/evals.json', type: 'mcp'
      }));
      state.evalsContent = data.content || '';
    } catch (e) {
      state.evalsContent = '// 加载失败：' + e.message;
    }
  }

  async function saveEvalsJson() {
    if (!state.activeWp) return;
    try {
      await EV.api.put('/api/evolve/file' + EV.qs({
        workplace_id: state.activeWp.workplace_id, name: state.activeWp.name,
        filename: 'evals/evals.json', type: 'mcp'
      }), { content: state.evalsContent });
      EV.toast('evals.json 已保存');
    } catch (e) {
      EV.toast('保存失败：' + e.message, true);
    }
  }

  async function deleteWorkplace(wp) {
    var ok = await EV.confirm({
      title: '清理沙盒',
      message: '确定要彻底清理「' + wp.name + '」的沙盒工作区吗？\n此操作不可逆；已合并成功的沙盒清理不会影响正式库。',
      okLabel: '彻底清理', danger: true
    });
    if (!ok) return;
    try {
      await EV.api.del('/api/evolve/workplace/' + encodeURIComponent(wp.workplace_id) + '?type=mcp');
      EV.toast('沙盒已彻底清理');
      if (state.activeWp && state.activeWp.workplace_id === wp.workplace_id) state.activeWp = null;
      await loadWorkplaces();
    } catch (e) {
      EV.toast('清理失败：' + e.message, true);
    }
  }

  function selectWorkplace(wp) {
    if (!wp) return;
    if (state.activeWp && state.activeWp.workplace_id === wp.workplace_id) return;
    state.activeWp = wp;
    state.iterations = [];
    state.iterStages = {};
    state.iterHtml = {};
    state.activeIteration = null;
    state.stageTab = 'l0';
    state.running = false;
    renderSide();
    renderMain();
    loadIterations();
  }

  /* ---------------- 渲染 ---------------- */
  function renderSide() {
    sideBodyEl.innerHTML = '';
    if (!state.workplaces.length) {
      sideBodyEl.appendChild(EV.el('div', 'hint', '暂无 MCP 沙盒'));
      return;
    }
    state.workplaces.forEach(function (wp) {
      var sel = state.activeWp && state.activeWp.workplace_id === wp.workplace_id;
      var item = EV.el('div', 'item' + (sel ? ' on' : ''));
      var nm = EV.el('div', 'item-name');
      nm.appendChild(EV.el('span', 'nm', wp.name));
      item.appendChild(nm);
      var x = EV.el('button', 'item-x');
      x.title = '清理沙盒';
      x.innerHTML = EV.icon('trash', 14);
      x.onclick = function (e) { e.stopPropagation(); deleteWorkplace(wp); };
      item.appendChild(x);
      item.onclick = function () { selectWorkplace(wp); };
      sideBodyEl.appendChild(item);
    });
  }

  function renderBody() {
    bodyEl.innerHTML = '';
    if (!state.activeWp) {
      var c = EV.el('div', 'center');
      c.innerHTML = EV.icon('server', 36);
      c.appendChild(EV.el('div', 'big', '选择一个 MCP 沙盒'));
      bodyEl.appendChild(c);
      return;
    }

    var wrap = EV.el('div', 'pane');
    var left = EV.el('div', 'side');
    left.style.width = '190px';
    var head = EV.el('div', 'side-head');
    head.appendChild(EV.el('span', null, '测试记录'));
    head.appendChild(EV.el('span', 'spacer'));
    var runBtn = EV.el('button', 'ibtn');
    runBtn.innerHTML = EV.icon('play', 13);
    runBtn.title = state.running ? '测试进行中…' : '运行测试';
    runBtn.disabled = !state.activeWp || state.running;
    runBtn.onclick = runTest;
    head.appendChild(runBtn);
    var refresh = EV.el('button', 'ibtn');
    refresh.innerHTML = EV.icon('refresh', 13);
    refresh.title = '刷新测试记录';
    refresh.disabled = !state.activeWp;
    refresh.classList.toggle('spin', state.running);
    refresh.onclick = loadIterations;
    head.appendChild(refresh);
    var evalsBtn = EV.el('button', 'ibtn');
    evalsBtn.innerHTML = EV.icon('edit', 13);
    evalsBtn.title = '编辑 evals.json';
    evalsBtn.disabled = !state.activeWp;
    evalsBtn.onclick = openEvalsModal;
    head.appendChild(evalsBtn);
    left.appendChild(head);

    var lb = EV.el('div', 'side-body');
    if (!state.iterations.length) lb.appendChild(EV.el('div', 'hint', '暂无测试记录'));
    state.iterations.forEach(function (iter) {
      var stages = state.iterStages[iter] || {};
      var st = iterationStatus(stages);
      var card = EV.el('div', 'iter-card' + (state.activeIteration === iter ? ' on' : ''));
      card.appendChild(EV.el('span', 'iter-no', 'Iteration ' + iter));
      var ic = EV.el('span', 'iter-ic ' + st);
      ic.innerHTML = EV.icon(st === 'pass' ? 'check' : st === 'fail' ? 'x' : 'dot', 13);
      card.appendChild(ic);
      card.onclick = function () { selectIteration(iter); };
      lb.appendChild(card);
    });
    left.appendChild(lb);

    var right = EV.el('div', 'main');
    var stages = state.activeIteration != null ? (state.iterStages[state.activeIteration] || {}) : {};
    if (state.activeIteration == null) {
      right.appendChild(EV.el('div', 'hint', '暂无测试结果，点击左上角运行按钮开始测试。'));
    } else {
      var bar = EV.el('div', 'subtabs');
      var seg = EV.el('div', 'seg');
      STAGES.forEach(function (s) {
        var b = EV.el('button', state.stageTab === s.id ? 'on' : '', s.label);
        b.type = 'button';
        b.onclick = function () { state.stageTab = s.id; renderBody(); };
        seg.appendChild(b);
      });
      bar.appendChild(EV.el('span', 'spacer'));
      bar.appendChild(seg);
      right.appendChild(bar);

      var rw = EV.el('div', 'report-wrap');
      var frame = EV.el('iframe', 'report-frame');
      frame.setAttribute('sandbox', 'allow-same-origin');
      frame.setAttribute('title', 'MCP 测试报告');
      frame.srcdoc = buildReport(
        state.stageTab,
        stages[state.stageTab],
        state.activeIteration,
        state.iterHtml[state.activeIteration]
      );
      rw.appendChild(frame);
      right.appendChild(rw);
    }

    wrap.appendChild(left);
    wrap.appendChild(right);
    bodyEl.appendChild(wrap);
  }

  function renderMain() {
    renderBody();
  }

  /* ---------------- 阶段报告 ---------------- */
  function code(text) {
    return '<pre class="code">' + R.esc(text) + '</pre>';
  }

  function reportMeta(stage) {
    return [
      ['MCP Server', state.activeWp ? state.activeWp.name : ''],
      ['迭代', 'Iteration ' + state.activeIteration],
      ['阶段', stage],
      ['生成时间', EV.fmtTime(new Date())]
    ];
  }

  function page(stage, title, subtitle, blocks) {
    return R.page({
      title: (state.activeWp ? state.activeWp.name : 'MCP') + ' · ' + title,
      subtitle: subtitle,
      meta: reportMeta(stage),
      blocks: blocks,
      kicker: 'PURRCAT · MCP FACTORY',
      footer_left: 'MCP Test Report',
      footer_right: 'Iteration ' + state.activeIteration
    });
  }

  function buildReport(stageId, data, iter, legacyHtml) {
    if (!data) {
      // 历史迭代尚无 l0/l1/l2 JSON 时，直接展示归档的旧 HTML 报告
      if (legacyHtml) return legacyHtml;
      return R.page({
        title: (state.activeWp ? state.activeWp.name : 'MCP') + ' · ' + stageId,
        subtitle: '该阶段没有产出 JSON。',
        meta: [
          ['MCP Server', state.activeWp ? state.activeWp.name : ''],
          ['迭代', 'Iteration ' + iter],
          ['阶段', stageId]
        ],
        blocks: [R.note('本轮迭代没有 ' + stageId + ' 产物（前序阶段未通过时不会继续）。')],
        kicker: 'PURRCAT · MCP FACTORY'
      });
    }
    if (stageId === 'l0') return buildL0(data);
    if (stageId === 'l1') return buildL1(data);
    return buildL2(data);
  }

  function buildL0(d) {
    var checks = Array.isArray(d.checks) ? d.checks : [];
    var passed = checks.filter(function (c) { return c.ok; }).length;
    var tools = (d.metrics || {}).tools;
    var blocks = [R.stats([
      { label: '配置与结构', value: passed + '/' + checks.length, icon_name: 'target', tone: d.passed ? 'ok' : '' },
      { label: '工具模块', value: String(tools != null ? tools : '-'), icon_name: 'server' }
    ])];
    blocks.push(R.section('01', '检查项', R.cases(checks.map(function (c) {
      return {
        title: c.id,
        status: c.ok ? 'pass' : 'fail',
        notes: c.detail ? [c.detail] : []
      };
    })) || R.note('没有检查项。')));
    if (Array.isArray(d.errors) && d.errors.length) {
      blocks.push(R.section('02', '错误摘要', R.note(d.errors.join('\n'))));
    }
    return page('l0', 'l0 配置与结构', 'mcp_config.json 格式与 app / server / tools 源码结构静态校验。', blocks);
  }

  function buildL1(d) {
    var s = d.summary || {};
    var tools = Array.isArray(d.tools) ? d.tools : [];
    var cases = Array.isArray(d.cases) ? d.cases : [];
    var stats = [
      { label: '注册工具', value: String(s.tools || 0), icon_name: 'server', tone: s.tools ? 'ok' : '' },
      { label: '用例通过', value: (s.passed || 0) + '/' + (s.total || 0), icon_name: 'check', tone: d.passed ? 'ok' : '' },
      { label: '失败', value: String(s.failed || 0), icon_name: 'x', tone: s.failed ? 'accent' : '' }
    ];
    var blocks = [R.stats(stats)];
    blocks.push(R.section('01', '工具注册矩阵', tools.length
      ? R.table(['工具名称', '功能描述', '参数量'], tools.map(function (t) {
        return ['<span class="mono">' + R.esc(t.name) + '</span>', R.esc(t.description || '未填写描述'), String(t.params) + ' 个'];
      }))
      : R.note('没有注册成功的工具。')));
    if (Array.isArray(d.errors) && d.errors.length) {
      blocks.push(R.section('02', '错误摘要', R.note(d.errors.join('\n'))));
    }
    blocks.push(R.section('03', '执行用例', cases.length
      ? R.cases(cases.map(function (c) {
        var meta = [
          ['工具', c.tool || ''],
          ['入参', JSON.stringify(c.arguments || {})],
          ['状态', c.status || 'exception']
        ];
        if (!c.passed && c.reason) meta.push(['原因', c.reason]);
        var evidence = c.error ? code(c.error) : code(c.result || '（空结果）');
        return {
          title: '用例 ' + c.index + '：' + (c.description || c.tool || ''),
          status: c.passed ? 'pass' : 'fail',
          meta: meta,
          blocks: [evidence]
        };
      }))
      : R.note('没有执行用例结果。')));
    return page('l1', 'l1 工具注册与执行', '协议层工具注册快照与 evals 执行用例的真实结果。', blocks);
  }

  function buildL2(d) {
    var s = d.summary || {};
    var cases = Array.isArray(d.cases) ? d.cases : [];
    var stats = [
      { label: 'Trigger 通过', value: (s.passed || 0) + '/' + (s.total || 0), icon_name: 'zap', tone: d.passed ? 'ok' : '' },
      { label: '失败', value: String(s.failed || 0), icon_name: 'alert', tone: s.failed ? 'warn' : '' }
    ];
    if (s.warnings) stats.push({ label: 'Warning', value: String(s.warnings), icon_name: 'info', tone: 'warn' });
    var blocks = [R.stats(stats)];
    if (Array.isArray(d.errors) && d.errors.length) {
      blocks.push(R.note(d.errors.join('\n')));
    }
    blocks.push(R.section('01', '意图检索测试', cases.length
      ? R.cases(cases.map(function (c) {
        var meta = [
          ['期望工具', c.expected_tool || '静默阻断（无）'],
          ['结果', c.detail || '']
        ];
        if (c.rank != null) meta.push(['排名', '#' + c.rank]);
        if (c.score != null) meta.push(['得分', String(c.score)]);
        return {
          title: '案例 ' + c.index + '：' + (c.query || ''),
          status: c.status === 'pass' ? 'pass' : c.status === 'warn' ? 'warn' : 'fail',
          badge_text: c.status === 'warn' ? 'Warning' : undefined,
          meta: meta,
          notes: ['语义竞争排布（Top K）：' + ((c.competitors || []).join('；') || '无')]
        };
      }))
      : R.note('没有 Trigger 用例结果。')));
    return page('l2', 'l2 意图检索', '按 evals.json 的 triggers 逐条执行的语义竞争与唤醒结果。', blocks);
  }

  /* ---------------- 弹窗 ---------------- */
  function openEvalsModal() {
    loadEvalsJson().then(function () {
      var textarea = EV.el('textarea', 'editor-area');
      textarea.style.minHeight = '300px';
      textarea.style.whiteSpace = 'pre';
      textarea.value = state.evalsContent;
      textarea.spellcheck = false;
      textarea.oninput = function () { state.evalsContent = textarea.value; };
      EV.modal({
        title: 'evals.json — 测试用例',
        width: '720px',
        flush: true,
        node: textarea,
        actions: [
          { label: '取消' },
          { label: '保存', kind: 'primary', onClick: function (h) { saveEvalsJson(); h.close(); } }
        ]
      });
    });
  }

  EV.defineTab('mcp', 'MCP工具', {
    mount: function (root) {
      var side = EV.el('div', 'side');
      var sideHead = EV.el('div', 'side-head');
      sideHead.appendChild(EV.el('span', null, '加工沙盒'));
      sideHead.appendChild(EV.el('span', 'spacer'));
      EV.attachSideToggle(side, sideHead);
      side.appendChild(sideHead);
      sideBodyEl = EV.el('div', 'side-body');
      side.appendChild(sideBodyEl);
      root.appendChild(side);

      var main = EV.el('div', 'main');
      bodyEl = EV.el('div', 'main');
      bodyEl.style.flex = '1';
      bodyEl.style.minHeight = '0';
      main.appendChild(bodyEl);
      root.appendChild(main);

      renderMain();
      loadWorkplaces();
    },
    onShow: function () { loadWorkplaces(); },
    openDetail: selectWorkplace
  });
})();
