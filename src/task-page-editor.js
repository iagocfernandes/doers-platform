import { Editor, Node } from '@tiptap/core';
import { WorkspaceToggle, WorkspaceViewTabs } from './workspace-sections.js';
import StarterKit from '@tiptap/starter-kit';
import { TaskList, TaskItem } from '@tiptap/extension-list';
import { TableKit } from '@tiptap/extension-table';
import { TextSelection } from '@tiptap/pm/state';
import { identifyBlocks, PageBlockIdentity, linkedWorkViewNode, mountBlockTools, validViewConfig } from './task-page-blocks.js';
import { workspacePageId, workspacePageLinkNode } from './workspace-page-link.js';
import { pageFormats, storedDocument } from './page-formats.js';
import { workspaceBlocks } from './workspace-blocks.js';
import { mountGestures } from './workspace-gestures.js';

// Legacy descriptions are text, including strings that resemble HTML.
function textDocument(text) {
  return { type: 'doc', content: String(text || '').split(/\r\n|\r|\n/).map(line => ({
    type: 'paragraph', ...(line ? { content: [{ type: 'text', text: line }] } : {}),
  })) };
}

export function mountTaskEditor(host, { document = null, description = '', readOnly = false, files = null, fileAttachments = true, workspaceAttachments = false, linkedViews = null, workspacePages = null, gestures = null, onChange = () => {} } = {}) {
  let isReadOnly = readOnly, destroyed = false, uploadBookmark = null, pendingInsert = null, placeFile = null;
  const fileViews=new Set();
  const fileLabel = workspaceAttachments ? 'arquivo' : 'PDF';
  const previewLabel = workspaceAttachments ? 'Ver prévia' : 'Ver PDF';
  const container = host.ownerDocument.createElement('div');
  container.className = 'task-page-editor';
  container.classList.toggle('has-gestures', Boolean(gestures));
  const trigger = host.ownerDocument.createElement('button');
  trigger.type = 'button';
  trigger.className = 'task-page-editor__trigger';
  trigger.textContent = '+ Inserir conteúdo';
  trigger.setAttribute('aria-label', 'Inserir e formatar conteúdo');
  trigger.setAttribute('aria-expanded', 'false');
  const toolbar = host.ownerDocument.createElement('div');
  toolbar.className = 'task-page-editor__toolbar';
  toolbar.setAttribute('role', 'toolbar');
  toolbar.setAttribute('aria-label', 'Formatação da página');
  const surface = host.ownerDocument.createElement('div');
  surface.className = 'task-page-editor__surface';
  toolbar.hidden = true;
  const fileInput = host.ownerDocument.createElement('input');
  fileInput.type = 'file';
  fileInput.accept = workspaceAttachments ? '.pdf,.png,.jpg,.jpeg,.json' : 'application/pdf,.pdf';
  fileInput.hidden = true;
  fileInput.setAttribute('aria-label', 'Anexar ' + fileLabel + ' à página');
  const fileStatus=host.ownerDocument.createElement('p');fileStatus.className='task-page-editor__file-status';fileStatus.setAttribute('role','status');
  container.append(trigger, toolbar, fileInput, fileStatus, surface);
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
  let headingSelect, pdfButton, sendFile, uploading=false;
  let editor;
  const TaskFile=Node.create({
    name:'fileAttachment',group:'block',atom:true,draggable:true,
    addAttributes(){return {attachmentId:{default:null}};},
    parseHTML(){return [{tag:'div[data-task-file-id]',getAttrs:el=>({attachmentId:el.getAttribute('data-task-file-id')})}];},
    renderHTML({node}){return ['div',{'data-task-file-id':node.attrs.attachmentId},workspaceAttachments ? 'Arquivo' : 'PDF'];},
    addNodeView(){return ({node,getPos,editor:instance})=>{
      const doc=host.ownerDocument,dom=doc.createElement('div');dom.className='task-page-file';dom.contentEditable='false';dom.dataset.taskFileId=node.attrs.attachmentId;if(gestures)dom.dataset.blockId=node.attrs.blockId;
      const heading = doc.createElement('strong'), tools = doc.createElement('div');
      const message = doc.createElement('p'), preview = doc.createElement('div');
      heading.textContent = 'Carregando ' + fileLabel + '…';
      message.setAttribute('role', 'status');
      const view = doc.createElement('button'), download = doc.createElement('button'), remove = doc.createElement('button');
      for (const button of [view, download, remove]) button.type = 'button';
      view.textContent = previewLabel;
      download.textContent = 'Baixar';
      remove.textContent = 'Remover bloco';
      view.disabled = download.disabled = true;
      tools.append(view, download, remove);
      dom.append(heading, tools, message, preview);

      let dead = false, url = '', file = null, abort = null;
      const supported = ['application/pdf', 'image/png', 'image/jpeg', 'application/json'];
      const clear = () => {
        abort?.abort();
        abort = null;
        if (url) URL.revokeObjectURL(url);
        url = '';
        preview.replaceChildren();
        view.textContent = previewLabel;
      };
      const readOnly = () => { remove.hidden = !instance.isEditable; };
      const state = {readOnly};
      fileViews.add(state);
      readOnly();
      Promise.resolve(files?.list()).then(rows => {
        if (dead) return;
        file = rows?.find(item => item.id === node.attrs.attachmentId &&
          (workspaceAttachments ? supported.includes(item.mime_type) : item.mime_type === 'application/pdf'));
        heading.textContent = file?.name || (workspaceAttachments ? 'Arquivo indisponível' : 'PDF indisponível');
        view.disabled = download.disabled = !file;
        view.hidden = file?.mime_type === 'application/json';
      }).catch(() => {
        if (!dead) heading.textContent = 'Não foi possível carregar o ' + fileLabel + '.';
      });
      async function open(save) {
        if (!file || !files) return;
        if (!save && url) { clear(); return; }
        clear();
        const pending = new AbortController();
        abort = pending;
        message.textContent = 'Abrindo ' + fileLabel + '…';
        try {
          const blob = await files.fetch(file.id, {signal: pending.signal});
          if (dead || pending.signal.aborted) return;
          const mime = blob.type.split(';')[0].toLowerCase();
          if (mime !== file.mime_type) throw Error('O tipo de arquivo recebido é diferente.');
          url = URL.createObjectURL(new Blob([blob], {type: mime}));
          if (save) {
            const link = doc.createElement('a');
            link.href = url;
            link.download = file.name;
            link.click();
            clear();
          } else if (mime === 'application/pdf') {
            const object = doc.createElement('object');
            object.type = mime;
            object.data = url;
            object.setAttribute('title', 'Prévia de ' + file.name);
            object.textContent = 'Use Baixar para abrir este PDF.';
            preview.append(object);
          } else if (mime === 'image/png' || mime === 'image/jpeg') {
            const image = doc.createElement('img');
            image.alt = file.name;
            image.src = url;
            image.style.maxWidth = '100%';
            preview.append(image);
          }
          if (!save) view.textContent = 'Fechar prévia';
          message.textContent = '';
        } catch (error) {
          if (!dead && !pending.signal.aborted) message.textContent = error.message || 'Não foi possível abrir o ' + fileLabel + '.';
        }
      }
      view.addEventListener('click',()=>open(false));download.addEventListener('click',()=>open(true));remove.addEventListener('click',()=>{if(!instance.isEditable)return;const pos=getPos();if(typeof pos==='number')instance.chain().focus().deleteRange({from:pos,to:pos+node.nodeSize}).run();});
      return {dom,stopEvent:()=>true,ignoreMutation:()=>true,destroy(){dead=true;clear();fileViews.delete(state);}};
    };}
  });
  // The editor starts with its first block picked; that only shows after somebody picks one.
  container.classList.add('is-untouched');
  // Who goes on to use a base that was picked is no longer choosing the block: its mark goes away.
  // The editor still holds it, so it gives the keyboard away: no key and no shortcut reaches a block that does not look picked.
  // What gets there all the same, as a cut or a paste, only shows the mark again.
  const guard = (view, event) => {
    if (!container.classList.contains('is-untouched') || !view.state.selection.node) return false;
    if (event.type === 'keydown' && !['Backspace', 'Delete', 'Enter'].includes(event.key) && (event.metaKey || event.ctrlKey || event.key.length > 1 && event.key !== 'Tab')) return false;
    event.preventDefault();
    container.classList.remove('is-untouched');
    return true;
  };
  const inBase = event => Boolean(event.target.closest?.('.task-linked-view, .workspace-view-tabs'));
  const letGo = () => {
    if (destroyed || !editor.state.selection.node || !editor.view.hasFocus()) return;
    container.classList.add('is-untouched');
    editor.view.dom.blur();
    // Without a place in the text left behind, that the browser would still edit by its own shortcuts.
    host.ownerDocument.getSelection()?.removeAllRanges();
  };
  container.addEventListener('pointerdown', event => {
    if (!inBase(event)) return;
    container.classList.add('is-untouched');
    // After the press gave the focus to whom it is for, even when it ends somewhere else.
    host.ownerDocument.defaultView.setTimeout(letGo);
  }, true);
  container.addEventListener('mouseup', event => {if (inBase(event)) letGo();}, true);
  editor = new Editor({
    element: surface,
    extensions: [PageBlockIdentity, WorkspaceToggle, WorkspaceViewTabs, ...(fileAttachments ? [TaskFile] : []), linkedWorkViewNode(host,()=>linkedViews), ...(workspacePages ? [workspacePageLinkNode(host.ownerDocument,()=>workspacePages)] : []), ...pageFormats({authoring: Boolean(gestures), openLink: workspacePages?.open}), ...workspaceBlocks(host.ownerDocument, {files: () => files, menu: () => gestures?.menu || null}), StarterKit.configure({ document: false, link: false, underline: false, code: false, codeBlock: false, heading: { levels: [1, 2, 3, 4] } }), TaskList, TaskItem.configure({ nested: true }), TableKit.configure({table: {allowTableNodeSelection: Boolean(gestures)}})],
    content: identifyBlocks(document || textDocument(description)),
    editable: !readOnly,
    editorProps: { attributes: { 'aria-label': 'Conteúdo da página', 'aria-multiline': 'true', role: 'textbox' },
      handleDOMEvents: {keydown: guard, beforeinput: guard, cut: guard, paste: guard} },
    onUpdate: ({ editor: updated }) => onChange(storedDocument(updated.getJSON()), updated.getText({ blockSeparator: '\n' })),
    onFocus: () => container.classList.remove('is-untouched'),
    onSelectionUpdate: () => updateToolbar(),
    onTransaction: ({transaction}) => {
      if (transaction.selectionSet) container.classList.remove('is-untouched');
      if (uploadBookmark) uploadBookmark = uploadBookmark.map(transaction.mapping);
      if (pendingInsert?.bookmark) pendingInsert.bookmark = pendingInsert.bookmark.map(transaction.mapping);
      if (Number.isInteger(pendingInsert?.at)) pendingInsert.at = transaction.mapping.map(pendingInsert.at, -1);
      updateToolbar();
    },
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
    if(pdfButton)pdfButton.disabled=isReadOnly||!files||uploading;
    container.classList.toggle('is-empty', editor.isEmpty && !isReadOnly);
    if (headingSelect) {
      headingSelect.disabled = isReadOnly;
      headingSelect.value = [1, 2, 3, 4].find(level => editor.isActive('heading', { level }))?.toString() || '0';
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
    for (const [value, label] of [['0', 'Texto'], ['1', 'Título 1'], ['2', 'Título 2'], ['3', 'Título 3'], ['4', 'Título 4']]) {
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
    addButton('Inserir texto',chain=>chain.insertContent({type:'paragraph'}).run(),null,null,'+ Texto');
    if (fileAttachments) {
      pdfButton = host.ownerDocument.createElement('button');
      pdfButton.type = 'button';
      pdfButton.textContent = workspaceAttachments ? '+ Arquivo' : '+ PDF';
      pdfButton.setAttribute('aria-label', 'Anexar ' + fileLabel);
      pdfButton.title = files ? 'Anexar ' + fileLabel : 'Informe um título para anexar um ' + fileLabel;
      pdfButton.disabled = !files || isReadOnly;
      pdfButton.addEventListener('mousedown', event => event.preventDefault());
      pdfButton.addEventListener('click', () => {
        placeFile = null;
        uploadBookmark = editor.state.selection.getBookmark();
        fileInput.click();
        setMenuOpen(false);
      });
      toolbar.append(pdfButton);
      sendFile = async file => {
        if (!file || !files || isReadOnly || uploading) return;
        uploading = true;
        pdfButton.disabled = true;
        fileStatus.textContent = 'Enviando ' + fileLabel + '…';
        try {
          const metadata = await files.upload(file, {onProgress: percent => {
            if (!destroyed) fileStatus.textContent = 'Enviando ' + fileLabel + ': ' + percent + '%';
          }});
          if (destroyed || isReadOnly) return;
          const selection = uploadBookmark?.resolve(editor.state.doc);
          if (placeFile) placeFile(metadata.id);
          else {
            if (selection) editor.commands.setTextSelection({from: selection.from, to: selection.to});
            editor.chain().focus().insertContent([
              {type: 'fileAttachment', attrs: {attachmentId: metadata.id}}, {type: 'paragraph'},
            ]).run();
          }
          const done = fileStatus.textContent = (workspaceAttachments ? 'Arquivo' : 'PDF') + ' anexado à página.';
          // On a page of the workspace the file itself is the answer: the words go away.
          if (gestures) setTimeout(() => {if (fileStatus.textContent === done) fileStatus.textContent = '';}, 3000);
        } catch (error) {
          if (!destroyed) fileStatus.textContent = error.message || 'Não foi possível anexar o ' + fileLabel + '.';
        } finally {
          uploading = false;
          uploadBookmark = placeFile = null;
          if (!destroyed) pdfButton.disabled = isReadOnly || !files;
        }
      };
      fileInput.addEventListener('change', () => {
        const file = fileInput.files?.[0];
        fileInput.value = '';
        void sendFile(file);
      });

    }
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
  function insertBlock(type, attrs, range) {
    if (isReadOnly || destroyed) return false;
    return editor.chain().insertContentAt(range, [
      {type, attrs: {...attrs, blockId: crypto.randomUUID()}},
      {type: 'paragraph'},
    ]).focus(null, {scrollIntoView: false}).run();
  }

  function insertLinkedView(viewId, config = null, range = editor.state.selection) {
    if (typeof viewId !== 'string' || !viewId || !validViewConfig(config)) return false;
    return insertBlock('linkedWorkView', {viewId, config: structuredClone(config)}, range);
  }

  function openPicker(picker, insert, range) {
    if (isReadOnly || destroyed || typeof picker !== 'function') return false;
    const {doc, selection} = editor.state;
    const at = range?.at;
    const slash = range && !Number.isInteger(at);
    const pending = Number.isInteger(at) ? {at} : {
      bookmark: slash ? TextSelection.create(doc, range.from, range.to).getBookmark() : selection.getBookmark(),
    };
    const expected = slash ? doc.textBetween(range.from, range.to) : null;
    pendingInsert = pending;
    const launched = picker((...args) => {
      if (isReadOnly || destroyed || pendingInsert !== pending) return false;
      let position = pending.at;
      if (pending.bookmark) {
        const current = pending.bookmark.resolve(editor.state.doc);
        const replace = expected !== null && editor.state.doc.textBetween(current.from, current.to) === expected;
        position = {from: replace ? current.from : current.to, to: current.to};
      }
      const inserted = insert(position, ...args);
      if (inserted && pendingInsert === pending) pendingInsert = null;
      return inserted;
    });
    if (launched === false && pendingInsert === pending) pendingInsert = null;
    return launched !== false;
  }

  function openWorkspacePagePicker(range) {
    return openPicker(workspacePages?.create?.bind(workspacePages), (position, pageId) =>
      workspacePageId(pageId) && insertBlock('workspacePageLink', {pageId}, position), range);
  }

  function openLinkedViewPicker(range) {
    return openPicker(linkedViews?.openInsert?.bind(linkedViews), (position, viewId, config) =>
      insertLinkedView(viewId, config, position), range);
  }

  trigger.hidden = isReadOnly || Boolean(gestures);
  const blockTools = gestures ? mountGestures(editor, container, {
    ...gestures,
    open: workspacePages?.open,
    createPage: workspacePages?.create,
    insertView: linkedViews?.openInsert?.bind(linkedViews),
    attachFile: pdfButton && files ? place => {
      if (pdfButton.disabled) return;
      placeFile = place;
      fileInput.accept = '.pdf,.png,.jpg,.jpeg,.json';
      fileInput.click();
    } : null,
    /** An image chosen now, or the one that was pasted or dropped. */
    attachImage: pdfButton && files ? (place, file = null) => {
      if (pdfButton.disabled) return;
      placeFile = place;
      fileInput.accept = '.png,.jpg,.jpeg';
      if (file) return sendFile(file);
      fileInput.click();
    } : null,
  }) : mountBlockTools(editor, container, {
    getViews: () => linkedViews,
    attachPDF: !pdfButton ? null : () => {
      if (!pdfButton.disabled) pdfButton.click();
      else fileStatus.textContent = 'Informe um título para anexar um PDF.';
    },
  });
  updateToolbar();
  return {
    setFiles: value => { files=value; if(pdfButton)pdfButton.title=files?'Anexar PDF':'Informe um título para anexar um PDF'; updateToolbar(); },
    setReadOnly: value => {
      isReadOnly = Boolean(value);
      if (isReadOnly) pendingInsert = null;
      editor.setEditable(!isReadOnly, false);
      trigger.hidden = isReadOnly || Boolean(gestures);
      setMenuOpen(false);
      updateToolbar();
      for(const view of fileViews)view.readOnly();
      blockTools.refresh();
    },
    getSelection: () => editor.isFocused ? { from: editor.state.selection.from, to: editor.state.selection.to } : null,
    restoreSelection: snapshot => {
      if (!snapshot || isReadOnly) return;
      editor.commands.setTextSelection({ from: snapshot.from, to: snapshot.to });
      editor.commands.focus(null, { scrollIntoView: false });
    },
    isBusy: () => uploading,
    insertLinkedView: (viewId, config = null) => {
      if (!linkedViews?.list?.().some(view => view.id === viewId)) return false;
      return insertLinkedView(viewId, config);
    },
    openLinkedViewPicker: () => openLinkedViewPicker(),
    openWorkspacePagePicker: () => openWorkspacePagePicker(),
    /** The link goes to the end of the page, before the empty line that closes it, wherever the cursor was. */
    openWorkspacePagePickerAtEnd: () => {
      const {doc} = editor.state, last = doc.lastChild;
      const blank = last?.type.name === 'paragraph' && !last.content.size && doc.childCount > 1;
      return openWorkspacePagePicker({at: doc.content.size - (blank ? last.nodeSize : 0)});
    },
    showBlock: id => blockTools.show?.(id) || false,
    getJSON: () => storedDocument(editor.getJSON()),
    getText: () => editor.getText({ blockSeparator: '\n' }),
    destroy: () => { destroyed=true; pendingInsert=null; host.ownerDocument.removeEventListener('pointerdown', onDocumentPointerDown); blockTools.destroy(); editor.destroy(); container.remove(); },
  };
}
