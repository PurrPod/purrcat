/* ============================================================================
 * 「技能」标签：左侧测试记录 + 右侧 l0/l1/l2/l3 报告
 * 报告由后端产出的 stage JSON 在前端拼装为瑞士风 HTML（iframe 隔离样式）。
 * ========================================================================== */
(function () {
  'use strict';
  var EV = window.EV;

  var STAGES = [
    { id: 'l0', label: 'l0' },
    { id: 'l1', label: 'l1' },
    { id: 'l2', label: 'l2' },
    { id: 'l3', label: 'l3' }
  ];

  var L0_LABELS = {
    skill_md_exists: 'SKILL.md 存在',
    frontmatter: 'frontmatter 结构',
    name_present: 'name 字段存在',
    name_format: 'name 格式',
    name_matches_dir: 'name 与目录名一致',
    description_present: 'description 字段存在',
    description_length: 'description 长度',
    skill_md_lines: '正文行数',
    skill_md_tokens: '正文 Tokens'
  };

  var state = {
    workplaces: [],
    activeWp: null,
    evalsContent: '',
    iterations: [],
    iterStages: {},
    l3Tasks: {},
    traceMeta: {},
    activeIteration: null,
    stageTab: 'l0',
    running: false,
    runIterSeen: false
  };

  var sideBodyEl, bodyEl;
  var pollTimer = null;
  var l3PollTimer = null;

  /* ---------------- 数据 ---------------- */
  async function loadWorkplaces() {
    try {
      var list = await EV.api.get('/api/evolve/list?type=skill');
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
        workplace_id: wp.workplace_id, name: wp.name, iteration: iter, type: 'skill'
      }));
      return { stages: data.stages || {}, trace: data.trace || {} };
    } catch (e) {
      return { stages: {}, trace: {} };
    }
  }

  async function loadIterations() {
    var wp = state.activeWp;
    if (!wp) return;
    var iters = [];
    try {
      iters = (await EV.api.get('/api/evolve/test/iterations' + EV.qs({
        workplace_id: wp.workplace_id, type: 'skill'
      }))) || [];
    } catch (e) {
      iters = [];
    }
    if (!state.activeWp || state.activeWp.workplace_id !== wp.workplace_id) return;
    state.iterations = iters;
    state.iterStages = {};
    await Promise.all(iters.map(async function (iter) {
      var rep = await fetchStages(iter, wp);
      state.iterStages[iter] = rep.stages;
      state.traceMeta = rep.trace || state.traceMeta;
    }));
    if (!state.activeWp || state.activeWp.workplace_id !== wp.workplace_id) return;
    if (iters.length) {
      state.activeIteration = iters[iters.length - 1];
      var latestStages = state.iterStages[state.activeIteration] || {};
      if (!(state.running && state.stageTab === 'l3') && !latestStages[state.stageTab]) {
        state.stageTab = firstStage(latestStages);
      }
      if (!latestStages.l3) {
        state.l3Tasks[state.activeIteration] = await fetchL3Tasks(state.activeIteration);
      }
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
      state.traceMeta = rep.trace || state.traceMeta;
    }
    var stages = state.iterStages[iter] || {};
    if (!stages[state.stageTab]) state.stageTab = firstStage(stages);
    if (!stages.l3) {
      state.l3Tasks[iter] = await fetchL3Tasks(iter);
    }
    renderBody();
  }

  function firstStage(stages) {
    for (var i = 0; i < STAGES.length; i += 1) {
      if (stages && stages[STAGES[i].id]) return STAGES[i].id;
    }
    return 'l0';
  }

  function iterationStatus(stages) {
    if (!stages || (!stages.l0 && !stages.l1 && !stages.l2 && !stages.l3)) return 'pending';
    if ((stages.l0 && stages.l0.passed === false) ||
        (stages.l1 && stages.l1.passed === false) ||
        (stages.l2 && stages.l2.passed === false)) return 'fail';
    if (stages.l3 && stages.l3.status === 'error') return 'fail';
    return 'pass';
  }

  /* ---------------- l3 运行中的三节点视图 ---------------- */
  var L3_NODES = [
    { key: 'nd_agent_exec', label: '执行工人' },
    { key: 'nd_agent_review', label: '内容审查员' },
    { key: 'nd_agent_eval', label: 'QA 裁判' }
  ];

  function nodeStatusLabel(state) {
    var s = String(state || '').toLowerCase();
    if (s === 'running' || s === 'starting') return 'RUN';
    if (s === 'completed') return 'DONE';
    if (s === 'error') return 'ERR';
    if (s === 'killed') return 'KILL';
    if (s === 'skipped') return 'SKIP';
    if (s === 'waiting') return 'WAIT';
    return 'IDLE';
  }

  function nodeStatusClass(label) {
    if (label === 'RUN') return 'run';
    if (label === 'DONE') return 'done';
    if (label === 'ERR') return 'err';
    if (label === 'KILL') return 'kill';
    return 'idle';
  }

  async function fetchL3Tasks(iter) {
    var wp = state.activeWp;
    if (!wp) return [];
    var prefix = 'eval_' + wp.workplace_id + '_iter' + iter + '_';
    var list = [];
    try {
      list = (await EV.api.get('/api/tasks')) || [];
    } catch (e) {
      return [];
    }
    var matched = list.filter(function (t) {
      return String(t.id || '').indexOf(prefix) === 0;
    });
    var out = [];
    await Promise.all(matched.map(async function (t) {
      try {
        var st = await EV.api.get('/api/tasks/' + encodeURIComponent(t.id) + '/state');
        out.push({
          task_id: t.id,
          task_name: t.name || t.id,
          state: String(st.state || t.state || ''),
          nodes: st.node_states || st.dag_state || {}
        });
      } catch (e) { /* 单个任务读取失败时跳过 */ }
    }));
    out.sort(function (a, b) { return a.task_id < b.task_id ? -1 : 1; });
    return out;
  }

  function openTask(taskId) {
    try { localStorage.setItem('purrcat.task.pendingId', taskId); } catch (e) { /* 忽略存储失败 */ }
    EV.call('plugin.activate', { plugin_id: 'builtin-task' }).catch(function (e) {
      EV.toast('打开后台任务失败：' + e.message, true);
    });
  }

  function stopL3Poll() {
    if (l3PollTimer) { clearInterval(l3PollTimer); l3PollTimer = null; }
  }

  function renderL3Running(container, iter, tasks) {
    container.innerHTML = '';
    var box = EV.el('div', 'l3run');
    var head = EV.el('div', 'l3run-head');
    head.appendChild(EV.el('span', 'l3run-title', '后台盲测进行中'));
    head.appendChild(EV.el('span', 'l3run-sub', 'Iteration ' + iter + ' · 点击节点打开后台任务'));
    box.appendChild(head);
    if (!tasks.length) box.appendChild(EV.el('div', 'hint', '正在等待任务派发…'));
    tasks.forEach(function (t) {
      var card = EV.el('div', 'l3task');
      var top = EV.el('div', 'l3task-top');
      var nm = EV.el('span', 'l3task-name', t.task_name || t.task_id);
      nm.title = t.task_id;
      top.appendChild(nm);
      var ts = String(t.state || '').toLowerCase();
      top.appendChild(EV.el('span', 'tstate ' + (ts === 'running' || ts === 'starting' ? 'run' : ts === 'error' ? 'err' : 'idle'), String(t.state || 'idle').toUpperCase()));
      card.appendChild(top);
      var row = EV.el('div', 'l3nodes');
      L3_NODES.forEach(function (n) {
        var label = nodeStatusLabel(t.nodes[n.key]);
        var node = EV.el('button', 'l3node ' + nodeStatusClass(label));
        node.type = 'button';
        node.title = '打开后台任务 ' + t.task_id;
        node.appendChild(EV.el('span', 'l3node-name', n.label));
        node.appendChild(EV.el('span', 'l3node-st', label));
        node.onclick = function () { openTask(t.task_id); };
        row.appendChild(node);
      });
      card.appendChild(row);
      box.appendChild(card);
    });
    container.appendChild(box);
  }

  function startL3Poll(iter, container) {
    stopL3Poll();
    function tick() {
      if (!state.activeWp || state.activeIteration !== iter || state.stageTab !== 'l3') {
        stopL3Poll();
        return;
      }
      fetchL3Tasks(iter).then(function (tasks) {
        if (!state.activeWp || state.activeIteration !== iter || state.stageTab !== 'l3') return;
        state.l3Tasks[iter] = tasks;
        fetchStages(iter, state.activeWp).then(function (rep) {
          if (!state.activeWp || state.activeIteration !== iter || state.stageTab !== 'l3') return;
          var stages = rep.stages || {};
          state.traceMeta = rep.trace || state.traceMeta;
          if (stages.l3) {
            stopL3Poll();
            state.iterStages[iter] = stages;
            renderBody();
            return;
          }
          renderL3Running(container, iter, tasks);
        });
      });
    }
    tick();
    l3PollTimer = setInterval(tick, 3000);
  }

  async function runTest() {
    if (!state.activeWp || state.running) return;
    var ok = await EV.confirm({
      title: '运行测试',
      message: '将对「' + state.activeWp.name + '」新开一代测试：\n\n' +
        'l0 SKILL.md 格式校验 → l1 Trigger 激发 → l2 CLI 工具检查 → l3 Skill Eval 盲测。\n' +
        '任一前序阶段失败会立即停止。',
      okLabel: '开始测试'
    });
    if (!ok) return;
    var before = state.iterations.length;
    state.running = true;
    state.runIterSeen = false;
    renderMain();
    EV.api.post('/api/evolve/test/run', {
      type: 'skill', workplace_id: state.activeWp.workplace_id, name: state.activeWp.name
    }).then(function () {
      EV.toast('测试流水线已启动（l0 → l1 → l2 → l3）');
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

  // 每次运行都会新开一代，故轮询等待新目录出现后自动切到那一代；超时则刷新当前列表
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
        workplace_id: wp.workplace_id, type: 'skill'
      })).then(function (iters) {
        iters = iters || [];
        if (iters.length > before) {
          if (!state.runIterSeen) { state.runIterSeen = true; loadIterations(); }
          var latest = iters[iters.length - 1];
          EV.api.get('/api/evolve/test/report' + EV.qs({
            workplace_id: wp.workplace_id, name: wp.name, iteration: latest, type: 'skill'
          })).then(function (data) {
            var stages = data.stages || {};
            state.traceMeta = data.trace || state.traceMeta;
            var terminal = (stages.l0 && stages.l0.passed === false) ||
              (stages.l1 && stages.l1.passed === false) ||
              (stages.l2 && stages.l2.passed === false) || !!stages.l3;
            if (!terminal && tries < 60) { return; }
            stopPoll();
            state.running = false;
            EV.toast(terminal
              ? '测试完成，已载入 Iteration ' + latest
              : '测试仍在后台运行，可稍后点刷新查看', !terminal);
            loadIterations();
          }).catch(function () {
            stopPoll(); state.running = false; loadIterations();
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
        workplace_id: state.activeWp.workplace_id, name: state.activeWp.name, filename: 'evals/evals.json', type: 'skill'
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
        workplace_id: state.activeWp.workplace_id, name: state.activeWp.name, filename: 'evals/evals.json', type: 'skill'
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
      await EV.api.del('/api/evolve/workplace/' + encodeURIComponent(wp.workplace_id) + '?type=skill');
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
    state.l3Tasks = {};
    state.traceMeta = {};
    state.activeIteration = null;
    state.stageTab = 'l0';
    state.running = false;
    renderSide();
    renderMain();
    loadIterations();
  }

  /* ---------------- 左侧（加工沙盒） ---------------- */
  function renderSide() {
    sideBodyEl.innerHTML = '';
    if (!state.workplaces.length) {
      sideBodyEl.appendChild(EV.el('div', 'hint', '暂无技能沙盒'));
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

  function emptyCenter() {
    var c = EV.el('div', 'center');
    c.innerHTML = EV.icon('flask', 36);
    c.appendChild(EV.el('div', 'big', '选择一个技能沙盒'));
    return c;
  }

  /* ---------------- 详情主区 ---------------- */
  function renderBody() {
    stopL3Poll();
    bodyEl.innerHTML = '';
    if (!state.activeWp) { bodyEl.appendChild(emptyCenter()); return; }

    var wrap = EV.el('div', 'pane');
    var left = EV.el('div', 'side');
    left.style.width = '190px';
    var head = EV.el('div', 'side-head');
    head.appendChild(EV.el('span', null, '测试记录'));
    head.appendChild(EV.el('span', 'spacer'));
    var runBtn = EV.el('button', 'ibtn');
    runBtn.innerHTML = EV.icon('plus', 13);
    runBtn.title = state.running ? '测试进行中…' : '新建测试';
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
      right.appendChild(EV.el('div', 'hint', '暂无测试结果，点击左上角加号运行测试。'));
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

      var l3Tasks = state.l3Tasks[state.activeIteration] || [];
      // l1/l2 已通过但 l3 尚未落盘时视为「盲测进行中」；前序失败则不再显示运行态。
      var l3Pending = !stages.l3 &&
        !(stages.l0 && stages.l0.passed === false) &&
        !(stages.l1 && stages.l1.passed === false) &&
        !(stages.l2 && stages.l2.passed === false);
      var prerequisitePassed = stages.l1 && stages.l1.passed &&
        (!stages.l2 || stages.l2.passed);
      if (state.stageTab === 'l3' && l3Pending &&
          (state.running || l3Tasks.length || prerequisitePassed)) {
        var runWrap = EV.el('div', 'report-wrap');
        right.appendChild(runWrap);
        renderL3Running(runWrap, state.activeIteration, l3Tasks);
        startL3Poll(state.activeIteration, runWrap);
      } else {
        var rw = EV.el('div', 'report-wrap');
        var frame = EV.el('iframe', 'report-frame');
        frame.setAttribute('sandbox', 'allow-same-origin');
        frame.srcdoc = buildReport(state.stageTab, stages[state.stageTab], state.activeIteration);
        rw.appendChild(frame);
        right.appendChild(rw);
      }
    }

    wrap.appendChild(left);
    wrap.appendChild(right);
    bodyEl.appendChild(wrap);
  }

  function renderMain() {
    renderBody();
  }

  /* ---------------- 瑞士风报告 ---------------- */
  var REP_ICONS = {
    check: '<path d="m5 13 4 4L19 7"/>',
    x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    alert: '<path d="M12 9v4"/><path d="M12 17h.01"/><path d="M10.3 3.9 2.4 18a2 2 0 0 0 1.7 3h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
    layers: '<path d="M12 3 3 8l9 5 9-5-9-5z"/><path d="m3 13 9 5 9-5"/>',
    coin: '<circle cx="12" cy="12" r="9"/><path d="M12 7v10"/><path d="M9.5 9.5h5"/><path d="M9.5 14.5h5"/>',
    zap: '<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>',
    list: '<path d="M8 6h13"/><path d="M8 12h13"/><path d="M8 18h13"/><path d="M3 6h.01"/><path d="M3 12h.01"/><path d="M3 18h.01"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 8h.01"/><path d="M11 12h1v4h1"/>',
    arrowDown: '<path d="M12 4v16"/><path d="m6 14 6 6 6-6"/>',
    arrow: '<path d="M4 12h16"/><path d="m14 6 6 6-6 6"/>',
    dot: '<circle cx="12" cy="12" r="4"/>'
  };

  var REP_CSS = '*{box-sizing:border-box;margin:0;padding:0}' +
    'html{-webkit-text-size-adjust:100%}' +
    'body{background:#eceae6;color:#0a0a0a;font:15px/1.55 "Helvetica Neue",Helvetica,Arial,"Inter","PingFang SC","Microsoft YaHei",sans-serif;-webkit-font-smoothing:antialiased}' +
    '.page{max-width:1040px;margin:0 auto;background:#fff;min-height:100vh;padding:clamp(28px,4vw,54px) clamp(20px,4vw,60px) clamp(36px,5vw,68px)}' +
    '.masthead{border-bottom:3px solid #0a0a0a;padding-bottom:16px;margin-bottom:22px}' +
    '.kicker{font-size:10.5px;letter-spacing:.2em;text-transform:uppercase;color:#6b6b6b;font-weight:700}' +
    'h1{font-size:clamp(26px,4vw,40px);line-height:1.06;letter-spacing:-.02em;font-weight:700;margin-top:12px;overflow-wrap:anywhere}' +
    '.sub{font-size:14.5px;color:#4a4a4a;margin-top:14px;max-width:62ch}' +
    '.meta{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:1px;background:#e2e2e2;border-top:1px solid #e2e2e2;border-bottom:1px solid #e2e2e2;margin-bottom:clamp(24px,4vw,40px)}' +
    '.meta>div{background:#fff;min-width:0;padding:12px 14px 13px}' +
    '.meta .k{font-size:10px;letter-spacing:.15em;text-transform:uppercase;color:#6b6b6b;font-weight:700}' +
    '.meta .v{font-size:13.5px;margin-top:6px;font-weight:600;word-break:break-word}' +
    'section{margin:0 0 42px}' +
    '.sec-head{display:flex;align-items:baseline;gap:14px;border-bottom:1px solid #0a0a0a;padding-bottom:8px;margin-bottom:18px}' +
    '.sec-num{font-size:12px;font-weight:700;letter-spacing:.12em;color:#e2001a}' +
    'h2{font-size:20px;letter-spacing:-.01em;font-weight:700}' +
    'h3{font-size:14px;font-weight:700;margin:18px 0 8px;letter-spacing:-.005em}' +
    'p{color:#2b2b2b;margin:0 0 10px}' +
    '.sec-body{min-width:0;overflow-x:auto}' +
    '.grid-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:1px;background:#e2e2e2;border:1px solid #e2e2e2;margin-bottom:6px}' +
    '.stat{background:#fff;min-width:0;padding:17px 18px 19px}' +
    '.stat .k{display:flex;align-items:center;gap:7px;font-size:10px;letter-spacing:.15em;text-transform:uppercase;color:#6b6b6b;font-weight:700}' +
    '.stat .k .ic{display:inline-flex;color:#0a0a0a}' +
    '.stat .v{font-size:30px;font-weight:700;letter-spacing:-.02em;margin-top:11px;line-height:1}' +
    '.stat .u{font-size:12px;color:#6b6b6b;font-weight:600;margin-left:5px;letter-spacing:0}' +
    '.stat .d{font-size:12px;color:#6b6b6b;margin-top:9px;line-height:1.5}' +
    '.stat.accent .v{color:#e2001a}' +
    '.stat.ok .v{color:#0f7a43}' +
    '.stat.warn .v{color:#946000}' +
    '.saved{display:flex;align-items:center;gap:20px;flex-wrap:wrap;border:1px solid #0a0a0a;background:#0a0a0a;color:#fff;padding:20px 22px;margin-bottom:34px}' +
    '.saved.flat{background:#f2f1ee;color:#0a0a0a;border-color:#d8d6d1}' +
    '.saved-ic{flex:none;display:flex;align-items:center;justify-content:center;width:52px;height:52px;border:1px solid currentColor;border-radius:50%}' +
    '.saved-main{flex:1;min-width:0}' +
    '.saved-head{font-size:16px;font-weight:700;letter-spacing:-.01em}' +
    '.saved-cmp{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-top:10px;font-size:12px;letter-spacing:.02em;opacity:.82}' +
    '.saved-cmp .cmp b{font-weight:700;text-transform:uppercase;letter-spacing:.1em;font-size:10px;margin-right:7px;opacity:.7}' +
    '.saved-cmp .cmp-arrow{display:inline-flex;opacity:.6}' +
    '.saved-num{flex:none;text-align:right}' +
    '.saved-num .sv{display:block;font-size:34px;font-weight:700;letter-spacing:-.02em;line-height:1}' +
    '.saved.good .saved-num .sv{color:#ff4438}' +
    '.saved-num .su{display:block;font-size:9.5px;letter-spacing:.18em;text-transform:uppercase;opacity:.6;margin-top:6px}' +
    'table{width:100%;border-collapse:collapse;font-size:13.5px;margin:8px 0}' +
    'th{text-align:left;font-size:10px;letter-spacing:.13em;text-transform:uppercase;color:#6b6b6b;font-weight:700;padding:9px 12px;border-bottom:1px solid #0a0a0a;white-space:nowrap}' +
    'td{padding:10px 12px;border-bottom:1px solid #e2e2e2;vertical-align:top;color:#2b2b2b;word-break:break-word}' +
    'tbody tr:last-child td{border-bottom:0}' +
    'code,.mono{font:12px/1.5 ui-monospace,"Cascadia Mono",Consolas,monospace;background:#f2f1ee;padding:2px 5px;border-radius:3px;word-break:break-all;color:#1a1a1a}' +
    '.case{border:1px solid #e2e2e2;border-left:4px solid #0a0a0a;padding:14px 16px 15px;margin-bottom:11px;background:#fff}' +
    '.case.pass{border-left-color:#0f7a43}' +
    '.case.fail{border-left-color:#e2001a}' +
    '.case.warn{border-left-color:#946000}' +
    '.case .t{display:flex;align-items:center;gap:9px;font-size:14.5px;font-weight:700}' +
    '.case .t>span:first-child{flex:1;min-width:0}' +
    '.case .t>.badge{flex:none;margin-left:auto}' +
    '.case .m{display:flex;flex-wrap:wrap;gap:16px;margin-top:9px;font-size:12.5px;color:#6b6b6b}' +
    '.case .m .mi b{color:#0a0a0a;font-weight:700;margin-right:6px;letter-spacing:.02em}' +
    '.case .pn{margin-top:9px;font-size:12.5px;color:#2b2b2b;white-space:pre-wrap;word-break:break-word}' +
    '.badge{display:inline-flex;align-items:center;gap:5px;font-size:10px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;padding:3px 8px;border-radius:999px;background:#f0efec;color:#3a3a3a;white-space:nowrap}' +
    '.badge.ok{background:#e6f4ec;color:#0f7a43}' +
    '.badge.err{background:#fceaea;color:#c40018}' +
    '.badge.warn{background:#fdf3e2;color:#946000}' +
    'ul.clean{list-style:none}' +
    'ul.clean li{position:relative;padding:7px 0 7px 18px;border-bottom:1px solid #f0efec;font-size:13px;color:#2b2b2b}' +
    'ul.clean li:before{content:"";position:absolute;left:0;top:14px;width:6px;height:6px;background:#0a0a0a}' +
    '.note{font-size:12.5px;color:#6b6b6b;border-left:3px solid #e2e2e2;padding:2px 0 2px 13px;margin:12px 0;line-height:1.65;white-space:pre-wrap;word-break:break-word}' +
    'footer{margin-top:38px;border-top:1px solid #e2e2e2;padding-top:14px;display:flex;justify-content:space-between;gap:16px;font-size:10px;letter-spacing:.14em;text-transform:uppercase;color:#9a9a9a}';

  function rIcon(name, size) {
    var body = REP_ICONS[name] || REP_ICONS.dot;
    return '<svg viewBox="0 0 24 24" width="' + (size || 16) + '" height="' + (size || 16) +
      '" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">' + body + '</svg>';
  }
  function rEsc(v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c];
    });
  }
  function rBadge(text, kind) {
    return '<span class="badge' + (kind ? ' ' + kind : '') + '">' + rEsc(text) + '</span>';
  }
  function rStat(o) {
    var ic = o.icon_name ? '<span class="ic">' + rIcon(o.icon_name, 15) + '</span>' : '';
    var un = o.unit ? '<span class="u">' + rEsc(o.unit) + '</span>' : '';
    var ds = o.desc ? '<div class="d">' + rEsc(o.desc) + '</div>' : '';
    return '<div class="stat' + (o.tone ? ' ' + o.tone : '') + '"><div class="k">' + ic + rEsc(o.label) +
      '</div><div class="v">' + rEsc(o.value) + un + '</div>' + ds + '</div>';
  }
  function rStats(items) {
    var inner = (items || []).map(rStat).join('');
    return '<div class="grid-stats">' + inner + '</div>';
  }
  function rNum(n) {
    return Number(n || 0).toLocaleString('en-US');
  }
  function rTokenSavings(saved, baseline, actual) {
    var good = saved > 0;
    var head = good
      ? '该技能让后台盲测任务少花了 ' + rNum(saved) + ' tokens'
      : '该技能暂未带来 token 节省';
    return '<div class="saved ' + (good ? 'good' : 'flat') + '">' +
      '<div class="saved-ic">' + rIcon('arrowDown', 30) + '</div>' +
      '<div class="saved-main">' +
      '<div class="saved-head">' + rEsc(head) + '</div>' +
      '<div class="saved-cmp">' +
      '<span class="cmp"><b>会话轨迹</b>' + rNum(baseline) + ' tokens</span>' +
      '<span class="cmp-arrow">' + rIcon('arrow', 14) + '</span>' +
      '<span class="cmp"><b>技能盲测均值</b>' + rNum(actual) + ' tokens</span>' +
      '</div></div>' +
      '<div class="saved-num"><span class="sv">' + rNum(saved) + '</span>' +
      '<span class="su">TOKENS SAVED</span></div>' +
      '</div>';
  }
  function rCase(o) {
    var status = o.status === 'pass' || o.status === 'fail' || o.status === 'warn' ? o.status : '';
    var label = o.badge_text != null ? o.badge_text : (status === 'pass' ? '通过' : status === 'fail' ? '失败' : status === 'warn' ? '告警' : '');
    var kind = status === 'pass' ? 'ok' : status === 'fail' ? 'err' : status === 'warn' ? 'warn' : '';
    var out = '<div class="case' + (status ? ' ' + status : '') + '"><div class="t"><span>' + rEsc(o.title) + '</span>' +
      (label ? rBadge(label, kind) : '') + '</div>';
    if (o.meta && o.meta.length) {
      out += '<div class="m">' + o.meta.map(function (p) {
        return '<span class="mi"><b>' + rEsc(p[0]) + '</b>' + rEsc(p[1]) + '</span>';
      }).join('') + '</div>';
    }
    (o.notes || []).forEach(function (n) { out += '<div class="pn">' + rEsc(n) + '</div>'; });
    (o.blocks || []).forEach(function (b) { out += b; });
    return out + '</div>';
  }
  function rSection(num, title, body) {
    return '<section><div class="sec-head">' + (num ? '<span class="sec-num">' + rEsc(num) + '</span>' : '') +
      '<h2>' + rEsc(title) + '</h2></div><div class="sec-body">' + body + '</div></section>';
  }
  function rTable(headers, rows) {
    var head = headers.map(function (h) { return '<th>' + rEsc(h) + '</th>'; }).join('');
    var body = rows.map(function (row) {
      return '<tr>' + row.map(function (c) { return '<td>' + c + '</td>'; }).join('') + '</tr>';
    }).join('');
    return '<table><thead><tr>' + head + '</tr></thead><tbody>' + body + '</tbody></table>';
  }
  function rCases(items) {
    return (items || []).map(rCase).join('');
  }
  function rNote(text) { return '<div class="note">' + rEsc(text) + '</div>'; }
  function rBullets(items) {
    return '<ul class="clean">' + (items || []).map(function (i) { return '<li>' + rEsc(i) + '</li>'; }).join('') + '</ul>';
  }
  function reportMeta(data, stage) {
    return [
      ['技能', state.activeWp ? state.activeWp.name : ''],
      ['迭代', 'Iteration ' + state.activeIteration],
      ['阶段', stage],
      ['生成时间', EV.fmtTime((data && (data.finished_at || data.started_at)) || '')]
    ];
  }
  function reportPage(o) {
    var meta = (o.meta || []).map(function (p) {
      return '<div><div class="k">' + rEsc(p[0]) + '</div><div class="v">' + rEsc(p[1]) + '</div></div>';
    }).join('');
    return '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8"/>' +
      '<meta name="viewport" content="width=device-width, initial-scale=1.0"/>' +
      '<title>' + rEsc(o.title) + '</title><style>' + REP_CSS + '</style></head><body><main class="page">' +
      '<header class="masthead"><div class="kicker">' + rEsc(o.kicker || 'PURRCAT · SKILL FACTORY') + '</div>' +
      '<h1>' + rEsc(o.title) + '</h1>' + (o.subtitle ? '<div class="sub">' + rEsc(o.subtitle) + '</div>' : '') + '</header>' +
      (meta ? '<div class="meta">' + meta + '</div>' : '') +
      (o.blocks || []).join('') +
      '<footer><span>' + rEsc(o.footer_left || 'Skill Test Report') + '</span><span>' +
      rEsc(o.footer_right || ('Iteration ' + state.activeIteration)) + '</span></footer></main></body></html>';
  }

  function buildReport(stageId, data, iter) {
    if (!data) {
      return reportPage({
        title: (state.activeWp ? state.activeWp.name : '技能') + ' · ' + stageId,
        subtitle: '该阶段没有产出 JSON。',
        meta: [['技能', state.activeWp ? state.activeWp.name : ''], ['迭代', 'Iteration ' + iter], ['阶段', stageId]],
        blocks: [rNote('本轮迭代没有 ' + stageId + ' 产物（前序阶段未通过时不会继续）。')]
      });
    }
    if (stageId === 'l0') return buildL0(data);
    if (stageId === 'l1') return buildL1(data);
    if (stageId === 'l2') return buildL2(data);
    return buildL3(data);
  }

  function buildL0(d) {
    var metrics = d.metrics || {};
    var checks = Array.isArray(d.checks) ? d.checks : [];
    var passed = checks.filter(function (c) { return c.ok; }).length;
    var blocks = [];
    blocks.push(rStats([
      { label: '格式校验', value: passed + '/' + checks.length, icon_name: 'target', tone: d.passed ? 'ok' : '' },
      { label: '正文行数', value: String(metrics.lines != null ? metrics.lines : '-'), icon_name: 'layers' },
      { label: '正文 Tokens', value: String(metrics.tokens != null ? metrics.tokens : '-'), icon_name: 'coin' },
      { label: 'Description', value: String(metrics.description_length != null ? metrics.description_length : '-'), unit: '字', icon_name: 'list' }
    ]));
    blocks.push(rSection('01', '检查项', checks.map(function (c) {
      return rCase({
        title: L0_LABELS[c.id] || c.id,
        status: c.ok ? 'pass' : 'fail',
        notes: c.detail ? [c.detail] : []
      });
    }).join('') || rNote('没有检查项。')));
    if (Array.isArray(d.errors) && d.errors.length) {
      blocks.push(rSection('02', '错误摘要', rBullets(d.errors)));
    }
    return reportPage({
      title: (state.activeWp ? state.activeWp.name : '技能') + ' · l0 格式校验',
      subtitle: 'SKILL.md 的 frontmatter、字段格式与篇幅静态硬校验结果。',
      meta: reportMeta(d, 'l0'),
      blocks: blocks
    });
  }

  function buildL1(d) {
    var cases = Array.isArray(d.cases) ? d.cases : [];
    var s = d.summary || {};
    var stats = [
      { label: 'Trigger 通过', value: (s.passed || 0) + '/' + (s.total || 0), icon_name: 'zap', tone: d.passed ? 'ok' : '' },
      { label: '失败', value: String(s.failed || 0), icon_name: 'alert', tone: s.failed ? 'warn' : '' }
    ];
    if (s.warnings) stats.push({ label: 'Warning', value: String(s.warnings), icon_name: 'info', tone: 'warn' });
    var blocks = [rStats(stats)];
    if (cases.length) {
      blocks.push(rSection('01', 'Trigger 激发测试', cases.map(function (c) {
        var meta = [['期望', c.should_trigger ? '应触发' : '静默阻断（反例）']];
        if (c.rank != null) meta.push(['排名', '#' + c.rank]);
        if (c.score != null) meta.push(['得分', String(c.score)]);
        var notes = [];
        if (c.detail) notes.push(c.detail);
        notes.push('语义竞争者（Top 3）：' + ((c.competitors || []).join('、') || '无'));
        var cs = c.status === 'pass' ? 'pass' : c.status === 'warn' ? 'warn' : 'fail';
        return rCase({
          title: '案例 ' + c.index + '：' + (c.query || ''),
          status: cs,
          badge_text: cs === 'warn' ? 'Warning' : undefined,
          meta: meta,
          notes: notes
        });
      }).join('')));
    } else {
      blocks.push(rNote(d.error || '没有 Trigger 用例。'));
    }
    return reportPage({
      title: (state.activeWp ? state.activeWp.name : '技能') + ' · l1 Trigger 激发',
      subtitle: '按 evals.json 的 triggers 逐条执行的激发测试结果。',
      meta: reportMeta(d, 'l1'),
      blocks: blocks
    });
  }

  function buildL2(d) {
    var tools = Array.isArray(d.tools) ? d.tools : [];
    var s = d.summary || {};
    var blocks = [];
    if (d.skipped) {
      blocks.push(rNote('l2 已跳过：' + (d.reason || '未提供 CLI 工具（可选）。')));
    } else {
      blocks.push(rStats([
        { label: '注册工具', value: String(s.total || tools.length), icon_name: 'layers' },
        { label: '描述检查通过', value: (s.passed || 0) + '/' + (s.total || tools.length), icon_name: 'check', tone: d.passed ? 'ok' : 'warn' },
        { label: '失败', value: String(s.failed || 0), icon_name: 'alert', tone: s.failed ? 'warn' : '' }
      ]));
    }
    if (tools.length) {
      blocks.push(rTable(['工具名称', '帮助摘要', '参数', '状态', '问题'], tools.map(function (t) {
        var params = Array.isArray(t.params) ? t.params : [];
        var paramText = params.length ? params.map(function (p) {
          return String(p);
        }).join('；') : '无';
        var status = !t.describe_ok ? ['不可用', 'err']
          : t.schema_ok ? ['帮助完整', 'ok'] : ['帮助不完整', ''];
        return [
          '<span class="mono">' + rEsc(t.name || t.script || '') + '</span>',
          rEsc(t.description || '未填写描述'),
          rEsc(paramText),
          rBadge(status[0], status[1]),
          rEsc([].concat(t.issues || [], t.warnings || []).join('；'))
        ];
      })));
    } else if (!d.skipped) {
      blocks.push(rNote('注册表为空，没有可检查的 CLI 工具。'));
    }
    var unregistered = Array.isArray(d.unregistered) ? d.unregistered : [];
    if (unregistered.length) blocks.push(rNote('未注册脚本（内部辅助，不进入工具面板）：' + unregistered.join('、')));
    var issues = Array.isArray(d.issues) ? d.issues : [];
    if (issues.length) blocks.push(rNote('问题：' + issues.join('；')));
    var warnings = Array.isArray(d.warnings) ? d.warnings : [];
    if (warnings.length) blocks.push(rNote('提示：' + warnings.join('；')));
    return reportPage({
      title: (state.activeWp ? state.activeWp.name : '技能') + ' · l2 CLI 工具描述检查',
      subtitle: d.skipped ? '未提供 CLI 工具，跳过。' : '只检查注册脚本能否自描述，不执行真实工具。',
      meta: reportMeta(d, 'l2'),
      blocks: blocks
    });
  }

  function buildL3(d) {
    var blocks = [];
    if (d.status === 'skipped') blocks.push(rNote('l3 已跳过：' + (d.reason || '')));
    else if (d.status === 'error') blocks.push(rNote('l3 执行失败：' + (d.reason || '')));

    // trace2skill：来源会话累计 token 与盲测均值对比（黑色横幅）
    var benchmark = parseInt((state.traceMeta || {}).consumed_total || 0, 10) || 0;
    var tokenVals = (Array.isArray(d.cases) ? d.cases : []).map(function (c) {
      return parseInt(c.tokens || 0, 10) || 0;
    });
    if (benchmark > 0 && tokenVals.length) {
      var meanTokens = Math.round(tokenVals.reduce(function (a, b) { return a + b; }, 0) / tokenVals.length);
      if (meanTokens > 0) blocks.push(rTokenSavings(benchmark - meanTokens, benchmark, meanTokens));
    }

    var s = (d.summary && d.summary.with_skill) || {};
    var stats = [{
      label: '盲测通过',
      value: (d.cases_passed || 0) + '/' + (d.cases_total || 0),
      icon_name: 'target',
      tone: d.cases_total && d.cases_passed === d.cases_total ? 'ok' : ''
    }];
    if (s.pass_rate && s.pass_rate.mean != null) {
      stats.push({ label: '通过率', value: Math.round(s.pass_rate.mean * 100) + '%', icon_name: 'check' });
    }
    if (s.tokens && s.tokens.mean != null) {
      stats.push({ label: '平均 Tokens', value: String(s.tokens.mean), icon_name: 'coin' });
    }
    if (s.time_seconds && s.time_seconds.mean != null) {
      stats.push({ label: '平均耗时', value: String(s.time_seconds.mean), unit: 's', icon_name: 'clock' });
    }
    blocks.push(rStats(stats));

    var cases = Array.isArray(d.cases) ? d.cases : [];
    var caseHtml = cases.map(function (c, idx) {
      var inner = [];
      var judge = c.judge || {};
      if (judge.success_reason) inner.push(rNote('裁判结论：' + judge.success_reason));
      var ar = Array.isArray(judge.assertion_results) ? judge.assertion_results : [];
      if (ar.length) {
        inner.push('<h3>断言核对</h3>');
        inner.push(rTable(['断言', '结果', '证据'], ar.map(function (r) {
          return [rEsc(r.text || ''), rBadge(r.passed ? '通过' : '未通过', r.passed ? 'ok' : 'err'), rEsc(r.evidence || '')];
        })));
      }
      var mis = Array.isArray(judge.misleading_issues) ? judge.misleading_issues : [];
      if (judge.misleading || mis.length) {
        inner.push('<h3>误导性内容</h3>');
        inner.push(rTable(['技能原文', '为什么误导'], mis.map(function (m) {
          return [rEsc(m.quote || ''), rEsc(m.why || '')];
        })));
      }
      var dims = (c.skill_review && c.skill_review.dimensions) || {};
      var dimRows = [
        ['generality', '通用性'],
        ['structure', '文件结构'],
        ['clarity', '表达清晰度']
      ].filter(function (p) { return dims[p[0]]; }).map(function (p) {
        return [rEsc(p[1]), String(dims[p[0]].score != null ? dims[p[0]].score : '-'), rEsc(dims[p[0]].comment || '')];
      });
      if (dimRows.length) {
        inner.push('<h3>技能内容评审</h3>');
        inner.push(rTable(['维度', '评分', '评论'], dimRows));
      }
      var scripts = (c.skill_review && c.skill_review.scripts) || {};
      var scriptTools = Array.isArray(scripts.tools) ? scripts.tools : [];
      var scriptIssues = Array.isArray(scripts.issues) ? scripts.issues : [];
      if (scripts.provided || scriptTools.length || scriptIssues.length) {
        inner.push('<h3>脚本可用性与描述</h3>');
        if (scriptTools.length) {
          inner.push(rTable(['工具名称', '--help', '描述一致', '问题'], scriptTools.map(function (t) {
            return [
              '<span class="mono">' + rEsc(t.name || t.script || '') + '</span>',
              rBadge(t.help_ok ? '可用' : '不可用', t.help_ok ? 'ok' : 'err'),
              rBadge(t.description_matches ? '一致' : '不一致', t.description_matches ? 'ok' : 'err'),
              rEsc(Array.isArray(t.issues) ? t.issues.join('；') : '')
            ];
          })));
        } else {
          inner.push(rNote('该技能未注册 CLI 工具。'));
        }
        if (scriptIssues.length) inner.push(rNote('脚本问题：' + scriptIssues.join('；')));
      }
      var toolUse = (c.judge && c.judge.tool_usability) || {};
      var usedTools = Array.isArray(toolUse.tools) ? toolUse.tools : [];
      var toolIssues = Array.isArray(toolUse.issues) ? toolUse.issues : [];
      if (toolUse.checked || usedTools.length || toolIssues.length) {
        inner.push('<h3>工具实际使用</h3>');
        if (usedTools.length) {
          var schemaOk = usedTools.every(function (t) {
            return typeof t.used === 'boolean' && typeof t.worked === 'boolean';
          });
          if (!schemaOk) inner.push(rNote('裁判工具结果缺少 used/worked 字段，报告不符合 schema，请重跑 l3。'));
          inner.push(rTable(['工具名称', '是否使用', '是否可用', '问题', '说明'], usedTools.map(function (t) {
            var used = t.used === true;
            var worked = t.worked === true;
            return [
              '<span class="mono">' + rEsc(t.name || '') + '</span>',
              rBadge(t.used == null ? '未记录' : (used ? '已使用' : '未使用'), used ? 'ok' : ''),
              rBadge(t.worked == null ? '未记录' : (worked ? '可用' : '异常'), worked ? 'ok' : (t.worked === false ? 'err' : '')),
              rEsc(Array.isArray(t.issues) && t.issues.length ? t.issues.join('；') : ''),
              rEsc(t.evidence || '')
            ];
          })));
        } else {
          inner.push(rNote('本用例未涉及 CLI 工具调用。'));
        }
        if (toolIssues.length) inner.push(rNote('工具问题：' + toolIssues.join('；')));
      }
      return rCase({
        title: '用例 ' + (c.case_id || (idx + 1)),
        status: c.pass ? 'pass' : 'fail',
        meta: [
          ['耗时', (c.time_seconds != null ? c.time_seconds : '-') + 's'],
          ['Tokens', String(c.tokens != null ? c.tokens : '-')]
        ],
        notes: c.reason ? [c.reason] : [],
        blocks: inner
      });
    }).join('');
    blocks.push(rSection('01', '自动化盲测（with_skill）', caseHtml || rNote('没有盲测用例。')));

    return reportPage({
      title: (state.activeWp ? state.activeWp.name : '技能') + ' · l3 Skill Eval',
      subtitle: '隔离沙盒中的盲测结果，含 QA 裁判与技能内容评审。',
      meta: reportMeta(d, 'l3'),
      blocks: blocks
    });
  }

  /* ---------------- 弹窗 ---------------- */
  // 报告渲染工具同时供其它标签复用，避免重复维护一份瑞士风 CSS
  EV.report = {
    page: reportPage,
    stats: rStats,
    section: rSection,
    case: rCase,
    cases: rCases,
    table: rTable,
    note: rNote,
    badge: rBadge,
    esc: rEsc,
    icon: rIcon,
    tokenSavings: rTokenSavings
  };

  function openEvalsModal() {
    loadEvalsJson().then(function () {
      var textarea = EV.el('textarea', 'editor-area');
      textarea.style.minHeight = '300px';
      textarea.style.whiteSpace = 'pre';
      textarea.value = state.evalsContent;
      textarea.spellcheck = false;
      textarea.oninput = function () { state.evalsContent = textarea.value; };
      EV.modal({
        title: 'evals.json — 评测用例',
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

  /* ---------------- 入口 ---------------- */
  EV.defineTab('skill', '技能', {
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
