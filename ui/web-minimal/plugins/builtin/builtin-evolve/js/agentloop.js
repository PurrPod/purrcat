/* ============================================================================
 * 「Agent Loop」标签：与完整模式 AgentLoopEditor 对齐
 *   paradigm（~/.purrcat/paradigms/*.yaml）的查看与编辑：
 *   五个 Hook 的动作编排（含触发时机 / 检查语义 / 参数约束 / 技能选择）
 * ========================================================================== */
(function () {
  'use strict';
  var EV = window.EV;

  var HOOK_META = [
    { key: 'on_build_system_prompt', color: '#FFD27D', label: '构建系统提示词时', desc: '系统提示词生成后，可注入内容、文件或技能。' },
    { key: 'on_input_received', color: '#F0A868', label: '收到输入时', desc: '用户消息进入时，检查关键词或补充上下文。' },
    { key: 'on_loop_start', color: '#7FB8E6', label: '循环开始时', desc: '单次任务循环开始时执行一次。' },
    { key: 'on_loop_epoch', color: '#8CC98F', label: '每轮循环迭代时', desc: '每轮模型迭代前执行，可按轮次延迟或间隔触发。' },
    { key: 'on_loop_end', color: '#E8909A', label: '循环结束时', desc: '判断本轮能否结束，或把失败原因打回循环。' },
    { key: 'on_tools_executed', color: '#B597E0', label: '工具执行后', desc: '本批工具执行完成后检查调用或注入提示。' }
  ];
  var HOOK_KEYS = HOOK_META.map(function (h) { return h.key; });
  var HOOK_KEY_SET = {};
  HOOK_KEYS.forEach(function (k) { HOOK_KEY_SET[k] = true; });



  var ACTION_TYPES = [
    { type: 'injection', label: '提示注入', hint: '把一段文本注入上下文' },
    { type: 'search', label: '搜索', hint: '检索技能、记忆或网络，把结果注入上下文' },
    { type: 'file_operation', label: '文件操作', hint: '读取、写入、追加或删除文件' },
    { type: 'skill_info', label: '技能注入', hint: '把选中的技能说明或全文注入上下文' },
    { type: 'mcp_info', label: 'MCP 注入', hint: '把选定 MCP 服务器的工具名或工具详情注入上下文' },
    { type: 'tool_use_check', label: '工具使用检查', hint: '检查本轮是否按约定调用了工具' },
    { type: 'keyword_check', label: '关键词检查', hint: '输入命中关键词时注入提示', onlyHook: 'on_input_received' },
    { type: 'command_run', label: '命令执行', hint: '把 command + args 交给文件管理终端执行，不注入提示' }
  ];
  function actionLabel(type) {
    for (var i = 0; i < ACTION_TYPES.length; i++) if (ACTION_TYPES[i].type === type) return ACTION_TYPES[i].label;
    return type;
  }

  var FIELD_SCHEMA = {
    injection: [
      { key: 'content', label: '注入内容', kind: 'textarea', ph: '注入给 Agent 的提示文本（可用 @RULES/@SOUL/@MEMORY/@MEMO5/@SYS/@USERQUERY/@PLAN/@BUDGET 等直接引用其内容）' }
    ],
    // 搜索：用 query 调 Search 工具检索能力/记忆/网络，把结果注入给 Agent
    search: [
      { key: 'query', label: '搜索内容', kind: 'text', ph: '可用 @USERQUERY 等 @引用 拼进搜索内容' },
      { key: 'route', label: '搜索路由', kind: 'select', options: ['local', 'skill', 'mcp', 'memory', 'web', 'all'] },
      { key: 'limit', label: '返回条数', kind: 'number', ph: '默认 5（1–15）' },
      { key: 'min_score', label: '置信度阈值', kind: 'number', ph: '默认 0.30（0–1）' }
    ],
    file_operation: [
      { key: 'action', label: '操作', kind: 'select', options: ['read', 'exist_check', 'write_in', 'add_in', 'delete'] },
      { key: 'path', label: '路径', kind: 'text', ph: '例如 @RULES / @SYS（系统信息）/ agent_vm/xxx.txt（此处不展开，按路径读取）' },
      { key: 'content', label: '写入内容', kind: 'textarea', ph: 'write_in / add_in 时写入的内容', when: { key: 'action', in: ['write_in', 'add_in'] } },
      { key: 'failed_prompt', label: '失败提示', kind: 'text' },
      { key: 'max_count', label: '最大失败次数', kind: 'number', ph: '默认 1；一轮内超过即放弃拦截' }
    ],
    skill_info: [
      { key: 'type', label: '注入方式', kind: 'select', options: ['info', 'full'], default: 'info', ph: 'info 只给名称与描述；full 注入整份 SKILL.md' },
      { key: 'failed_prompt', label: '失败提示', kind: 'text' },
      { key: 'max_count', label: '最大失败次数', kind: 'number', ph: '默认 1；一轮内超过即放弃拦截' }
    ],
    mcp_info: [
      { key: 'type', label: '注入方式', kind: 'select', options: ['info', 'full'], default: 'info', ph: 'info 只给工具名；full 额外给描述与参数' },
      { key: 'failed_prompt', label: '失败提示', kind: 'text' },
      { key: 'max_count', label: '最大失败次数', kind: 'number', ph: '默认 1；一轮内超过即放弃拦截' }
    ],
    tool_use_check: [
      { key: 'name', label: '工具名', kind: 'text', ph: '例如 Memo' },
      { key: 'successed_prompt', label: '成功提示', kind: 'text' },
      { key: 'failed_prompt', label: '失败提示', kind: 'text' },
      { key: 'max_count', label: '最大失败次数', kind: 'number', ph: '默认 1；一轮内超过即放弃拦截' }
    ],
    command_run: [
      { key: 'command', label: '可执行文件', kind: 'text', ph: '例如 python / node / git；命令会交给文件管理里的终端执行' }
    ],
    // in检查：仅「收到输入时」可用（此时送入钩子的消息恒为 type=user）
    keyword_check: [
      { key: 'keyword', label: '关键词', kind: 'text', ph: '要检查的关键词' },
      { key: 'type', label: '消息类型', kind: 'text', ph: '本钩子收到的恒为 user，留空即不限' },
      { key: 'successed_prompt', label: '成功提示', kind: 'text', ph: '命中时注入' },
      { key: 'failed_prompt', label: '失败提示', kind: 'text', ph: '未命中时注入；不写则没有产出' },
      { key: 'max_count', label: '最大失败次数', kind: 'number', ph: '默认 1；一轮内超过即放弃拦截' }
    ]
  };
  function isPlainObject(v) { return !!v && typeof v === 'object' && !Array.isArray(v); }
  function clone(v) { return JSON.parse(JSON.stringify(v)); }
  function parseScalar(text) {
    var t = String(text).trim();
    if (t === 'true') return true;
    if (t === 'false') return false;
    if (t !== '' && !isNaN(Number(t))) return Number(t);
    return t;
  }

  var state = {
    files: [],
    defaultName: 'default',
    activeName: '',
    rootMeta: {},
    hooks: emptyHooks(),
    extraHooks: {},
    loading: false,
    view: null,
    modelNames: null,
    baseline: '',
    dirty: false,
    workplaces: [],                                // 沙盒内（AgentLoop 工厂加工中的产物）
    sandboxCtx: null,                              // 当前编辑的是沙盒产物时为 {workplace_id, name}；否则 null
    drawers: { sandbox: true, library: true }      // 左侧分类抽屉的展开状态
  };

  // 「特殊引用说明」：与后端 hook_handler.py 的 PATH_ALIASES / CONTENT_ALIASES 保持一致。
  // 这些符号在非 file_operation 的字符串参数里会展开成具体内容，在 file_operation 里按路径解析（@SYS 例外）
  var REFS = [
    { k: '@RULES', d: '系统规则指南', to: '内容可引用 · src/agent/system_rules/RULES.md' },
    { k: '@SOUL', d: '人格设定', to: '内容可引用 · ~/.purrcat/core/SOUL.md' },
    { k: '@MEMORY', d: '长期记忆', to: '内容可引用 · ~/.purrcat/core/MEMORY.md' },
    { k: '@MEMO / @MEMO5', d: '最近 n 条短期记忆（默认 5，最多 30）', to: '内容可引用 · 不写数字时取 5 条' },
    { k: '@SYS', d: '实时系统信息（不读文件）', to: '内容可引用 · OS / 主机名 / CPU / GPU / AgentVM 路径' },
    { k: '@USERQUERY', d: '本次收到的 type=user 输入，多条按换行拼接', to: '内容可引用 · 仅带 received_messages 的「收到输入时」钩子' },
    { k: '@PLAN', d: '当前会话最近一次 BrainStorm 落盘的总计划', to: '内容可引用 · 无计划时展开为「暂无 BrainStorm 计划」' },
    { k: '@BUDGET', d: '当前上下文使用率', to: '内容可引用 · 形如 38% of 500k；无上下文时为 0% of 0k' },
    { k: '@TASKSPACE', d: '任务空间绝对路径', to: '内容可引用 · 仅 enable 含 worker 的范式；含 main 时校验报错' }
  ];

  var sideBodyEl, toolbarEl, bodyEl;
  var activeEditorRefresh = null;   // 动作编辑弹窗打开时，用于重建弹窗内表单

  function emptyHooks() {
    var h = {};
    HOOK_KEYS.forEach(function (k) { h[k] = []; });
    return h;
  }
  function makeActionId(hookKey) {
    return hookKey + '-' + Math.random().toString(36).slice(2, 9);
  }
  function toActions(hookKey, arr) {
    if (!Array.isArray(arr)) return [];
    var out = [];
    arr.forEach(function (item, i) {
      if (!isPlainObject(item)) return;
      var keys = Object.keys(item);
      if (!keys.length) return;
      var type = keys[0];
      var cfg = item[type];
      out.push({ id: hookKey + '-' + i + '-' + type, type: type, config: isPlainObject(cfg) ? clone(cfg) : {} });
    });
    return out;
  }

  function buildDoc() {
    var doc = {};
    Object.keys(state.rootMeta).forEach(function (k) { doc[k] = state.rootMeta[k]; });
    var hooks = {};
    Object.keys(state.extraHooks).forEach(function (k) { hooks[k] = state.extraHooks[k]; });
    HOOK_KEYS.forEach(function (k) {
      hooks[k] = (state.hooks[k] || []).map(function (a) {
        var o = {};
        o[a.type] = a.config;
        return o;
      });
    });
    doc.hooks = hooks;
    return doc;
  }
  function applyDoc(data) {
    data = data || {};
    state.rootMeta = {};
    state.extraHooks = {};
    state.hooks = emptyHooks();
    state.view = null;
    Object.keys(data).forEach(function (k) {
      if (k === 'hooks') return;
      state.rootMeta[k] = data[k];
    });
    var hooks = data.hooks;
    if (isPlainObject(hooks)) {
      Object.keys(hooks).forEach(function (k) {
        if (HOOK_KEY_SET[k]) state.hooks[k] = toActions(k, hooks[k]);
        else state.extraHooks[k] = hooks[k];
      });
    }
  }
  function refreshDirty() {
    state.dirty = JSON.stringify(buildDoc()) !== state.baseline;
  }
  function touch() { refreshDirty(); renderToolbar(); }

  /* ---------------- 数据 ---------------- */
  async function loadFileList() {
    try {
      var data = await EV.api.get('/api/paradigms');
      state.files = (data && data.files) || [];
      if (data && data.default) state.defaultName = data.default;
    } catch (e) {
      state.files = [];
      EV.toast('获取 paradigm 列表失败：' + e.message, true);
    }
    if (state.activeName && !state.sandboxCtx && !state.files.some(function (f) { return f.name === state.activeName; })) {
      state.activeName = '';
    }
    renderSide();
    renderMain();
  }

  async function openFile(name) {
    if (state.dirty) {
      var ok = await EV.confirm({
        title: '未保存的修改',
        message: '当前文件有未保存的修改，切换到「' + name + '」将丢弃这些修改。确定继续吗？',
        okLabel: '继续切换'
      });
      if (!ok) return;
    }
    state.loading = true;
    renderMain();
    try {
      var data = await EV.api.get('/api/paradigms/' + encodeURIComponent(name));
      applyDoc(data && data.data);
      state.activeName = name;
      state.sandboxCtx = null;
      state.baseline = JSON.stringify(buildDoc());
      state.dirty = false;
    } catch (e) {
      EV.toast('加载失败：' + e.message, true);
    }
    state.loading = false;
    renderSide();
    renderMain();
  }

  // 打开沙盒内 AgentLoop 产物：载入范式编辑器（可编辑，保存回写沙盒 <name>.yaml）
  async function openSandboxAgentLoop(wp) {
    if (state.dirty) {
      var ok = await EV.confirm({
        title: '未保存的修改',
        message: '当前有未保存的修改，切换到沙盒产物「' + wp.name + '」将丢弃这些修改。确定继续吗？',
        okLabel: '继续切换'
      });
      if (!ok) return;
    }
    state.loading = true;
    renderMain();
    try {
      var q = EV.qs({ workplace_id: wp.workplace_id, name: wp.name });
      var data = await EV.api.get('/api/evolve/paradigm' + q);
      applyDoc(data && data.data);
      state.activeName = wp.name;
      state.sandboxCtx = { workplace_id: wp.workplace_id, name: wp.name };
      state.baseline = JSON.stringify(buildDoc());
      state.dirty = false;
      EV.toast('已载入沙盒产物 ' + wp.name + '.yaml');
    } catch (e) {
      EV.toast('载入沙盒产物失败：' + e.message, true);
    }
    state.loading = false;
    renderSide();
    renderMain();
  }

  async function save() {
    if (!state.activeName) return;
    // 沙盒模式：直接回写沙盒 <name>.yaml
    if (state.sandboxCtx) {
      var c = state.sandboxCtx;
      try {
        var q = EV.qs({ workplace_id: c.workplace_id, name: c.name });
        await EV.api.post('/api/evolve/paradigm' + q, { data: buildDoc() });
        state.baseline = JSON.stringify(buildDoc());
        state.dirty = false;
        renderToolbar();
        renderBody();
        EV.toast('已保存到沙盒：' + c.name + '.yaml');
      } catch (e) {
        EV.toast('保存到沙盒失败：' + e.message, true);
      }
      return;
    }
    try {
      await EV.api.post('/api/paradigms/' + encodeURIComponent(state.activeName), { data: buildDoc() });
      state.baseline = JSON.stringify(buildDoc());
      state.dirty = false;
      renderToolbar();
      renderBody();
      EV.toast('已保存 ' + state.activeName + '.yaml');
    } catch (e) {
      EV.toast('保存失败：' + e.message, true);
    }
  }

  // 仅默认 default.yaml：恢复为随包模板（用户其它自定义 loop 不受影响）
  async function resetDefault() {
    var ok = await EV.confirm({
      title: '恢复默认 Agent Loop',
      message: '将把 default.yaml 覆盖为随包默认模板，当前修改会丢失。确定恢复吗？',
      okLabel: '恢复默认', danger: true
    });
    if (!ok) return;
    try {
      await EV.api.post('/api/paradigms/reset', {});
      state.dirty = false;
      await openFile(state.defaultName);
      EV.toast('已恢复默认 Agent Loop');
    } catch (e) {
      EV.toast('恢复失败：' + e.message, true);
    }
  }

  async function deleteFile(name) {
    var ok = await EV.confirm({
      title: '删除 Paradigm',
      message: '确定要删除 paradigm「' + name + '」？该操作不可恢复！',
      okLabel: '删除', danger: true
    });
    if (!ok) return;
    try {
      await EV.api.del('/api/paradigms/' + encodeURIComponent(name));
      EV.toast('已删除 ' + name);
      if (state.activeName === name) {
        state.activeName = '';
        state.hooks = emptyHooks();
        state.rootMeta = {};
        state.extraHooks = {};
        state.baseline = '';
        state.dirty = false;
      }
      await loadFileList();
      renderMain();
    } catch (e) {
      EV.toast('删除失败：' + e.message, true);
    }
  }

  /* ---------------- 渲染：左列表（分类：沙盒内 / 正式库） ---------------- */
  function renderSide() {
    sideBodyEl.innerHTML = '';

    // 分类一：沙盒内（AgentLoop 工厂加工中的产物）
    var sandboxDrawer = EV.drawer(
      '沙盒内', state.workplaces.length, state.drawers.sandbox,
      function (open) { state.drawers.sandbox = open; },
      function (body) { renderSandboxList(body); }
    );
    sideBodyEl.appendChild(sandboxDrawer);

    // 分类二：正式库（已发布范式）
    sideBodyEl.appendChild(EV.drawer(
      '正式库', state.files.length, state.drawers.library,
      function (open) { state.drawers.library = open; },
      function (body) { renderFileList(body); }
    ));
  }

  // 沙盒内：列出 AgentLoop 工厂加工中的产物（点击载入范式编辑器编辑）
  async function loadWorkplaces() {
    state.workplaces = await EV.sandboxList('agentloop');
    renderSide();
  }

  // 彻底清理沙盒工作区（不可逆；不影响正式库）
  async function deleteWorkplace(wp) {
    var ok = await EV.confirm({
      title: '清理沙盒',
      message: '确定要彻底清理「' + wp.name + '」的沙盒工作区吗？\n此操作不可逆；已合并成功的沙盒清理不会影响正式库。',
      okLabel: '彻底清理', danger: true
    });
    if (!ok) return;
    try {
      await EV.api.del('/api/evolve/workplace/' + encodeURIComponent(wp.workplace_id) + '?type=agentloop');
      EV.toast('沙盒已彻底清理');
      if (state.sandboxCtx && state.sandboxCtx.workplace_id === wp.workplace_id) {
        state.sandboxCtx = null;
        state.activeName = '';
        renderMain();
      }
      await loadWorkplaces();
    } catch (e) {
      EV.toast('清理失败：' + e.message, true);
    }
  }

  function renderSandboxList(body) {
    if (!state.workplaces.length) {
      body.appendChild(EV.el('div', 'hint', '暂无 AgentLoop 沙盒'));
      return;
    }
    state.workplaces.forEach(function (wp) {
      var on = state.sandboxCtx && state.sandboxCtx.workplace_id === wp.workplace_id;
      var item = EV.el('div', 'item' + (on ? ' on' : ''));
      var nm = EV.el('div', 'item-name');
      nm.innerHTML = EV.icon('loop', 14);
      nm.appendChild(EV.el('span', 'nm', wp.name));
      item.appendChild(nm);
      var x = EV.el('button', 'item-x');
      x.title = '清理沙盒';
      x.innerHTML = EV.icon('trash', 14);
      x.onclick = function (e) { e.stopPropagation(); deleteWorkplace(wp); };
      item.appendChild(x);
      item.title = '在编辑器中打开沙盒产物，编辑后保存回写 ' + wp.name + '.yaml';
      item.onclick = function () { openSandboxAgentLoop(wp); };
      body.appendChild(item);
    });
  }

  // 特殊引用说明：不再常驻左列表，改为工具栏按钮唤起的详情弹窗
  function showRefsModal() {
    var body = EV.el('div', 'refs');
    REFS.forEach(function (r) {
      var box = EV.el('div', 'ref');
      box.appendChild(EV.el('div', 'ref-k', r.k + '  ' + r.d));
      box.appendChild(EV.el('div', 'ref-d', r.to));
      body.appendChild(box);
    });
    body.appendChild(EV.el('div', 'hint', '@SYS 在 file_operation.read 中直接注入系统信息；其余内容符号在 file_operation 里不展开，按路径解析。路径还支持 @PLAN、@RULES / @SOUL / @MEMORY、@TASKSPACE/… 以及 agent_vm/…、.purrcat/…、src/… 前缀。'));
    EV.modal({ title: '特殊引用说明', node: body, width: '520px' });
  }

  function renderFileList(body) {
    if (!state.files.length) {
      body.appendChild(EV.el('div', 'hint', '暂无 paradigm 文件。'));
      return;
    }
    state.files.forEach(function (f) {
      var item = EV.el('div', 'item' + (state.activeName === f.name ? ' on' : ''));
      var nm = EV.el('div', 'item-name');
      nm.appendChild(EV.el('span', 'nm', f.name));
      if (f.is_default) nm.appendChild(EV.el('span', 'chip', '默认'));
      item.appendChild(nm);
      if (f.is_default) {
        var reset = EV.el('button', 'item-reset');
        reset.title = '恢复默认：把 default.yaml 覆盖为随包模板';
        reset.innerHTML = EV.icon('refresh', 14);
        reset.onclick = function (e) { e.stopPropagation(); resetDefault(); };
        item.appendChild(reset);
      } else {
        var x = EV.el('button', 'item-x');
        x.title = '删除 ' + f.name;
        x.innerHTML = EV.icon('trash', 14);
        x.onclick = function (e) { e.stopPropagation(); deleteFile(f.name); };
        item.appendChild(x);
      }
      item.onclick = function () { if (state.activeName !== f.name) openFile(f.name); };
      body.appendChild(item);
    });
  }

  /* ---------------- 渲染：工具栏 ---------------- */
  function renderToolbar() {
    toolbarEl.innerHTML = '';
    if (state.dirty) toolbarEl.appendChild(EV.el('span', 'chip warn', '未保存'));
    toolbarEl.appendChild(EV.el('span', 'spacer'));

    var refsBtn = EV.el('button', 'ibtn');
    refsBtn.innerHTML = EV.icon('info', 14);
    refsBtn.title = '特殊引用说明：@RULES / @SOUL / @MEMORY / @MEMO / @SYS / @USERQUERY / @PLAN / @BUDGET / @TASKSPACE';
    refsBtn.onclick = showRefsModal;
    toolbarEl.appendChild(refsBtn);

    // 恢复默认：仅默认 default.yaml 页面可见
    if (!state.sandboxCtx && state.activeName && state.activeName === state.defaultName) {
      var resetBtn = EV.el('button', 'btn');
      resetBtn.innerHTML = EV.icon('refresh', 14);
      resetBtn.appendChild(EV.el('span', null, '恢复默认'));
      resetBtn.title = '把默认 default.yaml 覆盖为随包模板（其它自定义 loop 不受影响）';
      resetBtn.onclick = resetDefault;
      toolbarEl.appendChild(resetBtn);
    }

    var saveBtn = EV.el('button', 'btn primary');
    saveBtn.innerHTML = EV.icon('save', 14);
    var saveText = '保存';
    saveBtn.appendChild(EV.el('span', null, state.dirty ? saveText + ' *' : saveText));
    saveBtn.disabled = !state.activeName;
    saveBtn.onclick = save;
    toolbarEl.appendChild(saveBtn);
  }

  /* ---------------- 渲染：字段控件 ---------------- */
  function fieldRow(labelText, control, desc) {
    var f = EV.el('div', 'field');
    f.appendChild(EV.el('label', null, labelText));
    f.appendChild(control);
    if (desc) f.appendChild(EV.el('div', 'desc', desc));
    return f;
  }

  function commitField(action, key, value) {
    if (value === '' || value === undefined || value === null) delete action.config[key];
    else action.config[key] = value;
    touch();
  }

  function fieldControl(action, def) {
    var val = action.config[def.key];
    if (def.kind === 'select' || def.kind === 'bool') {
      var sel = EV.el('select', 'select');
      if (def.kind === 'bool') {
        var empty = EV.el('option', null, '（未设置）');
        empty.value = '';
        sel.appendChild(empty);
        [['true', '是'], ['false', '否']].forEach(function (o) {
          var op = EV.el('option', null, o[1]); op.value = o[0]; sel.appendChild(op);
        });
      } else {
        // 有默认值的下拉（如注入方式）不再显示“未设置”，默认选中 info
        if (!def.default) {
          var blank = EV.el('option', null, '（未设置）');
          blank.value = '';
          sel.appendChild(blank);
        }
        (def.options || []).forEach(function (o) {
          var op = EV.el('option', null, o); op.value = o; sel.appendChild(op);
        });
      }
      var unset = val === undefined || val === null || val === '';
      sel.value = unset && def.default ? def.default : (unset ? '' : String(val));
      sel.onchange = function () { commitField(action, def.key, sel.value); refreshEditor(); };
      return sel;
    }
    if (def.kind === 'textarea') {
      var ta = EV.el('textarea', 'textarea');
      ta.rows = 3;
      ta.placeholder = def.ph || '';
      ta.value = (val === undefined || val === null) ? '' : String(val);
      ta.onchange = function () { commitField(action, def.key, ta.value); };
      return ta;
    }
    var input = EV.el('input', 'input');
    input.type = def.kind === 'number' ? 'number' : 'text';
    input.placeholder = def.ph || '';
    input.value = (val === undefined || val === null) ? '' : String(val);
    input.onchange = function () {
      commitField(action, def.key, def.kind === 'number' ? (input.value === '' ? '' : Number(input.value)) : input.value);
    };
    return input;
  }

  function isVisible(def, cfg) {
    if (!def.when) return true;
    var v = cfg[def.when.key];
    if (def.when.in) return def.when.in.indexOf(v) >= 0;
    return v === def.when.value;
  }

  // 与后端校验器一致：只有「通过/不通过」类动作才可能配置 max_count
  function isCheckAction(type, cfg) {
    if (type === 'tool_use_check' || type === 'keyword_check' || type === 'skill_info' || type === 'mcp_info') return true;
    if (type === 'file_operation') return ['read', 'exist_check', 'delete'].indexOf((cfg || {}).action) >= 0;
    return false;
  }

  // 工具使用检查在两类阶段语义不同：
  // - 工具执行后：只提示「已使用该工具」，不拦截、不计失败次数
  // - 循环结束时：只做放行/打回判断，配置失败提示与最大失败次数
  function stageHidesField(hookKey, action, key) {
    // max_count 只在「循环结束时」的检查类动作上出现
    if (key === 'max_count') {
      return hookKey !== 'on_loop_end' || !isCheckAction(action.type, action.config);
    }
    if (action.type !== 'tool_use_check') return false;
    if (hookKey === 'on_tools_executed') return key === 'failed_prompt';
    if (hookKey === 'on_loop_end') return key === 'successed_prompt';
    return false;
  }

  function stageFieldLabel(hookKey, action, def) {
    if (action.type === 'tool_use_check' && hookKey === 'on_tools_executed' && def.key === 'successed_prompt') {
      return '使用提示';
    }
    return def.label;
  }

  /* ---------------- 渲染：特殊控件 ---------------- */
  function timingEditor(hookKey, action) {
    var cfg = action.config;
    var box = EV.el('div', 'card');
    box.style.margin = '6px 0 0';
    box.style.background = 'transparent';
    box.style.borderStyle = 'dashed';

    var timingOn = Object.prototype.hasOwnProperty.call(cfg, 'interval');
    var row = EV.el('div', 'row');
    row.appendChild(EV.el('span', null, '触发时机'));
    var toggle = EV.el('button', 'btn sm');
    toggle.textContent = timingOn ? '间隔触发' : '延迟触发';
    toggle.title = timingOn ? '当前：间隔触发，点击切换为延迟' : '当前：延迟触发，点击切换为间隔';
    toggle.onclick = function () {
      var cur = timingOn ? cfg.interval : cfg.delay;
      delete cfg.delay; delete cfg.interval;
      var key = timingOn ? 'delay' : 'interval';
      if (cur !== undefined && cur !== null && cur !== '') cfg[key] = cur;
      touch();
      refreshEditor();
    };
    row.appendChild(toggle);
    var num = EV.el('input', 'input');
    num.type = 'number';
    num.style.width = '120px';
    num.placeholder = timingOn ? '每隔 N 轮触发一次' : '仅在第 N 轮触发一次';
    num.value = (timingOn ? cfg.interval : cfg.delay) === undefined ? '' : String(timingOn ? cfg.interval : cfg.delay);
    num.onchange = function () {
      var key = timingOn ? 'interval' : 'delay';
      delete cfg.delay; delete cfg.interval;
      if (num.value !== '') cfg[key] = Number(num.value);
      touch();
    };
    row.appendChild(num);
    row.appendChild(EV.el('span', 'note', timingOn ? 'interval' : 'delay'));
    box.appendChild(row);
    box.appendChild(EV.el('div', 'desc', '仅「每轮循环迭代时」可配置：延迟 = 仅在第 N 轮触发一次；间隔 = 每隔 N 轮触发一次。'));
    return box;
  }

  function paramCheckEditor(action) {
    var cfg = action.config;
    var box = EV.el('div', 'card');
    box.style.margin = '6px 0 0';
    box.style.background = 'transparent';
    box.style.borderStyle = 'dashed';
    box.appendChild(EV.el('label', null, '参数约束'));
    box.appendChild(EV.el('div', 'desc', '任一项匹配即算使用该工具；一项内多个条件需同时满足。'));

    var items = Array.isArray(cfg.parameter_check) ? cfg.parameter_check.map(function (it) {
      return isPlainObject(it) ? clone(it) : {};
    }) : [];

    function commit() {
      if (items.length) cfg.parameter_check = items;
      else delete cfg.parameter_check;
      touch();
    }

    items.forEach(function (item, idx) {
      var group = EV.el('div', 'card');
      group.style.background = 'var(--field-soft)';
      var gh = EV.el('div', 'card-head');
      gh.appendChild(EV.el('span', 'card-title', '检查项 ' + (idx + 1)));
      gh.appendChild(EV.el('span', null, ''));
      gh.lastChild.style.flex = '1';
      var del = EV.el('button', 'ibtn danger');
      del.innerHTML = EV.icon('trash', 13);
      del.title = '删除该检查项';
      del.onclick = function () { items.splice(idx, 1); commit(); refreshEditor(); };
      gh.appendChild(del);
      group.appendChild(gh);

      Object.keys(item).forEach(function (k) {
        var row = EV.el('div', 'row');
        row.style.marginBottom = '6px';
        var ki = EV.el('input', 'input');
        ki.style.flex = '0 0 42%';
        ki.value = k;
        var vi = EV.el('input', 'input');
        vi.style.flex = '1';
        vi.value = item[k] === undefined || item[k] === null ? '' : String(item[k]);
        function renameKey() {
          var nk = ki.value.trim();
          if (!nk) return;
          var nv = vi.value;
          delete item[k];
          item[nk] = parseScalar(nv);
          k = nk;
          commit();
        }
        ki.onblur = renameKey;
        vi.onblur = function () { item[k] = parseScalar(vi.value); commit(); };
        var rm = EV.el('button', 'ibtn danger');
        rm.innerHTML = EV.icon('x', 13);
        rm.title = '移除该条件';
        rm.onclick = function () { delete item[k]; commit(); refreshEditor(); };
        row.appendChild(ki); row.appendChild(vi); row.appendChild(rm);
        group.appendChild(row);
      });

      var addCond = EV.el('button', 'btn sm');
      addCond.innerHTML = EV.icon('plus', 13);
      addCond.appendChild(EV.el('span', null, '新增参数条件'));
      addCond.onclick = function () {
        var n = 1;
        while (Object.prototype.hasOwnProperty.call(item, 'param' + n)) n++;
        item['param' + n] = '';
        commit();
        refreshEditor();
      };
      group.appendChild(addCond);
      box.appendChild(group);
    });

    var addItem = EV.el('button', 'btn sm');
    addItem.innerHTML = EV.icon('plus', 13);
    addItem.appendChild(EV.el('span', null, '添加检查项'));
    addItem.onclick = function () {
      items.push({ param: '' });
      commit();
      refreshEditor();
    };
    box.appendChild(addItem);
    return box;
  }

  function skillsEditor(action) {
    var cfg = action.config;
    var box = EV.el('div', 'card');
    box.style.margin = '6px 0 0';
    box.style.background = 'transparent';
    box.style.borderStyle = 'dashed';
    box.appendChild(EV.el('label', null, '技能选择'));

    var selected = Array.isArray(cfg.skills) ? cfg.skills.map(String) : [];
    if (selected.length) {
      var chips = EV.el('div', 'row');
      chips.style.flexWrap = 'wrap';
      chips.style.gap = '6px';
      chips.style.margin = '6px 0';
      selected.forEach(function (name) {
        var chip = EV.el('span', 'chip', '⚡ ' + name);
        chip.style.cursor = 'pointer';
        chip.title = '点击移除';
        chip.onclick = function () {
          var next = selected.filter(function (s) { return s !== name; });
          if (next.length) cfg.skills = next; else delete cfg.skills;
          touch();
          refreshEditor();
        };
        chips.appendChild(chip);
      });
      box.appendChild(chips);
    }

    var addBtn = EV.el('button', 'btn sm');
    addBtn.innerHTML = EV.icon('plus', 13);
    addBtn.appendChild(EV.el('span', null, '从主库勾选技能'));
    addBtn.onclick = function () { openSkillPicker(selected, action); };
    box.appendChild(addBtn);
    return box;
  }

  function openSkillPicker(selected, action) {
    var wrap = EV.el('div');
    wrap.style.display = 'flex';
    wrap.style.flexDirection = 'column';
    wrap.style.minHeight = '0';
    wrap.style.height = '100%';
    var search = EV.el('input', 'input');
    search.placeholder = '搜索技能关键词…';
    wrap.appendChild(search);
    var listBox = EV.el('div');
    listBox.style.flex = '1';
    listBox.style.minHeight = '260px';
    listBox.style.maxHeight = '46vh';
    listBox.style.overflowY = 'auto';
    listBox.style.marginTop = '10px';
    wrap.appendChild(listBox);

    var checked = {};
    selected.forEach(function (s) { checked[s] = true; });
    var library = [];
    var h = null;

    function paint() {
      listBox.innerHTML = '';
      var kw = search.value.trim().toLowerCase();
      var filtered = library.filter(function (s) {
        return !kw || String(s.name).toLowerCase().indexOf(kw) >= 0 || String(s.description || '').toLowerCase().indexOf(kw) >= 0;
      });
      if (!filtered.length) {
        listBox.appendChild(EV.el('div', 'hint', library.length ? '无匹配的技能' : '主库暂无技能'));
        return;
      }
      filtered.forEach(function (s) {
        var row = EV.el('div', 'item');
        var nm = EV.el('div', 'item-name');
        var cb = EV.el('input');
        cb.type = 'checkbox';
        cb.checked = !!checked[s.name];
        cb.onchange = function () { checked[s.name] = cb.checked; };
        nm.appendChild(cb);
        nm.appendChild(EV.el('span', 'nm', s.name));
        row.appendChild(nm);
        if (s.description) row.appendChild(EV.el('div', 'item-sub', s.description));
        row.onclick = function (e) {
          if (e.target === cb) return;
          cb.checked = !cb.checked;
          checked[s.name] = cb.checked;
        };
        listBox.appendChild(row);
      });
    }

    listBox.appendChild(EV.el('div', 'hint', '正在加载技能…'));
    search.oninput = EV.debounce(paint, 120);

    h = EV.modal({
      title: '从主库勾选技能',
      width: '560px',
      node: wrap,
      actions: [
        { label: '取消' },
        {
          label: '确定', kind: 'primary',
          onClick: function (m) {
            var next = Object.keys(checked).filter(function (k) { return checked[k]; });
            if (next.length) action.config.skills = next;
            else delete action.config.skills;
            touch();
            refreshEditor();
            m.close();
          }
        }
      ]
    });

    EV.api.get('/api/tools/skills').then(function (data) {
      library = Array.isArray(data) ? data : [];
      paint();
    }).catch(function (e) {
      listBox.innerHTML = '';
      listBox.appendChild(EV.el('div', 'hint err', '获取技能列表失败：' + e.message));
    });
  }

  function mcpEditor(action) {
    var cfg = action.config;
    var box = EV.el('div', 'card');
    box.style.margin = '6px 0 0';
    box.style.background = 'transparent';
    box.style.borderStyle = 'dashed';
    box.appendChild(EV.el('label', null, 'MCP 服务器'));

    var selected = Array.isArray(cfg.mcp_servers) ? cfg.mcp_servers.map(String) : [];
    if (selected.length) {
      var chips = EV.el('div', 'row');
      chips.style.flexWrap = 'wrap';
      chips.style.gap = '6px';
      chips.style.margin = '6px 0';
      selected.forEach(function (name) {
        var chip = EV.el('span', 'chip', '🔌 ' + name);
        chip.style.cursor = 'pointer';
        chip.title = '点击移除';
        chip.onclick = function () {
          var next = selected.filter(function (s) { return s !== name; });
          if (next.length) cfg.mcp_servers = next; else delete cfg.mcp_servers;
          touch();
          refreshEditor();
        };
        chips.appendChild(chip);
      });
      box.appendChild(chips);
    }

    var addBtn = EV.el('button', 'btn sm');
    addBtn.innerHTML = EV.icon('plus', 13);
    addBtn.appendChild(EV.el('span', null, '从已配置 MCP 勾选'));
    addBtn.onclick = function () { openMcpPicker(selected, action); };
    box.appendChild(addBtn);
    return box;
  }

  function openMcpPicker(selected, action) {
    var wrap = EV.el('div');
    wrap.style.display = 'flex';
    wrap.style.flexDirection = 'column';
    wrap.style.minHeight = '0';
    var search = EV.el('input', 'input');
    search.placeholder = '搜索 MCP 服务器或工具名…';
    wrap.appendChild(search);
    var listBox = EV.el('div');
    listBox.style.maxHeight = '46vh';
    listBox.style.overflowY = 'auto';
    listBox.style.marginTop = '10px';
    wrap.appendChild(listBox);

    var checked = {};
    selected.forEach(function (s) { checked[s] = true; });
    var library = {};

    function paint() {
      listBox.innerHTML = '';
      var kw = search.value.trim().toLowerCase();
      var names = Object.keys(library).filter(function (name) {
        if (!kw) return true;
        if (name.toLowerCase().indexOf(kw) >= 0) return true;
        return (library[name] || []).some(function (t) {
          return String(t.name || '').toLowerCase().indexOf(kw) >= 0;
        });
      });
      if (!names.length) {
        listBox.appendChild(EV.el('div', 'hint', Object.keys(library).length ? '无匹配的 MCP' : '尚未配置 MCP 服务器'));
        return;
      }
      names.forEach(function (name) {
        var tools = library[name] || [];
        var row = EV.el('div', 'item');
        var nm = EV.el('div', 'item-name');
        var cb = EV.el('input');
        cb.type = 'checkbox';
        cb.checked = !!checked[name];
        cb.onchange = function () { checked[name] = cb.checked; };
        nm.appendChild(cb);
        nm.appendChild(EV.el('span', 'nm', name));
        var count = EV.el('span', 'item-sub', ' · ' + tools.length + ' 个工具');
        nm.appendChild(count);
        row.appendChild(nm);
        var sub = tools.slice(0, 6).map(function (t) { return t.name; }).join('、');
        if (tools.length > 6) sub += ' …';
        if (sub) row.appendChild(EV.el('div', 'item-sub', sub));
        row.onclick = function (e) {
          if (e.target === cb) return;
          cb.checked = !cb.checked;
          checked[name] = cb.checked;
        };
        listBox.appendChild(row);
      });
    }

    listBox.appendChild(EV.el('div', 'hint', '正在加载 MCP…'));
    search.oninput = EV.debounce(paint, 120);

    var h = EV.modal({
      title: '从已配置 MCP 勾选服务器',
      width: '560px',
      node: wrap,
      actions: [
        { label: '取消' },
        {
          label: '确定', kind: 'primary',
          onClick: function (m) {
            var next = Object.keys(checked).filter(function (k) { return checked[k]; });
            if (next.length) action.config.mcp_servers = next;
            else delete action.config.mcp_servers;
            touch();
            refreshEditor();
            m.close();
          }
        }
      ]
    });

    EV.api.get('/api/tools/mcp').then(function (data) {
      library = (data && typeof data === 'object') ? data : {};
      paint();
    }).catch(function (e) {
      listBox.innerHTML = '';
      listBox.appendChild(EV.el('div', 'hint err', '获取 MCP 列表失败：' + e.message));
    });
  }

  function argsEditor(action) {
    var cfg = action.config;
    var box = EV.el('div', 'card');
    box.style.margin = '6px 0 0';
    box.style.background = 'transparent';
    box.style.borderStyle = 'dashed';
    box.appendChild(EV.el('label', null, '参数（JSON 字符串数组）'));
    var ta = EV.el('textarea', 'input mono');
    ta.rows = 3;
    ta.placeholder = '["--flag", "value"]';
    ta.value = Array.isArray(cfg.args) ? JSON.stringify(cfg.args, null, 2) : '';
    ta.onchange = function () {
      var text = ta.value.trim();
      if (!text) {
        delete cfg.args;
        ta.style.borderColor = '';
        touch();
        return;
      }
      try {
        var arr = JSON.parse(text);
        if (!Array.isArray(arr) || arr.some(function (x) { return typeof x !== 'string'; })) {
          throw new Error('not a string array');
        }
        cfg.args = arr;
        ta.style.borderColor = '';
        touch();
      } catch (e) {
        ta.style.borderColor = 'var(--err)';
        EV.toast('参数必须是 JSON 字符串数组', true);
      }
    };
    box.appendChild(ta);
    box.appendChild(EV.el('div', 'desc', '按 argv 直接执行，不经过 shell；例如 python + ["-c", "print(1)"]。'));
    return box;
  }

  function extraFieldsEditor(action, schemaKeys, specialKeys) {
    var cfg = action.config;
    var extra = {};
    Object.keys(cfg).forEach(function (k) {
      if (schemaKeys[k] || specialKeys[k]) return;
      extra[k] = cfg[k];
    });
    var keys = Object.keys(extra);
    if (!keys.length) return null;
    var details = EV.el('details');
    details.style.marginTop = '6px';
    var summary = EV.el('summary');
    summary.style.cursor = 'pointer';
    summary.style.fontSize = '11.5px';
    summary.style.color = 'var(--dim)';
    summary.textContent = '其它字段（' + keys.length + '）';
    details.appendChild(summary);

    var ta = EV.el('textarea', 'textarea mono');
    ta.rows = 4;
    ta.placeholder = 'JSON 文本（留空则清除这些字段）';
    ta.value = JSON.stringify(extra, null, 2);
    ta.onchange = function () {
      var parsed = null;
      if (ta.value.trim()) {
        try { parsed = JSON.parse(ta.value); }
        catch (e) { EV.toast('JSON 格式有误，未保存', true); ta.style.borderColor = 'var(--err)'; return; }
        if (!isPlainObject(parsed)) { EV.toast('必须是 JSON 对象', true); return; }
      }
      ta.style.borderColor = '';
      Object.keys(cfg).forEach(function (k) {
        if (!schemaKeys[k] && !specialKeys[k]) delete cfg[k];
      });
      Object.keys(parsed || {}).forEach(function (k) { cfg[k] = parsed[k]; });
      touch();
    };
    details.appendChild(ta);
    return details;
  }

  // 动作行只展示「类型 + 关键参数摘要」，完整配置收进点击后的小弹窗
  function actionSummary(action) {
    var c = action.config || {};
    function one(v) { return String(v == null ? '' : v).replace(/\s+/g, ' ').trim(); }
    if (action.type === 'injection') return one(c.content);
    if (action.type === 'search') return [one(c.query), one(c.route)].filter(Boolean).join(' · ');
    if (action.type === 'file_operation') return [one(c.action), one(c.path)].filter(Boolean).join(' · ');
    if (action.type === 'skill_info') return (c.type === 'full' ? '全文 · ' : '') + (Array.isArray(c.skills) ? c.skills.join('、') : one(c.failed_prompt));
    if (action.type === 'mcp_info') return (c.type === 'full' ? '详情 · ' : '') + (Array.isArray(c.mcp_servers) ? c.mcp_servers.join('、') : one(c.failed_prompt));
    if (action.type === 'tool_use_check') return one(c.name);
    if (action.type === 'keyword_check') return one(c.keyword);
    if (action.type === 'command_run') {
      var argv = Array.isArray(c.args) ? [c.command || ''].concat(c.args.map(String)) : [c.command || ''];
      return one(argv.join(' '));
    }
    return '';
  }

  function refreshEditor() {
    renderBody();
    if (activeEditorRefresh) activeEditorRefresh();
  }

  function openActionEditor(hookKey, action, index) {
    var wrap = EV.el('div');

    function paint() {
      wrap.innerHTML = '';
      var schema = FIELD_SCHEMA[action.type] || [];
      var schemaKeys = {};
      schema.forEach(function (f) { schemaKeys[f.key] = true; });
      var special = {};
      if (hookKey === 'on_loop_epoch') { special.delay = true; special.interval = true; }
      if (hookKey === 'on_loop_end') special.expect = true;
      if (action.type === 'tool_use_check') special.parameter_check = true;
      if (action.type === 'skill_info') special.skills = true;
      if (action.type === 'mcp_info') special.mcp_servers = true;
      if (action.type === 'command_run') special.args = true;

      if (hookKey === 'on_loop_epoch') wrap.appendChild(timingEditor(hookKey, action));
      schema.filter(function (f) {
        return isVisible(f, action.config) && !stageHidesField(hookKey, action, f.key);
      }).forEach(function (f) {
        wrap.appendChild(fieldRow(stageFieldLabel(hookKey, action, f), fieldControl(action, f)));
      });
      if (action.type === 'skill_info') wrap.appendChild(skillsEditor(action));
      if (action.type === 'mcp_info') wrap.appendChild(mcpEditor(action));
      if (action.type === 'command_run') wrap.appendChild(argsEditor(action));
      if (action.type === 'tool_use_check') wrap.appendChild(paramCheckEditor(action));
      var extra = extraFieldsEditor(action, schemaKeys, special);
      if (extra) wrap.appendChild(extra);
    }

    activeEditorRefresh = paint;
    paint();
    return EV.modal({
      title: actionLabel(action.type) + ' · 第 ' + (index + 1) + ' 个动作',
      width: '580px',
      node: wrap,
      actions: [
        {
          label: '删除', kind: 'danger',
          onClick: function (m) {
            var arr = state.hooks[hookKey] || [];
            var i = arr.indexOf(action);
            if (i >= 0) arr.splice(i, 1);
            touch();
            m.close();
          }
        },
        { label: '完成', kind: 'primary', onClick: function (m) { m.close(); } }
      ],
      onClose: function () {
        activeEditorRefresh = null;
        renderBody();
      }
    });
  }

  function openAddAction(hookKey) {
    var wrap = EV.el('div');
    ACTION_TYPES.filter(function (at) {
      // legacy 仅用于编辑既有配置，不再作为新增入口；onlyHook 限定专属动作
      if (at.legacy) return false;
      return !at.onlyHook || at.onlyHook === hookKey;
    }).forEach(function (at) {
      var row = EV.el('div', 'item');
      row.appendChild(EV.el('div', 'item-name', at.label));
      if (at.hint) row.appendChild(EV.el('div', 'item-sub', at.hint));
      row.onclick = function () {
        var action = { id: makeActionId(hookKey), type: at.type, config: {} };
        state.hooks[hookKey].push(action);
        touch();
        renderBody();
        h.close();
        openActionEditor(hookKey, action, state.hooks[hookKey].length - 1);
      };
      wrap.appendChild(row);
    });
    var h = EV.modal({ title: '添加动作到「' + hookLabel(hookKey) + '」', width: '420px', node: wrap });
  }
  function hookLabel(key) {
    for (var i = 0; i < HOOK_META.length; i++) if (HOOK_META[i].key === key) return HOOK_META[i].label;
    return key;
  }

  /* ---------------- 渲染：循环设置卡片 ---------------- */
  function metaEnableList() {
    var raw = state.rootMeta.enable;
    var list = Array.isArray(raw) ? raw : (raw ? [raw] : []);
    var out = [];
    ['main', 'worker'].forEach(function (v) {
      if (list.indexOf(v) >= 0) out.push(v);
    });
    return out.length ? out : ['main'];
  }

  function ensureModelNames() {
    if (state.modelNames) return Promise.resolve(state.modelNames);
    return EV.api.get('/api/config/model').then(function (cfg) {
      var names = Object.keys((cfg && cfg.task) || {});
      if (!names.length) names = Object.keys((cfg && cfg.main) || {});
      state.modelNames = names;
      return names;
    }).catch(function () {
      state.modelNames = [];
      return [];
    });
  }

  function renderMetaCard() {
    var card = EV.el('div', 'meta-card');

    // 模型：model.json 的 task 段（为空时退回 main 段）
    var modelRow = EV.el('div', 'meta-row');
    modelRow.appendChild(EV.el('label', null, '模型'));
    var modelSel = EV.el('select', 'select');
    function fillModels() {
      var current = String(state.rootMeta.model || '');
      var names = state.modelNames || [];
      modelSel.innerHTML = '';
      var def = EV.el('option', null, '默认模型');
      def.value = '';
      modelSel.appendChild(def);
      names.forEach(function (n) {
        var o = EV.el('option', null, n);
        o.value = n;
        modelSel.appendChild(o);
      });
      if (current && names.indexOf(current) < 0) {
        var cur = EV.el('option', null, current + '（当前）');
        cur.value = current;
        modelSel.appendChild(cur);
      }
      modelSel.value = current;
    }
    fillModels();
    if (state.modelNames === null) {
      ensureModelNames().then(function () { if (modelSel.isConnected) fillModels(); });
    }
    modelSel.onchange = function () {
      if (modelSel.value) state.rootMeta.model = modelSel.value;
      else delete state.rootMeta.model;
      touch();
    };
    modelRow.appendChild(modelSel);
    card.appendChild(modelRow);

    // 启用：main / worker 多选，至少保留一项
    var enableRow = EV.el('div', 'meta-row meta-field');
    enableRow.appendChild(EV.el('label', null, '启用'));
    var selected = metaEnableList();
    var trigger = EV.el('button', 'meta-select');
    var labelSpan = EV.el('span', null, '');
    trigger.appendChild(labelSpan);
    trigger.appendChild(EV.el('span', 'caret', '▾'));
    var pop = EV.el('div', 'meta-pop');
    var boxes = [];
    function syncEnableUi() {
      labelSpan.textContent = selected.join(' · ');
      boxes.forEach(function (cb) {
        cb.checked = selected.indexOf(cb.getAttribute('data-mode')) >= 0;
      });
    }
    function commitEnable() {
      state.rootMeta.enable = selected.slice();
      touch();
      syncEnableUi();
    }
    ['main', 'worker'].forEach(function (mode) {
      var opt = EV.el('label', 'meta-opt');
      var cb = EV.el('input');
      cb.type = 'checkbox';
      cb.setAttribute('data-mode', mode);
      cb.onchange = function () {
        if (cb.checked) {
          if (selected.indexOf(mode) < 0) selected.push(mode);
        } else {
          if (selected.length === 1) { cb.checked = true; return; }
          selected = selected.filter(function (v) { return v !== mode; });
        }
        commitEnable();
      };
      opt.appendChild(cb);
      opt.appendChild(EV.el('span', null, mode === 'main' ? 'main · 聊天' : 'worker · 后台'));
      pop.appendChild(opt);
      boxes.push(cb);
    });
    syncEnableUi();
    function closePop() {
      pop.classList.remove('open');
      document.removeEventListener('mousedown', onDoc, true);
    }
    function onDoc(e) {
      if (!pop.contains(e.target) && !trigger.contains(e.target)) closePop();
    }
    trigger.onclick = function (e) {
      e.stopPropagation();
      if (pop.classList.contains('open')) { closePop(); return; }
      pop.classList.add('open');
      document.addEventListener('mousedown', onDoc, true);
    };
    enableRow.appendChild(trigger);
    enableRow.appendChild(pop);
    card.appendChild(enableRow);

    // 描述：卡片与列表共用同一个顶层 description
    var descRow = EV.el('div', 'meta-row');
    descRow.appendChild(EV.el('label', null, '描述'));
    var desc = EV.el('textarea', 'textarea');
    desc.value = state.rootMeta.description || '';
    desc.placeholder = '一句话说明这个循环做什么';
    desc.onchange = function () {
      var text = desc.value.trim();
      if (text) state.rootMeta.description = text;
      else delete state.rootMeta.description;
      touch();
    };
    descRow.appendChild(desc);
    card.appendChild(descRow);

    return card;
  }

  /* ---------------- 渲染：主体 ---------------- */
  function renderBody() {
    bodyEl.innerHTML = '';
    if (state.loading) {
      var loading = EV.el('div', 'center');
      loading.innerHTML = EV.icon('loop', 36);
      loading.appendChild(EV.el('div', 'big', '读取中…'));
      bodyEl.appendChild(loading);
      return;
    }
    if (!state.activeName) {
      var c = EV.el('div', 'center');
      c.innerHTML = EV.icon('loop', 36);
      c.appendChild(EV.el('div', 'big', '选择一个 AgentLoop'));
      bodyEl.appendChild(c);
      return;
    }
    var box = EV.el('div', 'flowchart');
    var canvas = EV.el('div', 'viz-world');
    var svg = sEl('svg', { 'class': 'viz-edges' });
    canvas.appendChild(svg);
    box.appendChild(canvas);
    bodyEl.appendChild(box);

    // 卡片先进入 DOM 再量高度，连线锚点才能与实际渲染一致
    var model = buildVizModel(function (n) {
      var el = vizCardEl(n);
      canvas.appendChild(el);
      var fallback = n.kind === 'station' ? vizStationH(n.items.length) : VIZ.PLAIN_H;
      var m = el.offsetHeight || 0;
      n.h = m >= fallback * 0.6 ? m : fallback;
      el.style.height = n.h + 'px';
      return n.h;
    });
    canvas.style.width = model.w + 'px';
    canvas.style.height = model.h + 'px';
    svg.setAttribute('width', model.w);
    svg.setAttribute('height', model.h);
    svg.setAttribute('viewBox', '0 0 ' + model.w + ' ' + model.h);
    vizDrawEdges(svg, model);

    // 可拖拽画布：平移/缩放状态跨重绘保留
    var view = state.view || (state.view = { x: null, y: null, s: 1 });
    var pct = EV.el('button', 'ibtn');
    pct.style.width = 'auto';
    pct.style.padding = '0 7px';
    pct.style.fontSize = '11px';
    pct.title = '恢复 100%';
    pct.onclick = function () { setScale(1); };

    function applyView() {
      canvas.style.transform = 'translate(' + view.x + 'px,' + view.y + 'px) scale(' + view.s + ')';
      pct.textContent = Math.round(view.s * 100) + '%';
    }
    function centerView() {
      var vw = box.clientWidth || 800;
      view.x = Math.max(24, Math.round((vw - model.w * view.s) / 2));
      view.y = 24;
      applyView();
    }
    function setScale(s) {
      view.s = Math.max(0.35, Math.min(1.6, s));
      centerView();
    }
    function fitView() {
      var vw = box.clientWidth || 800, vh = box.clientHeight || 600;
      view.s = Math.max(0.35, Math.min(1, (vw - 48) / model.w, (vh - 48) / model.h));
      view.x = Math.max(24, Math.round((vw - model.w * view.s) / 2));
      view.y = Math.max(24, Math.round((vh - model.h * view.s) / 2));
      applyView();
    }
    if (view.x === null || view.y === null) centerView(); else applyView();

    var bar = EV.el('div', 'viz-bar');
    var minus = EV.el('button', 'ibtn');
    minus.innerHTML = EV.icon('zoomOut', 14);
    minus.title = '缩小';
    minus.onclick = function () { setScale(view.s / 1.2); };
    var plus = EV.el('button', 'ibtn');
    plus.innerHTML = EV.icon('zoomIn', 14);
    plus.title = '放大';
    plus.onclick = function () { setScale(view.s * 1.2); };
    var fitBtn = EV.el('button', 'ibtn');
    fitBtn.innerHTML = EV.icon('fit', 14);
    fitBtn.title = '适应窗口';
    fitBtn.onclick = fitView;
    bar.appendChild(minus);
    bar.appendChild(pct);
    bar.appendChild(plus);
    bar.appendChild(fitBtn);
    box.appendChild(bar);
    box.appendChild(renderMetaCard());

    // 空白处、卡片空白处都可拖拽；动作行、按钮与设置卡片保留交互
    var drag = null;
    box.addEventListener('pointerdown', function (e) {
      if (e.button !== 0) return;
      if (e.target.closest && e.target.closest('.viz-row, .viz-add, .viz-bar, .meta-card')) return;
      drag = { sx: e.clientX, sy: e.clientY, ox: view.x, oy: view.y };
      box.classList.add('drag');
      try { box.setPointerCapture(e.pointerId); } catch (err) {}
    });
    box.addEventListener('pointermove', function (e) {
      if (!drag) return;
      view.x = drag.ox + (e.clientX - drag.sx);
      view.y = drag.oy + (e.clientY - drag.sy);
      applyView();
    });
    function endDrag(e) {
      if (!drag) return;
      drag = null;
      box.classList.remove('drag');
      try { box.releasePointerCapture(e.pointerId); } catch (err) {}
    }
    box.addEventListener('pointerup', endDrag);
    box.addEventListener('pointercancel', endDrag);
    // 滚轮以指针位置为锚点缩放
    box.addEventListener('wheel', function (e) {
      if (e.target.closest && e.target.closest('.meta-card')) return;
      e.preventDefault();
      var r = box.getBoundingClientRect();
      var mx = e.clientX - r.left, my = e.clientY - r.top;
      var wx = (mx - view.x) / view.s, wy = (my - view.y) / view.s;
      view.s = Math.max(0.35, Math.min(1.6, view.s * (e.deltaY < 0 ? 1.1 : 1 / 1.1)));
      view.x = mx - wx * view.s;
      view.y = my - wy * view.s;
      applyView();
    }, { passive: false });

    // 附加 Hook（原样保留）
    var extraKeys = Object.keys(state.extraHooks);
    if (extraKeys.length) {
      var ex = EV.el('div', 'card');
      ex.style.position = 'absolute';
      ex.style.left = '50%';
      ex.style.top = (model.h + 16) + 'px';
      ex.style.transform = 'translateX(-50%)';
      ex.style.width = '560px';
      ex.style.margin = '0';
      var exHead = EV.el('div', 'card-head');
      exHead.innerHTML = EV.icon('file', 15);
      exHead.appendChild(EV.el('span', 'card-title', '附加 Hook（非标准键，原样保留）'));
      ex.appendChild(exHead);
      extraKeys.forEach(function (k) {
        ex.appendChild(EV.el('div', 'item-sub', k));
      });
      canvas.appendChild(ex);
    }
  }

  function renderMain() {
    renderToolbar();
    renderBody();
  }

  /* ============================================================================
   * 循环编排图：paradigm 的信息流转骨架，直接作为 AgentLoop 编辑页主体。
   *     构建系统提示词 → 用户输入 → 收到输入时 → 循环开始 → 每轮循环迭代 ─┬─(有工具调用)→ 工具调用检查 ─┐
   *                                                                    └─(无工具调用)───────────────┴→ 循环结束检查
   *     循环结束检查 ─(失败)→ 回到「每轮循环迭代」；─(成功)→ 结束 → 回到「用户输入」
   *   节点用 DOM 渲染（文字清晰、可点击），SVG 只画细灰连线。
   * ========================================================================== */
  var VIZ = {
    CW: 280, HEAD_H: 34, ROW_H: 26, ROW_GAP: 2, BODY_PAD: 4,
    EMPTY_H: 40, PLAIN_H: 48, GAP_V: 40, PAD: 32, X_LEFT: 168
  };
  VIZ.X_RIGHT = VIZ.X_LEFT + VIZ.CW + 44;
  VIZ.RAIL1 = VIZ.X_LEFT - 44;    // 内轨：结束检查(失败) → 每轮循环迭代
  VIZ.RAIL2 = VIZ.X_LEFT - 88;    // 外轨：结束 → 用户输入
  var VIZ_INK = '#d4d4d8';
  var VIZ_ARROW = '#a1a1aa';
  var VIZ_LABEL = '#71717a';

  // 卡片高度兜底（DOM 已布局时以实测 offsetHeight 为准）
  function vizStationH(count) {
    if (!count) return VIZ.HEAD_H + VIZ.EMPTY_H;
    return VIZ.HEAD_H + VIZ.BODY_PAD * 2 + count * VIZ.ROW_H + (count - 1) * VIZ.ROW_GAP;
  }

  function sEl(tag, attrs) {
    var n = document.createElementNS('http://www.w3.org/2000/svg', tag);
    if (attrs) Object.keys(attrs).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    return n;
  }
  function sText(x, y, str, o) {
    o = o || {};
    var t = sEl('text', {
      x: x, y: y,
      fill: o.fill || VIZ_LABEL,
      'font-size': o.size || 10.5,
      'text-anchor': o.anchor || 'start',
      'class': 'viz-lbl'
    });
    t.textContent = str;
    return t;
  }

  // 卡片锚点：侧向锚点取「头部中线」（与完整模式一样走顶部固定锚点，保证连线恒为水平）
  function vizAnchor(n, where) {
    var sideY = n.kind === 'plain' ? n.y + n.h / 2 : n.y + VIZ.HEAD_H / 2;
    if (where === 'top') return [n.x + n.w / 2, n.y];
    if (where === 'bottom') return [n.x + n.w / 2, n.y + n.h];
    if (where === 'left') return [n.x, sideY];
    if (where === 'right') return [n.x + n.w, sideY];
    if (where === 'leftTop') return [n.x, n.y + VIZ.HEAD_H / 2];
    if (where === 'rightTop') return [n.x + n.w, n.y + VIZ.HEAD_H / 2];
    if (where === 'leftLow') return [n.x, n.y + n.h - 13];
    return [n.x + n.w, n.y + n.h - 13];   // rightLow
  }

  // measure(n) 由调用方提供：先建卡片再量高度，保证连线锚点与 DOM 实际高度一致
  function buildVizModel(measure) {
    var nodes = [];
    var hOf = measure || function (n) {
      return n.kind === 'station' ? vizStationH(n.items.length) : VIZ.PLAIN_H;
    };
    function station(key, x, y) {
      var actions = state.hooks[key] || [];
      var meta = null;
      HOOK_META.forEach(function (m) { if (m.key === key) meta = m; });
      var n = {
        id: key, kind: 'station', key: key, label: hookLabel(key),
        color: (meta && meta.color) || '#cccccc', items: actions,
        x: x, y: y, w: VIZ.CW, h: 0
      };
      n.h = hOf(n);
      nodes.push(n);
      return n;
    }
    function plain(id, label, x, y) {
      var n = { id: id, kind: 'plain', label: label, x: x, y: y, w: VIZ.CW, h: 0 };
      n.h = hOf(n);
      nodes.push(n);
      return n;
    }

    var cur = VIZ.PAD;
    var b = station('on_build_system_prompt', VIZ.X_LEFT, cur);
    cur += b.h + VIZ.GAP_V;
    var ui = plain('user_input', '用户输入', VIZ.X_LEFT, cur);
    cur += ui.h + VIZ.GAP_V;
    var ir = station('on_input_received', VIZ.X_LEFT, cur);
    cur += ir.h + VIZ.GAP_V;
    var st = station('on_loop_start', VIZ.X_LEFT, cur);
    cur += st.h + VIZ.GAP_V;

    var ep = station('on_loop_epoch', VIZ.X_LEFT, cur);
    var tc = station('on_tools_executed', VIZ.X_RIGHT, cur);
    var rowBottom = cur + Math.max(ep.h, tc.h);
    var ec = station('on_loop_end', VIZ.X_LEFT, rowBottom + VIZ.GAP_V);
    var end = plain('end', '结束', VIZ.X_LEFT, ec.y + ec.h + VIZ.GAP_V);

    var edges = [];
    function edge(pts, label, labelAt, anchor) {
      edges.push({ pts: pts, label: label, labelAt: labelAt, anchor: anchor });
    }
    // 主干
    edge([vizAnchor(b, 'bottom'), vizAnchor(ui, 'top')]);
    edge([vizAnchor(ui, 'bottom'), vizAnchor(ir, 'top')]);
    edge([vizAnchor(ir, 'bottom'), vizAnchor(st, 'top')]);
    edge([vizAnchor(st, 'bottom'), vizAnchor(ep, 'top')]);
    // 分支：有工具调用 → 走顶部锚点的水平线；无工具调用 → 直达结束检查
    var rTop = vizAnchor(ep, 'rightTop'), lTop = vizAnchor(tc, 'leftTop');
    edge([rTop, lTop], '有工具调用', [(rTop[0] + lTop[0]) / 2, rTop[1] - 9], 'middle');
    var eBot = vizAnchor(ep, 'bottom'), ecTop = vizAnchor(ec, 'top');
    edge([eBot, ecTop], '无工具调用', [eBot[0] + 9, (eBot[1] + ecTop[1]) / 2]);
    // 工具调用检查通过 → 走底部锚点水平回到「每轮循环迭代」
    edge([vizAnchor(tc, 'leftLow'), vizAnchor(ep, 'rightLow')]);
    // 环 1：结束检查未通过 → 左侧内轨绕回「每轮循环迭代」
    var ecLeft = vizAnchor(ec, 'left'), epLeft = vizAnchor(ep, 'left');
    var p1b = [VIZ.RAIL1, ecLeft[1]], p1t = [VIZ.RAIL1, epLeft[1]];
    edge([ecLeft, p1b, p1t, epLeft], '失败，继续下一轮', [VIZ.RAIL1 - 9, (p1t[1] + p1b[1]) / 2], 'end');
    // 通过 → 结束
    var ecBot = vizAnchor(ec, 'bottom'), endTop = vizAnchor(end, 'top');
    edge([ecBot, endTop], '成功，结束', [ecBot[0] + 9, (ecBot[1] + endTop[1]) / 2]);
    // 环 2：结束后 → 最外侧轨道回到「用户输入」（下一轮任务）
    var endLeft = vizAnchor(end, 'left'), uiLeft = vizAnchor(ui, 'left');
    edge([endLeft, [VIZ.RAIL2, endLeft[1]], [VIZ.RAIL2, uiLeft[1]], uiLeft]);

    return {
      nodes: nodes, edges: edges,
      w: VIZ.X_RIGHT + VIZ.CW + VIZ.PAD,
      h: end.y + end.h + VIZ.PAD
    };
  }

  // Hook 节点：头部右上角新建动作，动作行点开编辑弹窗
  function vizCardEl(n) {
    var card = EV.el('div', 'viz-card' + (n.kind === 'plain' ? ' plain' : ''));
    card.style.left = n.x + 'px';
    card.style.top = n.y + 'px';
    card.style.width = n.w + 'px';
    if (n.kind === 'plain') {
      // 高度由调用方量完再回写：此处 n.h 还是 0，写死会把卡片压成一条线
      if (n.h > 0) card.style.height = n.h + 'px';
      card.appendChild(EV.el('div', 'viz-pt', n.label));
      return card;
    }
    var head = EV.el('div', 'viz-ch');
    head.style.height = VIZ.HEAD_H + 'px';
    var dot = EV.el('span', 'viz-dot');
    dot.style.background = n.color;
    head.appendChild(dot);
    head.appendChild(EV.el('span', 'viz-ct', n.label));
    head.appendChild(EV.el('span', 'viz-cn', String(n.items.length)));
    var add = EV.el('button', 'viz-add');
    add.type = 'button';
    add.innerHTML = EV.icon('plus', 12);
    add.title = '新建动作';
    add.onclick = function (e) { e.stopPropagation(); openAddAction(n.key); };
    head.appendChild(add);
    card.appendChild(head);

    var body = EV.el('div', 'viz-cb');
    if (!n.items.length) {
      body.appendChild(EV.el('div', 'viz-empty', '无动作'));
    } else {
      n.items.forEach(function (a, i) {
        var row = EV.el('div', 'viz-row');
        row.tabIndex = 0;
        row.style.height = VIZ.ROW_H + 'px';
        row.appendChild(EV.el('span', 'viz-ri', '#' + (i + 1)));
        row.appendChild(EV.el('span', 'viz-rl', actionLabel(a.type)));
        var summary = actionSummary(a);
        if (summary) row.appendChild(EV.el('span', 'viz-rt', summary));
        function open() { openActionEditor(n.key, a, i); }
        row.onclick = open;
        row.onkeydown = function (e) {
          if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); }
        };
        body.appendChild(row);
      });
    }
    card.appendChild(body);
    return card;
  }

  function vizDrawEdges(svg, model) {
    var defs = sEl('defs');
    var marker = sEl('marker', {
      id: 'viz-arrow', viewBox: '0 0 10 10', refX: '9', refY: '5',
      markerWidth: '5', markerHeight: '5', orient: 'auto-start-reverse'
    });
    marker.appendChild(sEl('path', { d: 'M0 0 L10 5 L0 10 z', fill: VIZ_ARROW }));
    defs.appendChild(marker);
    svg.appendChild(defs);

    // 直角折线 + 末端箭头（卡片是 DOM 之后绘制，自然遮住穿过的线段）
    model.edges.forEach(function (e) {
      var d = e.pts.map(function (p, i) { return (i ? 'L' : 'M') + p[0] + ' ' + p[1]; }).join(' ');
      svg.appendChild(sEl('path', {
        d: d, fill: 'none', stroke: VIZ_INK, 'stroke-width': 1.25,
        'stroke-linejoin': 'round', 'marker-end': 'url(#viz-arrow)'
      }));
      if (e.label) {
        svg.appendChild(sText(e.labelAt[0], e.labelAt[1], e.label,
          { anchor: e.anchor || 'start' }));
      }
    });
  }

  EV.defineTab('agentloop', 'Agent Loop', {
    mount: function (root) {
      var side = EV.el('div', 'side');
      var sideHead = EV.el('div', 'side-head');
      sideHead.appendChild(EV.el('span', null, 'Agent Loop'));
      sideHead.appendChild(EV.el('span', 'spacer'));
      EV.attachSideToggle(side, sideHead);
      side.appendChild(sideHead);
      sideBodyEl = EV.el('div', 'side-body');
      side.appendChild(sideBodyEl);
      root.appendChild(side);

      var main = EV.el('div', 'main');
      toolbarEl = EV.el('div', 'toolbar');
      bodyEl = EV.el('div', 'main');
      bodyEl.style.flex = '1';
      bodyEl.style.minHeight = '0';
      main.appendChild(toolbarEl);
      main.appendChild(bodyEl);
      root.appendChild(main);

      renderMain();
      loadFileList();
      loadWorkplaces();
    },
    onShow: function () { loadFileList(); loadWorkplaces(); },
    openDetail: openSandboxAgentLoop,
    // 正式库条目：按名字打开对应 paradigm（含 default 的「恢复默认」按钮）
    openFormal: function (item) { openFile(item.name); }
  });
})();
