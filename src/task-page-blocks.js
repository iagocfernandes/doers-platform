import {icon} from '../dist/ui.js';
import {workspaceCalendar} from '../dist/workspace-calendar.js';
import { Extension, Node } from '@tiptap/core';
import { Plugin } from '@tiptap/pm/state';
import { appendLinkedViewTab, linkedViewLocation, maxViewTabs, removeLinkedViewTab } from './linked-view-tabs.js';
import { workspaceTimeline } from '../dist/workspace-timeline.js';
import {viewLayoutGlyph} from './workspace-sections.js';

const structural = ['paragraph','heading','bulletList','orderedList','listItem','taskList','taskItem','blockquote','horizontalRule','table','tableRow','tableCell','tableHeader','fileAttachment','linkedWorkView','workspacePageLink','workspaceToggle','workspaceViewTabs'];
const uuid = () => crypto.randomUUID();
export function identifyBlocks(value) {
  const seen = new Set();
  function visit(node) {
    if (structural.includes(node.type)) {
      node.attrs = {...node.attrs};
      if (!node.attrs.blockId || seen.has(node.attrs.blockId)) node.attrs.blockId = uuid();
      seen.add(node.attrs.blockId);
    }
    node.content?.forEach(visit);
    return node;
  }
  return visit(structuredClone(value));
}
export const PageBlockIdentity = Extension.create({
  name: 'pageBlockIdentity',
  addGlobalAttributes() { return [{types:structural,attributes:{blockId:{default:null,parseHTML:el=>el.getAttribute('data-block-id'),renderHTML:attrs=>attrs.blockId?{'data-block-id':attrs.blockId}:{}}}}]; },
  addProseMirrorPlugins() { return [new Plugin({appendTransaction:(transactions,_oldState,state) => {
    if (!transactions.some(t=>t.docChanged)) return null;
    const seen=new Set(), tr=state.tr;
    state.doc.descendants((node,pos)=>{
      if (!structural.includes(node.type.name)) return;
      const id=node.attrs.blockId;
      if (!id || seen.has(id)) tr.setNodeMarkup(pos,undefined,{...node.attrs,blockId:uuid()});
      else seen.add(id);
    });
    return tr.docChanged?tr:null;
  }})]; },
});

const statusName={todo:'A fazer',in_progress:'Em andamento',waiting:'Para revisar',review:'Para revisar',completed:'Concluída',cancelled:'Cancelada'};
const priorityName={low:'Baixa',normal:'Normal',high:'Alta',urgent:'Urgente'};
const fieldNames=new Map(Object.entries({title:'Tarefa',status:'Situação',priority:'Prioridade',project_id:'Projeto',
  assignee_profile_id:'Responsável',assignee_user_id:'Pessoa',due_at:'Prazo',execute_at:'Execução',
  created_at:'Criação',updated_at:'Atualização'}));
const dateFields=new Set(['due_at','execute_at','created_at','updated_at']);
const dateFormat=new Intl.DateTimeFormat('pt-BR',{dateStyle:'short',timeZone:'America/Sao_Paulo'});

const columnGlyphs = {
  text: 'textLines', date: 'calendar', select: 'selectProperty', multi_select: 'list', checkbox: 'check', relation: 'external',
  url: 'external', email: 'mail', phone_number: 'phone', person: 'group', project: 'folder', status: 'clock',
};
const optionTones = ['green', 'amber', 'blue', 'lavender', 'pink', 'peach', 'gray'];
const statusTones = {todo: 'gray', in_progress: 'blue', waiting: 'amber', review: 'amber', completed: 'green', cancelled: 'gray'};

function propertyIcon(doc, type) {
  const badge = doc.createElement('span');
  badge.className = 'task-linked-view__property-icon';
  badge.setAttribute('aria-hidden', 'true');
  if (type === 'number' || type === 'title') badge.dataset.symbol = type === 'number' ? '#' : 'Aa';
  else badge.innerHTML = icon(columnGlyphs[type] || 'document');
  return badge;
}


