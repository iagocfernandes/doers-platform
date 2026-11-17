/** The caller supplies the current field model and persists accepted values. */
export function mountWorkPropertyPicker(host, {getModel, onError = () => {}}) {
  const doc = host.ownerDocument, win = doc.defaultView;
  let state = null, destroyed = false;
  const el = (tag, className, text) => { const node = doc.createElement(tag); if (className) node.className = className; if (text !== undefined) node.textContent = text; return node; };
  function position() {
    if (!state) return;
    const {anchor, popup} = state;
    if (!anchor.isConnected || !host.contains(anchor)) { if (!state.busy || !host.isConnected) close(false); return; }
    const rect = anchor.getBoundingClientRect(), margin = 8;
    popup.style.maxWidth = `${Math.max(0, win.innerWidth - margin * 2)}px`;
    popup.style.maxHeight = `${Math.max(0, win.innerHeight - margin * 2)}px`;
    const box = popup.getBoundingClientRect();
    const left = Math.max(margin, Math.min(rect.left, win.innerWidth - box.width - margin));
    const below = rect.bottom + 6, above = rect.top - box.height - 6;
    const top = below + box.height <= win.innerHeight - margin ? below : Math.max(margin, above);
    popup.style.left = `${left}px`; popup.style.top = `${top}px`;
  }
  function close(restoreFocus = true) {
    if (!state) return;
    const old = state; state = null; old.popup.remove();
    if (old.expanded === null) old.anchor.removeAttribute('aria-expanded'); else old.anchor.setAttribute('aria-expanded', old.expanded);
    if (restoreFocus) {
      const replacement = old.anchor.isConnected && host.contains(old.anchor) ? old.anchor : [...host.querySelectorAll('[data-property-field]')].find(node =>
        node.dataset.propertyField === old.anchor.dataset.propertyField &&
        node.dataset.propertyTask === old.anchor.dataset.propertyTask &&
        node.dataset.propertyDraft === old.anchor.dataset.propertyDraft);
      replacement?.focus();
    }
  }
  async function commit(value) {
    const current = state;
    if (!current || current.busy) return;
    current.busy = true; current.error.textContent = ''; current.popup.setAttribute('aria-busy','true');
    current.popup.querySelectorAll('button,input').forEach(input => {input.disabled = true;});
    try {
      await current.model.commit(value);
      if (state === current) close();
    } catch (error) {
      onError(error);
      if (state === current) {
        current.error.textContent = error?.message || 'Não foi possível salvar. Tente novamente.';
        current.popup.removeAttribute('aria-busy');
        current.popup.querySelectorAll('button,input').forEach(input => {input.disabled = false;});
        current.busy = false;
        if (!current.anchor.isConnected || !host.contains(current.anchor)) close();
      }
    }
  }
  function open(anchor) {
    const model = getModel(anchor);
    if (!model || typeof model.commit !== 'function' || !['select','multi_select','text','number','checkbox'].includes(model.type)) return;
    close(false);
    const popup = el('div','wk-property-picker'); popup.dataset.workPropertyPopup = ''; popup.setAttribute('role','dialog'); popup.setAttribute('aria-label',model.label || 'Editar propriedade');
    const current = {anchor, model, popup, expanded:anchor.getAttribute('aria-expanded'), busy:false}; state = current;
    anchor.setAttribute('aria-expanded','true');
    const heading = el('div','wk-property-picker__heading',model.label || 'Editar propriedade'); popup.append(heading);
    current.error = el('p','wk-property-picker__error'); current.error.setAttribute('role','alert');
    const actions = () => {
      const footer = el('div','wk-property-picker__actions');
      const cancel = el('button','wk-property-picker__cancel','Cancelar'); cancel.type='button'; cancel.addEventListener('click',()=>close());
      const apply = el('button','wk-property-picker__apply','Aplicar'); apply.type='button';
      footer.append(cancel,apply); return {footer,apply};
    };
    if (model.type === 'select' || model.type === 'multi_select') {
      const multi = model.type === 'multi_select', selected = new Set(Array.isArray(model.value) ? model.value : []);
      const search = el('input','wk-property-picker__search'); search.type='search'; search.placeholder='Buscar opções'; search.setAttribute('aria-label','Buscar opções');
      const list = el('div','wk-property-picker__options'); list.setAttribute('role','listbox'); if(multi) list.setAttribute('aria-multiselectable','true');
      const empty = el('p','wk-property-picker__empty','Nenhuma opção encontrada.');
      const options = Array.isArray(model.options) ? model.options : [];
      function render() {
        list.replaceChildren(); const query = search.value.trim().toLocaleLowerCase(); let count=0, lastGroup;
        for (const option of options) {
          if (![option.label,option.detail,option.group].some(value => String(value ?? '').toLocaleLowerCase().includes(query))) continue;
          if (option.group && option.group !== lastGroup) { list.append(el('div','wk-property-picker__group',option.group)); lastGroup=option.group; }
          const button = el('button','wk-property-picker__option'); button.type='button'; button.setAttribute('role','option');
          const isSelected = multi ? selected.has(option.value) : model.value === option.value;
          button.setAttribute('aria-selected',String(isSelected));
          const label=el('span','wk-property-picker__option-label',String(option.label ?? option.value ?? '')); button.append(label);
          if (option.detail) button.append(el('span','wk-property-picker__detail',String(option.detail)));
          if (isSelected) button.append(el('span','wk-property-picker__check','✓'));
          button.addEventListener('click',()=>{ if (multi) { selected.has(option.value) ? selected.delete(option.value) : selected.add(option.value); render(); search.focus(); } else void commit(option.value); });
          list.append(button); count++;
        }
        empty.hidden = count > 0;
      }
      search.addEventListener('input',render);
      search.addEventListener('keydown',event=>{ if (event.key === 'ArrowDown') {event.preventDefault(); list.querySelector('[role="option"]')?.focus();} else if (event.key === 'Enter') {event.preventDefault(); list.querySelector('[role="option"]')?.click();} });
      list.addEventListener('keydown',event=>{
        const buttons=[...list.querySelectorAll('[role="option"]')], index=buttons.indexOf(doc.activeElement);
        if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {event.preventDefault(); const next=index+(event.key==='ArrowDown'?1:-1); if (next < 0) search.focus(); else buttons[Math.min(next,buttons.length-1)]?.focus();}
      });
      popup.append(search,list,empty,current.error);
      if (multi) {const {footer,apply}=actions(); apply.addEventListener('click',()=>void commit([...selected])); popup.append(footer);}
      render(); current.initialFocus=search;
    } else if (model.type === 'checkbox') {
      const options=el('div','wk-property-picker__options');
      for (const [value,label] of [[true,'Sim'],[false,'Não']]) {
        const button=el('button','wk-property-picker__option',label); button.type='button'; button.setAttribute('aria-pressed',String(Boolean(model.value)===value));
        button.addEventListener('click',()=>void commit(value)); options.append(button);
      }
      popup.append(options,current.error); current.initialFocus=options.querySelector('button');
    } else {
      const input=el('input','wk-property-picker__input'); input.type=model.type; if (model.type === 'number') input.step='any'; input.value=model.value ?? ''; input.setAttribute('aria-label',model.label || 'Valor');
      const {footer,apply}=actions();
      const applyValue=()=>{if(model.type==='number' && input.value!=='' && !input.validity.valid) {input.reportValidity();return;} void commit(model.type==='number' && input.value!=='' ? Number(input.value) : input.value);};
      apply.addEventListener('click',applyValue); input.addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();applyValue();}});
      popup.append(input,current.error,footer); current.initialFocus=input;
    }
    (anchor.closest('dialog.wk-overlay[open]')||host).append(popup); position(); current.initialFocus?.focus();
  }
  function click(event) {
    const anchor=event.target.closest?.('[data-property-field]');
    if (anchor && host.contains(anchor)) {event.preventDefault(); event.stopPropagation(); if(state?.anchor===anchor) close(); else open(anchor); return;}
    if (state && !event.composedPath().includes(state.popup)) close(false);
  }
  function keydown(event) {
    if (!state) return;
    if (event.key==='Escape') {event.preventDefault(); event.stopImmediatePropagation(); close(); return;}
    if (event.key==='Tab' && state.popup.contains(event.target)) {
      const focusable=[...state.popup.querySelectorAll('button:not(:disabled),input:not(:disabled),[tabindex="0"]')];
      if (!focusable.length) {event.preventDefault();return;}
      const index=focusable.indexOf(doc.activeElement);
      if (event.shiftKey && index<=0) {event.preventDefault();focusable.at(-1).focus();}
      else if (!event.shiftKey && index===focusable.length-1) {event.preventDefault();focusable[0].focus();}
    }
  }
  const Observer = doc.defaultView?.MutationObserver || globalThis.MutationObserver;
  const observer = Observer && new Observer(()=>{if(state && (!host.isConnected || (!state.busy && (!state.anchor.isConnected || !host.contains(state.anchor))))) close(false);});
  observer?.observe(doc.documentElement,{subtree:true,childList:true});
  host.addEventListener('click',click); doc.addEventListener('click',clickOutside,true); doc.addEventListener('keydown',keydown,true);
  win.addEventListener('resize',position); doc.addEventListener('scroll',position,true);
  function clickOutside(event) {if(state && !host.contains(event.target)) close(false);}
  return {close:()=>close(), isOpen:()=>Boolean(state), destroy(){if(destroyed)return; destroyed=true;close(false);observer?.disconnect();host.removeEventListener('click',click);doc.removeEventListener('click',clickOutside,true);doc.removeEventListener('keydown',keydown,true);win.removeEventListener('resize',position);doc.removeEventListener('scroll',position,true);}};
}
