(function () {
  'use strict';

  const I18N = {
    zh: {
      title: '卸载 PurrCat',
      description: '将删除安装目录、快捷方式、purrcat 命令行工具与「应用和功能」登记项。',
      install: '安装目录',
      data: '数据目录',
      optEmbedding: '同时删除嵌入模型',
      optUserData: '同时删除用户配置目录',
      embeddingHint: '记忆检索使用的本地模型，下次安装会重新下载。',
      userDataHint: '包含会话记录、记忆、插件、MCP 与模型配置。',
      warning: '该操作不可撤销，请确认后再继续。',
      cancel: '取消',
      uninstall: '卸载',
      working: '正在卸载…',
      failed: '卸载未完成，请关闭 PurrCat 后重试。',
    },
    en: {
      title: 'Uninstall PurrCat',
      description: 'Removes the install folder, shortcuts, the purrcat command, and the Apps & features entry.',
      install: 'Install folder',
      data: 'Data folder',
      optEmbedding: 'Also delete the embedding model',
      optUserData: 'Also delete the user configuration folder',
      embeddingHint: 'The local model used for memory search. It will be downloaded again on the next install.',
      userDataHint: 'Contains sessions, memory, plugins, MCP and model configuration.',
      warning: 'This cannot be undone. Confirm before continuing.',
      cancel: 'Cancel',
      uninstall: 'Uninstall',
      working: 'Uninstalling…',
      failed: 'Uninstall did not finish. Close PurrCat and retry.',
    },
  };

  const cached = { info: null, lang: 'zh' };

  function t(key) {
    const dict = I18N[cached.lang] || I18N.zh;
    return dict[key] || I18N.zh[key] || key;
  }

  function applyText() {
    document.documentElement.lang = cached.lang === 'zh' ? 'zh-CN' : 'en';
    document.getElementById('title').textContent = t('title');
    document.getElementById('description').textContent = t('description');
    document.getElementById('lblInstall').textContent = t('install');
    document.getElementById('lblData').textContent = t('data');
    document.getElementById('optEmbedding').textContent = t('optEmbedding');
    document.getElementById('embeddingHint').textContent = t('embeddingHint');
    document.getElementById('optUserData').textContent = t('optUserData');
    document.getElementById('userDataHint').textContent = t('userDataHint');
    document.getElementById('warning').textContent = t('warning');
    document.getElementById('cancelBtn').textContent = t('cancel');
    document.getElementById('uninstallBtn').textContent = t('uninstall');
  }

  async function init() {
    const info = await window.uninstallApi.getInfo();
    cached.info = info;
    cached.lang = (info.locale || '').toLowerCase().startsWith('zh') ? 'zh' : 'en';
    applyText();
    document.getElementById('installDir').textContent = info.installDir || '';
    document.getElementById('dataRoot').textContent = info.dataRoot || '';
    document.getElementById('embeddingHint').textContent = `${t('embeddingHint')}\n${info.embeddingDir || ''}`;
    document.getElementById('userDataHint').textContent = `${t('userDataHint')}\n${info.purrcatDir || ''}`;
  }

  document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('cancelBtn').addEventListener('click', () => window.uninstallApi.close());
    document.getElementById('uninstallBtn').addEventListener('click', async () => {
      const button = document.getElementById('uninstallBtn');
      const status = document.getElementById('status');
      button.disabled = true;
      document.getElementById('cancelBtn').disabled = true;
      status.textContent = t('working');
      const result = await window.uninstallApi.run({
        deleteEmbedding: document.getElementById('deleteEmbedding').checked,
        deleteUserData: document.getElementById('deleteUserData').checked,
      });
      if (!result || !result.ok) {
        status.textContent = t('failed');
        button.disabled = false;
        document.getElementById('cancelBtn').disabled = false;
      }
    });
    init();
  });
})();
