import { Editor } from '@tiptap/core';
import StarterKit from '@tiptap/starter-kit';
import { TaskList, TaskItem } from '@tiptap/extension-list';
import { TableKit } from '@tiptap/extension-table';

// Legacy descriptions are text, including strings that resemble HTML.
function textDocument(text) {
  return { type: 'doc', content: String(text || '').split(/\r\n|\r|\n/).map(line => ({
    type: 'paragraph', ...(line ? { content: [{ type: 'text', text: line }] } : {}),
  })) };
}

export function mountTaskEditor(host, { document = null, description = '', readOnly = false, onChange = () => {} } = {}) {
  let isReadOnly = readOnly;
  const container = host.ownerDocument.createElement('div');
  container.className = 'task-page-editor';
  const trigger = host.ownerDocument.createElement('button');
  trigger.type = 'button';
  trigger.className = 'task-page-editor__trigger';
  trigger.textContent = '+';
  trigger.setAttribute('aria-label', 'Inserir e formatar conteúdo');
  trigger.setAttribute('aria-expanded', 'false');
  const toolbar = host.ownerDocument.createElement('div');
  toolbar.className = 'task-page-editor__toolbar';
  toolbar.setAttribute('role', 'toolbar');
  toolbar.setAttribute('aria-label', 'Formatação da página');
  const surface = host.ownerDocument.createElement('div');
  surface.className = 'task-page-editor__surface';
  toolbar.hidden = true;
  container.append(trigger, toolbar, surface);
  host.append(container);

  function setMenuOpen(open) {
    toolbar.hidden = !open || isReadOnly;
    trigger.setAttribute('aria-expanded', String(!toolbar.hidden));
  }
  trigger.addEventListener('mousedown', event => event.preventDefault());
  trigger.addEventListener('click', () => setMenuOpen(toolbar.hidden));
  function onDocumentPointerDown(event) {
    if (!container.contains(event.target)) setMenuOpen(false);
  }
  function onKeyDown(event) {
    if (event.key === 'Escape' && !toolbar.hidden) {
      event.stopPropagation();
      setMenuOpen(false);
      trigger.focus();
    }
  }
  host.ownerDocument.addEventListener('pointerdown', onDocumentPointerDown);
  container.addEventListener('keydown', onKeyDown);
  const buttons = [];
  let headingSelect;
  let editor;
  editor = new Editor({
    element: surface,
    extensions: [StarterKit.configure({ link: false, underline: false, codeBlock: false, heading: { levels: [1, 2, 3] } }), TaskList, TaskItem.configure({ nested: true }), TableKit],
    content: document || textDocument(description),
    editable: !readOnly,
    editorProps: { attributes: { 'aria-label': 'Conteúdo da página', 'aria-multiline': 'true', role: 'textbox' } },
    onUpdate: ({ editor: updated }) => onChange(updated.getJSON(), updated.getText({ blockSeparator: '\n' })),
    onSelectionUpdate: () => updateToolbar(),
    onTransaction: () => updateToolbar(),
  });
  function addButton(label, action, active, can, shortLabel = label, tableOnly = false) {
    const button = host.ownerDocument.createElement('button');
    button.type = 'button';
    button.textContent = shortLabel;
    button.title = label;
    button.setAttribute('aria-label', label);
    button.addEventListener('mousedown', event => event.preventDefault());
    button.addEventListener('click', () => { action(editor.chain().focus()); setMenuOpen(false); });
    toolbar.append(button);
    buttons.push({ button, active, can, tableOnly });
  }
  function updateToolbar() {
    if (!editor) return;
    container.classList.toggle('is-empty', editor.isEmpty && !isReadOnly);
    if (headingSelect) {
      headingSelect.disabled = isReadOnly;
      headingSelect.value = [1, 2, 3].find(level => editor.isActive('heading', { level }))?.toString() || '0';
    }
    for (const { button, active, can, tableOnly } of buttons) {
      button.hidden = Boolean(tableOnly && !editor.isActive('table'));
      if (active) button.setAttribute('aria-pressed', String(active()));
      button.disabled = isReadOnly || (can ? !can() : false);
    }
  }
  {
    headingSelect = host.ownerDocument.createElement('select');
    headingSelect.setAttribute('aria-label', 'Estilo do texto');
    for (const [value, label] of [['0', 'Texto'], ['1', 'Título 1'], ['2', 'Título 2'], ['3', 'Título 3']]) {
      const option = host.ownerDocument.createElement('option');
      option.value = value;
      option.textContent = label;
      headingSelect.append(option);
    }
    headingSelect.addEventListener('change', () => {
      const level = Number(headingSelect.value);
      const chain = editor.chain().focus();
      if (level) chain.setHeading({ level }).run();
      else chain.setParagraph().run();
      setMenuOpen(false);
    });
    toolbar.append(headingSelect);
    addButton('Negrito', chain => chain.toggleBold().run(), () => editor.isActive('bold'), null, 'N');
    addButton('Itálico', chain => chain.toggleItalic().run(), () => editor.isActive('italic'), null, 'I');
    addButton('Lista com marcadores', chain => chain.toggleBulletList().run(), () => editor.isActive('bulletList'), null, '• Lista');
    addButton('Lista numerada', chain => chain.toggleOrderedList().run(), () => editor.isActive('orderedList'), null, '1. Lista');
    addButton('Lista de tarefas', chain => chain.toggleTaskList().run(), () => editor.isActive('taskList'), null, '☑ Tarefas');
    addButton('Inserir tabela', chain => chain.insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run(), null, () => editor.can().insertTable({ rows: 3, cols: 3, withHeaderRow: true }), '+ Tabela');
    addButton('Adicionar linha', chain => chain.addRowAfter().run(), null, () => editor.can().addRowAfter(), '+ Linha', true);
    addButton('Remover linha', chain => chain.deleteRow().run(), null, () => editor.can().deleteRow(), '− Linha', true);
    addButton('Adicionar coluna', chain => chain.addColumnAfter().run(), null, () => editor.can().addColumnAfter(), '+ Coluna', true);
    addButton('Remover coluna', chain => chain.deleteColumn().run(), null, () => editor.can().deleteColumn(), '− Coluna', true);
    addButton('Excluir tabela', chain => chain.deleteTable().run(), null, () => editor.can().deleteTable(), 'Excluir tabela', true);
    addButton('Desfazer', chain => chain.undo().run(), null, () => editor.can().undo(), '↶');
    addButton('Refazer', chain => chain.redo().run(), null, () => editor.can().redo(), '↷');
  }
  trigger.hidden = isReadOnly;
  updateToolbar();
  return {
    setReadOnly: value => {
      isReadOnly = Boolean(value);
      editor.setEditable(!isReadOnly, false);
      trigger.hidden = isReadOnly;
      setMenuOpen(false);
      updateToolbar();
    },
    getSelection: () => editor.isFocused ? { from: editor.state.selection.from, to: editor.state.selection.to } : null,
    restoreSelection: snapshot => {
      if (!snapshot || isReadOnly) return;
      editor.commands.setTextSelection({ from: snapshot.from, to: snapshot.to });
      editor.commands.focus(null, { scrollIntoView: false });
    },
    getJSON: () => editor.getJSON(),
    getText: () => editor.getText({ blockSeparator: '\n' }),
    destroy: () => { host.ownerDocument.removeEventListener('pointerdown', onDocumentPointerDown); editor.destroy(); container.remove(); },
  };
}
