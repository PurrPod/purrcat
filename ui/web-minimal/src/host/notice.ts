// 应用级提醒弹窗：插件通过 dialog.message 唤起
import { syncNativeCover } from './bus.js';
import { HOST } from './state.js';

  export interface NoticeOption {
    id: string;
    label: string;
    kind?: 'primary' | 'danger';
  }

  export interface NoticeSpec {
    title: string;
    description?: string;
    options?: NoticeOption[];
    dismissible?: boolean;
  }

  // 展示宿主的模态提醒；resolve 为被选中的 option.id，取消/关闭为 null。
  export function showNotice(spec: NoticeSpec): Promise<string | null> {
    const doc = HOST.document;
    const options = (spec.options || []).filter((o) => o && o.id && o.label);
    if (!options.length) options.push({ id: 'ok', label: '知道了' });

    const wrap = doc.createElement('div');
    wrap.className = 'wm-modal-wrap wm-notice-wrap';
    wrap.style.display = 'flex';
    const box = doc.createElement('div');
    box.className = 'wm-notice';
    box.setAttribute('role', 'dialog');
    box.setAttribute('aria-modal', 'true');
    const title = doc.createElement('div');
    title.className = 'wm-notice-title';
    title.textContent = spec.title || '提醒';
    box.appendChild(title);
    if (spec.description) {
      const desc = doc.createElement('div');
      desc.className = 'wm-notice-desc';
      desc.textContent = spec.description;
      box.appendChild(desc);
    }
    const actions = doc.createElement('div');
    actions.className = 'wm-notice-actions';
    box.appendChild(actions);
    wrap.appendChild(box);

    return new Promise((resolve) => {
      let done = false;
      const onKey = (e: KeyboardEvent) => {
        if (e.key === 'Escape' && spec.dismissible !== false) close(null);
      };
      const close = (value: string | null) => {
        if (done) return;
        done = true;
        doc.removeEventListener('keydown', onKey, true);
        wrap.remove();
        syncNativeCover();
        resolve(value);
      };
      options.forEach((opt) => {
        const btn = doc.createElement('button');
        btn.type = 'button';
        btn.className = 'wm-notice-btn' + (opt.kind ? ' is-' + opt.kind : '');
        btn.textContent = opt.label;
        btn.addEventListener('click', () => close(opt.id));
        actions.appendChild(btn);
      });
      if (spec.dismissible !== false) {
        wrap.addEventListener('click', (e) => { if (e.target === wrap) close(null); });
        doc.addEventListener('keydown', onKey, true);
      }
      doc.body.appendChild(wrap);
      syncNativeCover();
      const focusTarget = actions.lastElementChild as HTMLElement | null;
      if (focusTarget) focusTarget.focus();
    });
  }