function linkedRows(doc,rows,view,source,openRow){
  const layout=view?.layout||'table';
  const config=view?.config||{};
  const database=Boolean(view?.database_id);
  const definitions=new Map((database?(view.properties||[]):(source.properties?.()||[])).map(property=>[property.id,property]));
  const selected=config.visible_properties||[];
  const defaults=database?['title',...definitions.keys()]:['board','calendar'].includes(layout)?['title']:['title','status','due_at'];
  const columns=[...new Set(selected.includes('title')?['title',...selected]:[...defaults,...selected])]
    .filter(field=>fieldNames.has(field)||definitions.has(field));
  const fieldName=field=>view?.field_labels?.[field]||(database&&field==='title'?'Título':fieldNames.get(field)||definitions.get(field)?.name||field);
  const rawValue=(row,field)=>row[field]??row.property_values?.[field];

  function display(row,field,missing='—'){
    const value=rawValue(row,field);
    if(field==='assignee_profile_id'){
      const assignee=value||row.assignee_user_id;
      return assignee?source.assigneeName?.(row)||assignee:missing;
    }
    if(field==='assignee_user_id')return value?source.assigneeName?.(row)||value:missing;
    if(definitions.get(field)?.type==='checkbox')return database&&value==null?missing:value?'Sim':'Não';
    if(value===null||value===undefined||value==='')return missing;
    if(field==='project_id')return source.projectName?.(value)||value;
    if(field==='status')return statusName[value]||value;
    if(field==='priority')return priorityName[value]||value;
    if(dateFields.has(field)||definitions.get(field)?.type==='date'){
      const date=new Date(typeof value==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(value)?value+'T12:00:00Z':value);
      return Number.isNaN(date.getTime())?missing:dateFormat.format(date);
    }
    if(definitions.get(field)?.type==='relation')return (value||[]).map(id=>row.relation_titles?.[id]||'Registro vinculado').join(', ')||missing;
    if(Array.isArray(value))return value.join(', ')||missing;
    return String(value);
  }

  function rowButton(row){
    const button=doc.createElement('button');
    button.type='button';
    button.textContent=row.title||'Sem título';
    button.dataset.linkedRow=row.id;
    button.addEventListener('click',()=>openRow(row.id,row));
    return button;
  }

  function table(entries) {
    const table = doc.createElement('table');
    table.className = 'task-linked-view__table';
    const widths = columns.map(field => field === 'title' ? 308 : 220);
    table.style.width = widths.reduce((sum, width) => sum + width, 0) + 'px';
    const sizes = doc.createElement('colgroup');
    for (const width of widths) {
      const column = doc.createElement('col');
      column.style.width = width + 'px';
      sizes.append(column);
    }
    table.append(sizes);
    const labels = table.createTHead().insertRow(), body = table.createTBody();
    for (const field of columns) {
      const type = definitions.get(field)?.type || (dateFields.has(field) ? 'date'
        : field === 'title' ? 'title' : field === 'status' ? 'status' : field === 'priority' ? 'select'
        : field === 'project_id' ? 'project' : field.startsWith('assignee_') ? 'person' : 'text');
      const th = doc.createElement('th'), label = doc.createElement('span');
      th.scope = 'col';
      label.className = 'task-linked-view__column-name';
      label.textContent = fieldName(field);
      th.append(propertyIcon(doc, type), label);
      labels.append(th);
    }
    for (const row of entries) {
      const tr = body.insertRow();
      for (const field of columns) {
        const cell = tr.insertCell();
        if (field === 'title') {
          const button = rowButton(row);
          button.className = 'task-linked-view__table-title';
          const label = doc.createElement('span');
          label.textContent = button.textContent;
          button.innerHTML = icon('document');
          button.append(label);
          cell.append(button);
          continue;
        }
        const definition = definitions.get(field);
        const value = rawValue(row, field);
        const choices = (definition?.type === 'select' || definition?.type === 'multi_select')
          ? (Array.isArray(value) ? value : value ? [value] : []) : [];
        if (field === 'status' && value) {
          cell.append(tag(display(row, field), statusTones[value] || 'gray'));
        } else if (choices.length) {
          const tags = doc.createElement('div');
          tags.className = 'task-linked-view__tags';
          tags.title = choices.join(', ');
          for (const choice of choices) {
            const index = definition.options?.indexOf(choice) ?? -1;
            tags.append(tag(choice, index < 0 ? 'gray' : optionTones[index % optionTones.length]));
          }
          cell.append(tags);
        } else {
          cell.textContent = display(row, field);
        }
      }
    }
    return table;
  }

  function tag(value, tone) {
    const label = doc.createElement('span');
    label.className = 'task-linked-view__tag';
    label.dataset.tone = tone;
    label.textContent = value;
    return label;
  }

  function list(entries){
    const list=doc.createElement('ul');
    list.className='task-linked-list'+(database&&layout==='gallery'?' task-linked-gallery':'');
    for(const row of entries){
      const item=doc.createElement('li');
      item.append(rowButton(row));
      const meta=doc.createElement('div');
      meta.className='task-linked-meta';
      for(const field of columns.filter(field=>field!=='title')){
        const value=display(row,field,'');
        if(!value)continue;
        const detail=doc.createElement('span');
        detail.textContent=`${fieldName(field)} · ${value}`;
        meta.append(detail);
      }
      if(meta.childElementCount)item.append(meta);
      list.append(item);
    }
    return list;
  }

  if(database&&layout==='calendar'){
    const dateField = config.calendar_date_field || 'created_at';
    return workspaceCalendar(doc, rows, {
      dateOf: row => rawValue(row, dateField),
      renderRecord(row) {
        const entry = doc.createElement('div');
        entry.className = 'workspace-db__calendar-record';
        entry.append(rowButton(row));
        for (const field of columns.filter(key => key !== 'title' && key !== dateField)) {
          const value = display(row, field, '');
          if (!value) continue;
          const detail = doc.createElement('span');
          detail.textContent = value;
          entry.append(detail);
        }
        return entry;
      },
    });
  }
  if(database&&layout==='timeline')return workspaceTimeline(doc,rows,{
    startField:config.calendar_date_field||'created_at',endField:config.timeline_end_field,
    valueOf:rawValue,recordLabel:rowButton,
  });
  const isCalendar=layout==='calendar';
  const groupField=isCalendar?(config.calendar_date_field||(database?null:'due_at')):layout==='board'?(config.group_by||(database?null:'status')):null;
  const render=layout==='table'?table:list;
  if(!groupField)return render(rows);

  const groups=new Map();
  const groupType=definitions.get(groupField)?.type;
  if (database && layout === 'board' && groupType === 'select') {
    for (const option of definitions.get(groupField).options) groups.set(JSON.stringify(option), {label: option, entries: []});
  }
  const missing=({status:'Sem situação',priority:'Sem prioridade',project_id:'Sem projeto',
    assignee_profile_id:'Sem responsável',assignee_user_id:'Sem responsável'})[groupField]||
    (isCalendar?'Sem data':groupType==='select'?'Sem seleção':'Sem valor');
  for(const row of rows){
    const raw=rawValue(row,groupField);
    const label=display(row,groupField,missing);
    let groupValue=raw??null;
    if(groupField==='assignee_profile_id')groupValue=[raw||null,raw?null:row.assignee_user_id||null];
    if(groupType==='checkbox'&&!database)groupValue=Boolean(raw);
    const key=isCalendar?label:JSON.stringify(groupValue);
    if(!groups.has(key))groups.set(key,{label,entries:[]});
    groups.get(key).entries.push(row);
  }
  const grouped=doc.createElement('div');
  grouped.className='task-linked-groups'+(isCalendar?' is-calendar':'');
  for(const {label,entries} of groups.values()){
    const section=doc.createElement('section'),heading=doc.createElement('h4');
    heading.textContent=label;
    section.append(heading,render(entries));
    grouped.append(section);
  }
  return grouped;
}

