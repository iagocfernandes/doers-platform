import {Node} from '@tiptap/core';
import {icon} from '../dist/ui.js';

export const viewLayoutGlyph = layout => ({
  table: 'table', list: 'list', board: 'board', calendar: 'calendar', gallery: 'overview', timeline: 'clock',
})[layout] || 'table';

// Open or closed is of who reads, not of the page: it lasts while the panel is open, wherever the block goes.
const opened = new Map();

export const WorkspaceToggle = Node.create({
  name: 'workspaceToggle',
  group: 'block',
  content: 'paragraph block*',
  defining: true,
  addAttributes() {
    return {level: {default: 0, parseHTML: el => Number(el.dataset.toggleLevel) || 0,
      renderHTML: attrs => ({'data-toggle-level': attrs.level})}};
  },
  parseHTML() { return [{tag: 'section[data-workspace-toggle]'}]; },
  renderHTML({HTMLAttributes}) { return ['section', {...HTMLAttributes, 'data-workspace-toggle': ''}, 0]; },
  addNodeView() {
    return ({node, view}) => {
      const doc = view.dom.ownerDocument;
      const dom = doc.createElement('section'), button = doc.createElement('button'), contentDOM = doc.createElement('div');
      dom.className = 'workspace-toggle';
      contentDOM.className = 'workspace-toggle__content';
      contentDOM.id = 'toggle-' + crypto.randomUUID();
      button.type = 'button';
      button.contentEditable = 'false';
      button.setAttribute('aria-controls', contentDOM.id);
      const setOpen = open => {
        dom.dataset.open = String(open);
        if (dom.dataset.blockId) opened.set(dom.dataset.blockId, open);
        button.setAttribute('aria-expanded', String(open));
        button.textContent = open ? '▾' : '▸';
      };
      const sync = model => {
        if (model.type !== node.type) return false;
        dom.dataset.toggleLevel = model.attrs.level;
        dom.dataset.blockId = model.attrs.blockId;
        if (model.attrs.color) dom.dataset.color = model.attrs.color;
        else delete dom.dataset.color;
        button.setAttribute('aria-label', model.firstChild?.textContent || 'Seção recolhível');
        return true;
      };
      dom.append(button, contentDOM);
      button.addEventListener('click', () => setOpen(dom.dataset.open !== 'true'));
      sync(node);
      setOpen(opened.get(node.attrs.blockId) ?? !node.firstChild?.textContent);
      return {dom, contentDOM, update: sync, stopEvent: e => button.contains(e.target),
        ignoreMutation: change => change.type !== 'selection' && !contentDOM.contains(change.target)};
    };
  },
});

// Each panel remains an ordinary linked view with its own source and configuration.
export const WorkspaceViewTabs = Node.create({
  name: 'workspaceViewTabs',
  group: 'block',
  content: 'linkedWorkView+',
  isolating: true,
  parseHTML() { return [{tag: 'section[data-workspace-view-tabs]'}]; },
  renderHTML({HTMLAttributes}) { return ['section', {...HTMLAttributes, 'data-workspace-view-tabs': ''}, 0]; },
  addNodeView() {
    return ({node, view}) => {
      const doc = view.dom.ownerDocument;
      const dom = doc.createElement('section'), tabs = doc.createElement('div'), contentDOM = doc.createElement('div');
      dom.className = 'workspace-view-tabs';
      tabs.contentEditable = 'false';
      tabs.setAttribute('role', 'tablist');
      tabs.setAttribute('aria-label', 'Visualizações da base');
      dom.append(tabs, contentDOM);
      let selected, dead = false;
      function select(id, focus = false) {
        selected = id;
        for (const tab of tabs.children) {
          const active = tab.dataset.panel === id;
          tab.setAttribute('aria-selected', String(active));
          tab.tabIndex = active ? 0 : -1;
          if (active && focus) tab.focus();
        }
        for (const panel of contentDOM.children) panel.hidden = panel.dataset.blockId !== id;
      }
      function draw() {
        if (dead) return;
        const panels = [...contentDOM.children].filter(panel => panel.dataset.linkedWorkView);
        if (!panels.length) return;
        const buttons = new Map([...tabs.children].map(tab => [tab.dataset.panel, tab]));
        for (const [index, panel] of panels.entries()) {
          const id = panel.dataset.blockId;
          const tab = buttons.get(id) || doc.createElement('button');
          tab.type = 'button';
          tab.dataset.panel = id;
          tab.id = 'view-tab-' + id;
          tab.setAttribute('role', 'tab');
          tab.setAttribute('aria-controls', 'view-panel-' + id);
          const label = panel.querySelector('header strong')?.textContent;
          const name = label && label !== 'Visualização vinculada' ? label : 'Visualização ' + (index + 1);
          const layout = panel.dataset.viewLayout || 'table';
          if (tab.textContent !== name || tab.dataset.viewLayout !== layout) {
            tab.dataset.viewLayout = layout;
            tab.innerHTML = icon(viewLayoutGlyph(layout));
            tab.append(doc.createTextNode(name));
          }
          panel.id = 'view-panel-' + id;
          panel.setAttribute('role', 'tabpanel');
          panel.setAttribute('aria-labelledby', tab.id);
          if (tabs.children[index] !== tab) tabs.insertBefore(tab, tabs.children[index] || null);
          buttons.delete(id);
        }
        for (const tab of buttons.values()) tab.remove();
        select(panels.some(panel => panel.dataset.blockId === selected) ? selected : panels[0].dataset.blockId);
      }
      // Keep tab navigation outside ProseMirror's editable selection.
      tabs.addEventListener('mousedown', event => {
        if (event.target.closest('[role=tab]')) event.preventDefault();
      });
      tabs.addEventListener('click', event => {
        const tab = event.target.closest('[role=tab]');
        if (tab) select(tab.dataset.panel, true);
      });
      tabs.addEventListener('keydown', event => {
        const keys = ['ArrowRight', 'ArrowLeft', 'Home', 'End'];
        if (!keys.includes(event.key)) return;
        const all = [...tabs.children], index = all.indexOf(event.target);
        if (index < 0) return;
        event.preventDefault();
        const next = event.key === 'Home' ? 0 : event.key === 'End' ? all.length - 1
          : (index + (event.key === 'ArrowRight' ? 1 : -1) + all.length) % all.length;
        select(all[next].dataset.panel, true);
      });
      const observer = new doc.defaultView.MutationObserver(draw);
      observer.observe(contentDOM, {childList: true});
      dom.addEventListener('workspace-view-loaded', draw);
      dom.dataset.blockId = node.attrs.blockId;
      return {dom, contentDOM, stopEvent: event => tabs.contains(event.target),
        ignoreMutation: change => tabs.contains(change.target) || change.type === 'attributes' ||
          (change.type === 'selection' && tabs.contains(doc.activeElement)),
        destroy() {dead = true; observer.disconnect(); dom.removeEventListener('workspace-view-loaded', draw);}};
    };
  },
});