export const validViewConfig = value => value === null || (typeof value === 'object' && !Array.isArray(value));

function parseViewConfig(value) {
  try {
    const config = JSON.parse(value);
    return validViewConfig(config) ? config : null;
  } catch {
    return null;
  }
}

export function linkedWorkViewNode(host, getSource) {
  return Node.create({
    name: 'linkedWorkView',
    group: 'block',
    atom: true,
    draggable: true,
    addAttributes() {
      return {
        viewId: {default: null, rendered: false},
        config: {
          default: null,
          parseHTML: element => parseViewConfig(element.getAttribute('data-linked-view-config')),
          renderHTML: attrs => attrs.config === null ? {} : {'data-linked-view-config': JSON.stringify(attrs.config)},
        },
      };
    },
    parseHTML() {
      return [{tag: 'section[data-linked-work-view]', getAttrs: el => ({viewId: el.getAttribute('data-linked-work-view')})}];
    },
    renderHTML({node, HTMLAttributes}) {
      return ['section', {...HTMLAttributes, 'data-linked-work-view': node.attrs.viewId}, 'Visualização vinculada'];
    },
    addNodeView() {
      return ({node, getPos, editor}) => {
        let model = node;
        const doc = host.ownerDocument, dom = doc.createElement('section');
        dom.className = 'task-linked-view';
        dom.contentEditable = 'false';
        dom.dataset.linkedWorkView = model.attrs.viewId;
        dom.dataset.blockId = model.attrs.blockId;
        const heading = doc.createElement('header'), title = doc.createElement('strong');
        title.className = 'task-linked-view__title';
        title.textContent = 'Visualização vinculada';
        function action(label, glyph, text = '') {
          const control = doc.createElement('button');
          control.type = 'button';
          control.title = label;
          control.setAttribute('aria-label', label);
          if (glyph) control.innerHTML = icon(glyph);
          if (text) control.append(doc.createTextNode(text));
          return control;
        }
        const tools = doc.createElement('div');
        const filter = action('Filtros', 'filter');
        const sort = action('Ordenação', 'sort');
        const configure = action('Opções da visualização', 'sliders');
        for (const control of [filter, sort, configure]) {
          control.hidden = true;
          control.className = 'task-linked-view__configure';
        }
        const openDatabase = action('Abrir base', 'external', 'Abrir base');
        const addTab = action('Adicionar aba', 'plus', 'Adicionar aba');
        const removeTab = action('Remover aba', 'close', 'Remover aba');
        const refresh = action('Atualizar visualização vinculada', 'refresh', 'Atualizar');
        openDatabase.hidden = addTab.hidden = removeTab.hidden = true;
        addTab.className = 'task-linked-view__add-tab';
        removeTab.className = 'task-linked-view__remove-tab';
        const create = action('Novo registro', null, 'Novo');
        create.className = 'task-linked-view__create';
        create.hidden = true;

        const createTools = doc.createElement('div'), actions = doc.createElement('details');
        const actionToggle = doc.createElement('summary'), actionMenu = doc.createElement('div');
        createTools.className = 'task-linked-view__create-tools';
        actions.className = 'task-linked-view__actions';
        actionToggle.setAttribute('aria-label', 'Mais ações da visualização');
        actionToggle.title = 'Mais ações da visualização';
        actionToggle.innerHTML = icon('more');
        actionMenu.className = 'task-linked-view__action-menu';
        actionMenu.append(openDatabase, addTab, removeTab, refresh);
        actions.append(actionToggle, actionMenu);
        createTools.append(create, actions);
        tools.className = 'task-linked-view__tools';
        tools.append(filter, sort, configure, createTools);

        const body = doc.createElement('div'), message = doc.createElement('p');
        const footer = doc.createElement('div'), footerCreate = action('Nova página', 'plus', 'Nova página');
        const more = action('Mostrar mais', null, 'Mostrar mais');
        more.hidden = footer.hidden = true;
        body.className = 'task-linked-view__rows';
        footer.className = 'task-linked-view__footer';
        footer.append(footerCreate);
        message.setAttribute('role', 'status');
        heading.append(title, tools);
        dom.append(heading, message, body, footer, more);
        const dismissActions = event => {
          if (!actions.contains(event.target)) actions.open = false;
        };
        actions.addEventListener('toggle', () => {
          if (actions.open) doc.addEventListener('pointerdown', dismissActions);
          else doc.removeEventListener('pointerdown', dismissActions);
        });
        actionMenu.addEventListener('click', event => {
          const control = event.target.closest('button');
          if (!control || control.disabled) return;
          actions.open = false;
          actionToggle.focus({preventScroll: true});
        }, true);
        actions.addEventListener('keydown', event => {
          if (event.key !== 'Escape' || !actions.open) return;
          event.preventDefault();
          event.stopPropagation();
          actions.open = false;
          actionToggle.focus({preventScroll: true});
        });

        let dead = false, ticket = 0, offset = 0, rows = [], abort, databaseId = null, effectiveView = null, openingCreate = false;

        function syncTabActions() {
          const enabled = Boolean(getSource()?.openInsert);
          const location = enabled && linkedViewLocation(editor, getPos, model.attrs.blockId);
          const showActions = Boolean(databaseId || location?.group);
          actions.hidden = !showActions;
          const refreshArea = showActions ? actionMenu : tools;
          if (refresh.parentElement !== refreshArea) {
            refresh.innerHTML = icon('refresh');
            if (showActions) {
              refresh.append(doc.createTextNode('Atualizar'));
              actionMenu.append(refresh);
            } else {
              tools.insertBefore(refresh, createTools);
            }
          }
          addTab.hidden = !location || (!databaseId && !location.group);
          addTab.disabled = Boolean(location?.group?.childCount >= maxViewTabs);
          addTab.title = addTab.disabled ? 'Limite de ' + maxViewTabs + ' abas atingido' : 'Adicionar aba';
          removeTab.hidden = !(location?.group?.childCount > 1);
        }
        addTab.addEventListener('click', () => {
          if (dead || !editor.isEditable || addTab.disabled) return;
          const origin = linkedViewLocation(editor, getPos, model.attrs.blockId);
          if (!origin || (!origin.group && !databaseId)) return;
          getSource()?.openInsert?.((id, config = null) => !dead && validViewConfig(config) &&
            appendLinkedViewTab(editor, getPos, origin, id, config), {databaseId});
        });
        removeTab.addEventListener('click', () => {
          if (!dead && getSource()?.openInsert) removeLinkedViewTab(editor, getPos, model.attrs.blockId);
        });
        editor.on('transaction', syncTabActions);
        openDatabase.addEventListener('click', () => {if (databaseId) getSource()?.openDatabase?.(databaseId);});
        async function openNewRecord(control) {
          if (dead || !editor.isEditable || !databaseId || openingCreate || control.disabled) return;
          openingCreate = true;
          create.disabled = footerCreate.disabled = true;
          try {
            await getSource()?.createRecord?.(effectiveView);
          } catch (error) {
            if (!dead) message.textContent = error.message || 'Não foi possível abrir o formulário do registro.';
          } finally {
            openingCreate = false;
            if (!dead) create.disabled = footerCreate.disabled = refresh.disabled;
          }
        }
        for (const control of [create, footerCreate]) {
          control.addEventListener('click', () => void openNewRecord(control));
        }

        function configureView(section) {
          if (!editor.isEditable || !databaseId) return;
          const snapshot = model;
          getSource()?.configure?.(structuredClone(snapshot.attrs), config => {
            if (dead || !editor.isEditable || !validViewConfig(config)) return false;
            const pos = getPos();
            if (typeof pos !== 'number') return false;
            const live = editor.state.doc.nodeAt(pos);
            if (!live?.eq(snapshot)) return false;
            const attrs = {...live.attrs, config: config === null ? null : structuredClone(config)};
            if (!live.eq(live.type.create(attrs))) {
              editor.view.dispatch(editor.state.tr.setNodeMarkup(pos, undefined, attrs));
            }
            return true;
          }, effectiveView, section);
        }
        configure.addEventListener('click', () => configureView());
        filter.addEventListener('click', () => configureView('filters'));
        sort.addEventListener('click', () => configureView('sort'));

        async function load(append = false) {
          const source = getSource();
          if (!source?.rows) {
            message.textContent = 'Salve a página para carregar esta visualização.';
            return;
          }
          const current = ++ticket;
          abort?.abort();
          abort = new AbortController();
          refresh.disabled = more.disabled = create.disabled = footerCreate.disabled = true;
          message.textContent = 'Carregando…';
          try {
            const {blockId, config} = model.attrs;
            const options = {limit: 20, offset: append ? offset : 0, signal: abort.signal};
            if (config !== null) options.config = config;
            const result = await source.rows(blockId, options);
            if (dead || current !== ticket) return;
            if (!Array.isArray(result.rows)) throw Error('Não foi possível conferir esta visualização.');
            rows = append ? [...new Map([...rows, ...result.rows].map(row => [row.id, row])).values()] : result.rows;
            const view = result.view;
            effectiveView = view;
            const titleText = view?.name || 'Visualização vinculada';
            const layout = view?.layout || 'table';
            title.innerHTML = icon(viewLayoutGlyph(layout));
            title.append(doc.createTextNode(titleText));
            dom.dataset.viewLayout = layout;
            dom.setAttribute('aria-label', titleText);
            dom.dispatchEvent(new doc.defaultView.CustomEvent('workspace-view-loaded', {bubbles: true}));
            databaseId = view?.database_id || null;
            openDatabase.hidden = !databaseId || !source.openDatabase;
            filter.hidden = sort.hidden = configure.hidden = !databaseId || !source.configure;
            filter.classList.toggle('is-active', Boolean(view?.config?.filters?.length));
            sort.classList.toggle('is-active', Boolean(view?.config?.sort?.length));
            create.hidden = !databaseId || !source.createRecord || !editor.isEditable;
            footer.hidden = create.hidden || layout !== 'table';
            createTools.classList.toggle('has-create', !create.hidden);
            actionToggle.innerHTML = icon(create.hidden ? 'more' : 'down');
            syncTabActions();
            const focusedId = body.contains(doc.activeElement) ? doc.activeElement.dataset.linkedRow : null;
            body.replaceChildren(linkedRows(doc, rows, view, source, (id, row) => getSource()?.open?.(id, view, row)));
            if (focusedId) [...body.querySelectorAll('[data-linked-row]')].find(button => button.dataset.linkedRow === focusedId)?.focus({preventScroll: true});
            offset = Number(result.next_offset);
            more.hidden = !result.has_more || !Number.isInteger(offset) || offset <= 0;
            message.textContent = rows.length || !footer.hidden ? '' : databaseId ? 'Nenhum registro nesta visualização.' : 'Nenhuma tarefa nesta visualização.';
          } catch (error) {
            if (!dead && current === ticket && error.name !== 'AbortError') message.textContent = error.message || 'Não foi possível carregar esta visualização.';
          } finally {
            if (!dead && current === ticket) {
              refresh.disabled = more.disabled = false;
              create.disabled = footerCreate.disabled = openingCreate;
            }
          }
        }

        refresh.addEventListener('click', () => load());
        more.addEventListener('click', () => load(true));
        const reload = () => {if (!dead) void load();};
        const unsubscribe = getSource()?.subscribe?.(reload);
        queueMicrotask(reload);
        return {
          dom,
          update(updated) {
            if (updated.type !== model.type || updated.attrs.blockId !== model.attrs.blockId || updated.attrs.viewId !== model.attrs.viewId) return false;
            const changed = !updated.eq(model);
            model = updated;
            if (changed) queueMicrotask(reload);
            return true;
          },
          stopEvent: () => true,
          ignoreMutation: () => true,
          destroy() {
            dead = true;
            editor.off('transaction', syncTabActions);
            doc.removeEventListener('pointerdown', dismissActions);
            unsubscribe?.();
            abort?.abort();
          },
        };
      };
    },
  });
}

// A small block UI over the same document model used by the agents.
export function mountBlockTools(editor,container,{getViews=()=>null,attachPDF=null,openWorkspacePage=null,openLinkedView=null,openFormatting=null,blockFirst=false}={}) {
  const doc=container.ownerDocument,gutter=doc.createElement('div'),plus=doc.createElement('button'),handle=doc.createElement('button'),menu=doc.createElement('div');
  gutter.className='task-block-gutter';plus.type=handle.type='button';plus.textContent='+';plus.setAttribute('aria-label','Adicionar bloco');handle.textContent='⠿';handle.setAttribute('aria-label','Ações do bloco');handle.style.touchAction='none';gutter.append(plus,handle);menu.className='task-block-menu';menu.hidden=true;menu.setAttribute('role','listbox');menu.setAttribute('aria-label','Tipos de bloco');container.append(gutter,menu);
  menu.id = 'task-block-menu-' + uuid();
  for (const button of [plus, handle]) {
    button.setAttribute('aria-haspopup', 'listbox');
    button.setAttribute('aria-controls', menu.id);
    button.setAttribute('aria-expanded', 'false');
  }
  let activeId=null,mode='',slash=null,options=[],index=0,dead=false,suppressed='',pointer=null,dragged=false;
  let menuAnchor, opener, insertionBlock;
  const plain=text=>String(text||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
  const narrowWorkspace = blockFirst ? doc.defaultView.matchMedia?.('(max-width: 599px)') : null;
  const workspaceScroll = container.closest('.workspace-pages__main');
  const workspaceToolbar = workspaceScroll?.querySelector(':scope > .workspace-pages__toolbar');
  const nodes=()=>{const rows=[];editor.state.doc.forEach((node,pos)=>rows.push({node,pos,id:node.attrs.blockId}));return rows;};
  const selected=()=>nodes().find(n=>n.id===activeId);
  const caretBlock = () => {
    const selection = editor.state.selection;
    const id = selection.node?.attrs.blockId || (selection.$from.depth && selection.$from.node(1).attrs.blockId);
    return nodes().find(block => block.id === id);
  };
  const close = () => {
    menu.hidden = true;
    opener?.setAttribute('aria-expanded', 'false');
    opener = null;
    insertionBlock = null;
    mode = '';
    slash = null;
    editor.view.dom.removeAttribute('aria-activedescendant');
    editor.view.dom.removeAttribute('aria-controls');
  };
  function visibleBounds() {
    const viewport = doc.defaultView.visualViewport;
    const viewportTop = viewport?.offsetTop ?? 0;
    return {
      top: Math.max(viewportTop, workspaceToolbar?.getBoundingClientRect().bottom ?? 0),
      bottom: Math.min(viewportTop + (viewport?.height ?? doc.documentElement.clientHeight),
        workspaceScroll?.getBoundingClientRect().bottom ?? Infinity),
    };
  }
  function place(anchor) {
    menuAnchor = anchor;
    const bounds = container.getBoundingClientRect();
    const viewport = visibleBounds();
    const below = anchor.bottom + 3;
    const above = anchor.top - menu.offsetHeight - 3;
    const top = below + menu.offsetHeight <= viewport.bottom ? below : Math.max(viewport.top, above);
    menu.style.top = (top - bounds.top) + 'px';
    menu.style.left = Math.max(0, Math.min(anchor.left - bounds.left, bounds.width - menu.offsetWidth)) + 'px';
  }
  function draw() {
    menu.replaceChildren();
    index = Math.min(index, Math.max(0, options.length - 1));
    if (!options.length) {
      const empty = doc.createElement('p');
      empty.textContent = 'Nenhum bloco encontrado';
      menu.append(empty);
    }
    options.forEach((option, i) => {
      const button = doc.createElement('button');
      button.type = 'button';
      button.tabIndex = -1;
      button.id = menu.id + '-' + i;
      button.setAttribute('role', 'option');
      button.setAttribute('aria-selected', String(i === index));
      button.textContent = option.label;
      button.disabled = !!option.disabled;
      button.addEventListener('mousedown', event => event.preventDefault());
      button.addEventListener('click', () => choose(i));
      menu.append(button);
    });
    editor.view.dom.setAttribute('aria-controls', menu.id);
    if (options.length) editor.view.dom.setAttribute('aria-activedescendant', menu.id + '-' + index);
    else editor.view.dom.removeAttribute('aria-activedescendant');
  }
  const insertOption = (label, apply, aliases = []) => ({label, apply, aliases});
  const basics=()=>[
    insertOption('Texto',chain=>chain.setParagraph().run(), ['text', 'plain']),
    ...[1,2,3].map(level=>insertOption('Título '+level,chain=>chain.setHeading({level}).run(), ['h' + level, '#'.repeat(level)])),
    insertOption('Lista com marcadores',chain=>chain.toggleBulletList().run(), ['bullet']),
    insertOption('Lista numerada',chain=>chain.toggleOrderedList().run(), ['num']),
    insertOption('Lista de tarefas',chain=>chain.toggleTaskList().run(), ['todo', 'checklist']),
    insertOption('Citação',chain=>chain.toggleBlockquote().run(), ['quote']),
    insertOption('Lista recolhível', chain => chain.insertContent({
      type: 'workspaceToggle', content: [{type: 'paragraph'}, {type: 'paragraph'}],
    }).run(), ['toggle']),
    insertOption('Divisor',chain=>chain.setHorizontalRule().run(), ['div']),
    insertOption('Tabela simples',chain=>chain.insertTable({rows:3,cols:3,withHeaderRow:true}).run(), ['table']),
    ...(attachPDF?[{label:'PDF · anexar arquivo',apply:()=>attachPDF()}]:[]),
    ...(openWorkspacePage ? [{label: 'Página', aliases: ['page'], deferred: openWorkspacePage}] : []),
    openLinkedView ? {label: 'Visualização vinculada', aliases: ['linked view'], deferred: openLinkedView}
      : {label:getViews()?.insertLabel||'Visualização vinculada de tarefas',aliases:['linked view'],submenu:true,apply:()=>viewOptions()},
    ...(openFormatting ? [{label: 'Formatação', formatting: true}] : []),
  ];
  function viewOptions(){const source=getViews(),views=source?.list?.()||[];mode='views';options=views.map(view=>({label:view.label||view.name||'Visualização',apply:chain=>chain.insertContent([{type:'linkedWorkView',attrs:{blockId:uuid(),viewId:view.id}},{type:'paragraph'}]).run()}));if(!options.length)options=[{label:'Crie uma visualização em Trabalho primeiro',disabled:true}];index=0;menu.hidden=false;draw();}
  function openInsert(anchor, query = '') {
    const key = plain(query.trim());
    const available = basics();
    const exact = available.filter(option => option.aliases?.includes(key));
    options = exact.length ? exact : available.filter(option =>
      plain(option.label).includes(key) || option.aliases?.some(alias => alias.startsWith(key)));
    mode = 'insert';
    index = 0;
    menu.hidden = false;
    draw();
    place(anchor);
  }
  const isEmptyParagraph = target => target.node.type.name === 'paragraph' && target.node.content.size === 0;
  const insertionPoint = target => isEmptyParagraph(target) ? target.pos + 1 : target.pos + target.node.nodeSize;
  function prepareParagraph(target) {
    if (isEmptyParagraph(target)) editor.commands.setTextSelection(insertionPoint(target));
    else editor.commands.insertContentAt(insertionPoint(target), {type: 'paragraph'});
  }
  function choose(i){const option=options[i];if(!option||option.disabled)return;const range=slash;
    const target = insertionBlock && nodes().find(block => block.id === insertionBlock);
    if (option.formatting) {
      if (range) editor.commands.deleteRange(range);
      close();
      openFormatting(menuAnchor);
      return;
    }
    if (option.deferred) {
      if (range) suppressed = range.from + ':' + editor.state.doc.textBetween(range.from, range.to);
      close();
      option.deferred(range || (target ? {at: insertionPoint(target)} : null));
      return;
    }
    const isViews=mode==='views';if(range)editor.chain().focus().deleteRange({from:range.from,to:range.to}).run();slash=null;
    if(option.submenu){option.apply();return;}
    if (target) prepareParagraph(target);
    close();const chain=editor.chain().focus();option.apply(chain);if(isViews)editor.commands.focus();
  }
  function changeBlock(action){const all=nodes(),target=all.find(n=>n.id===activeId),i=all.indexOf(target);if(!target)return;const tr=editor.state.tr;
    if(action==='delete')tr.delete(target.pos,target.pos+target.node.nodeSize);
    if(action==='duplicate'){const clone=target.node.toJSON();function clear(node){if(node.attrs)delete node.attrs.blockId;node.content?.forEach(clear);}clear(clone);tr.insert(target.pos+target.node.nodeSize,editor.schema.nodeFromJSON(identifyBlocks(clone)));}
    if(action==='up'||action==='down'){const next=all[i+(action==='up'?-1:1)];if(!next)return;const pos=action==='up'?next.pos:next.pos+next.node.nodeSize-target.node.nodeSize;tr.delete(target.pos,target.pos+target.node.nodeSize).insert(pos,target.node);}
    close();if(tr.docChanged)editor.view.dispatch(tr.scrollIntoView());editor.commands.focus();
  }
  function blockMenu(){const all=nodes(),i=all.findIndex(n=>n.id===activeId);mode='actions';options=[{label:'Mover para cima',disabled:i<=0,apply:()=>changeBlock('up')},{label:'Mover para baixo',disabled:i<0||i===all.length-1,apply:()=>changeBlock('down')},{label:'Duplicar bloco',apply:()=>changeBlock('duplicate')},{label:'Excluir bloco',apply:()=>changeBlock('delete')}];index=Math.max(0,options.findIndex(option=>!option.disabled));menu.hidden=false;draw();place(handle.getBoundingClientRect());}
  function locate(target){let el=target?.nodeType===1?target:target?.parentElement;while(el&&el.parentElement!==editor.view.dom)el=el.parentElement;return el?.parentElement===editor.view.dom?el:null;}
  function showFor(el, id = el?.dataset.blockId, caretTop) {
    if (!id || !el || !editor.isEditable) return;
    activeId = id;
    const bounds = container.getBoundingClientRect();
    let top = el.getBoundingClientRect().top;
    if (caretTop !== undefined && narrowWorkspace?.matches) {
      const viewport = visibleBounds();
      top = Math.max(viewport.top, Math.min(caretTop, viewport.bottom - gutter.offsetHeight));
    }
    gutter.style.top = Math.max(0, top - bounds.top) + 'px';
  }
  const hover=e=>{if(pointer||e.sourceCapabilities?.firesTouchEvents)return;const el=locate(e.target);if(el)showFor(el);};
  function trackSlash(){if(dead||!editor.isEditable)return;const {$from,empty}=editor.state.selection,parent=$from.parent,match=empty&&parent.type.name==='paragraph'&&parent.textContent.match(/^\/([^\n/]*)$/);const key=match?$from.start()+':'+parent.textContent:'';
    if(match&&key!==suppressed){slash={from:$from.start(),to:$from.end()};openInsert(editor.view.coordsAtPos($from.pos),match[1]);}
    else if(mode==='insert'&&slash)close();if(!match)suppressed='';
  }
  function showAtCaret() {
    if (!blockFirst || pointer || !editor.isEditable) return;
    const block = caretBlock();
    if (!block) return;
    const caret = narrowWorkspace?.matches ? editor.view.coordsAtPos(editor.state.selection.from) : null;
    showFor(editor.view.nodeDOM(block.pos), block.id, caret?.top);
  }
  function selectionChanged() {
    showAtCaret();
    trackSlash();
  }
  function selectFromTouch(event) {
    if (narrowWorkspace?.matches && (event.pointerType === 'touch' || event.sourceCapabilities?.firesTouchEvents)) showAtCaret();
  }
  const originalKey = editor.options.editorProps.handleKeyDown;
  editor.setOptions({editorProps: {...editor.options.editorProps, handleKeyDown: (view, event) => {
    if (!menu.hidden && !event.isComposing) {
      if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
        event.preventDefault();
        const selectable = options.flatMap((option, i) => option.disabled ? [] : [i]);
        const position = selectable.indexOf(index);
        const next = event.key === 'Home' ? selectable[0] : event.key === 'End' ? selectable.at(-1)
          : selectable[(position + (event.key === 'ArrowDown' ? 1 : -1) + selectable.length) % selectable.length];
        if (next !== undefined) index = next;
        draw();
        menu.querySelector('[aria-selected="true"]')?.scrollIntoView?.({block: 'nearest'});
        return true;
      }
      if (event.key === 'Enter') {
        event.preventDefault();
        choose(index);
        return true;
      }
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        suppressed = slash ? slash.from + ':' + view.state.selection.$from.parent.textContent : '';
        const button = opener;
        close();
        button?.focus({preventScroll: true});
        return true;
      }
      if (event.key === 'Tab') close();
    }
    return originalKey?.(view, event) || false;
  }}});
  const outside=e=>{if(!container.contains(e.target))close();};
  const escape=e=>{if(e.key==='Escape'&&!menu.hidden){e.preventDefault();e.stopPropagation();close();editor.commands.focus();}};
  function moveTo(id,el){const all=nodes(),from=all.find(n=>n.id===id),to=all.find(n=>n.id===el?.dataset.blockId);if(!from||!to||from===to)return;const tr=editor.state.tr.delete(from.pos,from.pos+from.node.nodeSize),at=to.pos>from.pos?to.pos-from.node.nodeSize:to.pos;tr.insert(at,from.node);editor.view.dispatch(tr.scrollIntoView());}
  const pointerDown=e=>{if(!editor.isEditable||e.button!==0)return;e.preventDefault();pointer={id:activeId,x:e.clientX,y:e.clientY,pointerId:e.pointerId,moving:false};handle.setPointerCapture?.(e.pointerId);};
  const pointerMove=e=>{if(!pointer||pointer.pointerId!==e.pointerId)return;if(Math.hypot(e.clientX-pointer.x,e.clientY-pointer.y)>5)pointer.moving=true;if(pointer.moving){e.preventDefault();gutter.classList.add('is-dragging');}};
  const pointerUp=e=>{if(!pointer||pointer.pointerId!==e.pointerId)return;const pending=pointer;pointer=null;gutter.classList.remove('is-dragging');if(pending.moving){dragged=true;e.preventDefault();moveTo(pending.id,locate(doc.elementFromPoint(e.clientX,e.clientY)));}handle.releasePointerCapture?.(e.pointerId);};
  const pointerCancel=()=>{pointer=null;gutter.classList.remove('is-dragging');};
  function setOpener(button) {
    opener = button;
    button.setAttribute('aria-expanded', 'true');
  }
  plus.addEventListener('mousedown', event => event.preventDefault());
  plus.addEventListener('click', event => {
    if (!editor.isEditable) return;
    const target = event.detail === 0 ? caretBlock() || selected() : selected() || caretBlock();
    close();
    if (target && !blockFirst) prepareParagraph(target);
    if (target && blockFirst) insertionBlock = target.id;
    editor.commands.focus(null, {scrollIntoView: false});
    openInsert(plus.getBoundingClientRect());
    setOpener(plus);
  });
  handle.addEventListener('click', event => {
    if (dragged) {dragged = false;event.preventDefault();return;}
    if (!editor.isEditable) return;
    if (event.detail === 0) activeId = caretBlock()?.id || activeId;
    close();
    editor.commands.focus(null, {scrollIntoView: false});
    blockMenu();
    setOpener(handle);
  });
  if (blockFirst) editor.view.dom.addEventListener('click', selectFromTouch);
  handle.addEventListener('pointerdown',pointerDown);doc.addEventListener('pointermove',pointerMove,{passive:false});doc.addEventListener('pointerup',pointerUp);doc.addEventListener('pointercancel',pointerCancel);container.addEventListener('mousemove',hover);container.addEventListener('keydown',escape);doc.addEventListener('pointerdown',outside);editor.on('update',trackSlash);editor.on('selectionUpdate',selectionChanged);
  gutter.hidden=!editor.isEditable;
  if (blockFirst) activeId = caretBlock()?.id ?? null;
  return {refresh(){gutter.hidden=!editor.isEditable;if(editor.isEditable)showAtCaret();else close();},destroy(){dead=true;editor.off('update',trackSlash);editor.off('selectionUpdate',selectionChanged);editor.view.dom.removeEventListener('click',selectFromTouch);doc.removeEventListener('pointerdown',outside);container.removeEventListener('mousemove',hover);doc.removeEventListener('pointermove',pointerMove);doc.removeEventListener('pointerup',pointerUp);doc.removeEventListener('pointercancel',pointerCancel);pointerCancel();container.removeEventListener('keydown',escape);gutter.remove();menu.remove();}};
}
