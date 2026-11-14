const $ = selector => document.querySelector(selector);
const board = $('#board');
const canvas = $('#canvas');
const storageKey = 'doers-ui-review-v1';
const FRAME_WIDTH = 1080, FRAME_HEIGHT = 1030, GAP = 70;
const esc = value => String(value).replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const sampleButton = (label, variant = '') => `<button class="sample-btn ${variant}" disabled title="Exemplo visual da proposta">${label}</button>`;
const pill = (label, variant = 'neutral') => `<span class="pill ${variant}">${label}</span>`;
const areas = ['Visão geral','Rotinas','Processos','Memória','Conexões','Escritório'];
function shell(active, content) {
  return `<div class="mock-side"><div class="mini-brand">doers</div><div class="mock-agent"><span class="avatar">S</span><strong>Steve</strong></div><nav aria-label="Exemplo visual de navegação">${areas.map(label => `<span class="${label === active ? 'active' : ''}">${label}</span>`).join('')}</nav></div><div class="mock-main"><div class="mini-top"><strong>Doers / Steve</strong><span class="last-sync">Fonte e momento da consulta sempre visíveis</span></div>${content}</div>`;
}
const frames = [
  {
    id:'overview', title:'Visão geral', priority:'P2', summary:'A próxima ação vem antes do inventário.',
    issue:'O cabeçalho de identidade, o título da área e três cartões de contagem empurram o que precisa de atenção para baixo. O estado observado ocupa outro bloco extenso.',
    evidence:'Evidência: live.js · renderOverview; styles.css · agent-heading, stat-grid e main.',
    direction:'Compactar identidade e contadores. Dar o primeiro plano às pendências e separar sinal do agendador de execução ou entrega confirmada.',
    why:'Menos esforço para descobrir onde agir; a identidade Steve continua como referência estável.',
    checks:['A primeira tela mostra o que precisa de ação.','Contagens levam às listas filtradas correspondentes.','Sinal observado nunca é apresentado como saúde completa.'],
    mock:shell('Visão geral',`<div class="mock-heading"><div style="flex:1"><h3>Seu próximo passo, à vista.</h3><p>Steve · Assistente da operação</p></div>${sampleButton('Atualizar')}</div><div class="compact-stats"><div><strong>—</strong><span>Habilitadas</span></div><div><strong>—</strong><span>Pausadas</span></div><div><strong>—</strong><span>Precisam de atenção</span></div></div><div class="work-heading"><h4>Precisa de você</h4><span class="text-action">Ver rotinas</span></div><div class="task-row"><div class="task-copy"><strong>Resumo de prioridades</strong><p>Última tentativa bloqueada pela configuração.</p></div>${pill('Revisar configuração','warn')}${sampleButton('Ver motivo','primary')}</div><div class="task-row"><div class="task-copy"><strong>Revisão da semana</strong><p>Agendamento pausado. Sem próximo disparo.</p></div>${pill('Pausada')}${sampleButton('Ver rotina')}</div><div class="signal"><i></i><span><strong>Sinal do agendador</strong> · exibir o horário observado, sem inferir execução ou entrega.</span></div><p class="micro-note">Contadores sem valores neste desenho. A versão final usa apenas o snapshot autorizado da empresa selecionada.</p>`)
  },
  {
    id:'routines', title:'Rotinas', priority:'P1', summary:'Habilitação e resultado são informações diferentes.',
    issue:'“Ativa” e “Atenção” aparecem juntas sem explicar se a rotina está habilitada ou executando. Pausar e editar só surgem depois de expandir a rotina.',
    evidence:'Evidência: live.js · routineBadge e renderList; captura local steve-controls-online.png.',
    direction:'Usar uma linha por rotina, com colunas distintas para agendamento e última tentativa. Expor pausar e editar; reservar a expansão para histórico e detalhes.',
    why:'A pessoa entende o problema e encontra a ação sem abrir cada item. Habilitada não vira sinônimo de execução bem-sucedida.',
    checks:['Pausar e editar são descobertos sem expandir.','Habilitação e última tentativa usam colunas e nomes distintos.','Alterações só recebem sucesso após confirmação da fonte.'],
    mock:shell('Rotinas',`<div class="mock-heading"><h3>Rotinas</h3>${pill('Exemplos de estados')}</div><div class="search-sample"><span>Buscar rotina…</span><span>Todas as habilitações · Todos os resultados</span></div><div class="table-scroll"><table class="mock-table"><thead><tr><th>Rotina / horário</th><th>Agendamento</th><th>Última tentativa</th><th>Ações</th></tr></thead><tbody><tr><td><strong>Resumo de prioridades</strong><small>Dias úteis · 09:00</small></td><td>${pill('Habilitada','good')}</td><td>${pill('Configuração bloqueada','warn')}<small>Ver causa e orientação</small></td><td><div class="row-actions">${sampleButton('Pausar')}${sampleButton('Editar')}</div></td></tr><tr><td><strong>Revisão da semana</strong><small>Sextas · 16:00</small></td><td>${pill('Pausada')}</td><td>${pill('Sem registro')}<small>Não implica erro</small></td><td><div class="row-actions">${sampleButton('Ativar','primary')}${sampleButton('Editar')}</div></td></tr><tr><td><strong>Organizar notas</strong><small>Segundas · 10:00</small></td><td>${pill('Habilitada','good')}</td><td>${pill('Concluída','good')}<small>Entrega verificada à parte</small></td><td><div class="row-actions">${sampleButton('Pausar')}${sampleButton('Editar')}</div></td></tr></tbody></table></div><p class="micro-note">Horários de exemplo · America/Sao_Paulo. Pausar impede novos disparos; não cancela uma execução iniciada. Execução manual não oferecida.</p>`)
  },
  {
    id:'processes', title:'Processos', priority:'P1', summary:'Explicar a capacidade antes de mostrar as instruções.',
    issue:'O catálogo usa nomes técnicos em inglês. A leitura já tem seções, mas o processo abre com descrição técnica e segue em uma página longa sem índice interno.',
    evidence:'Evidência: live.js · renderProcessList; captura local steve-process-readable-online.png.',
    direction:'Exibir título compreensível e propósito. Manter o identificador original como metadado. Oferecer índice, etapas e condições de uso sem reescrever regras de execução.',
    why:'A pessoa encontra o que o agente sabe fazer e entende o procedimento. Nome amigável é apresentação, não tradução automática de instruções sensíveis.',
    checks:['O título e o propósito fazem sentido em português.','O identificador original permanece consultável.','Índice e etapas preservam as restrições do processo.'],
    mock:shell('Processos',`<div class="mock-heading"><h3>Processos</h3>${pill('Somente consulta')}</div><div class="search-sample"><span>Buscar pelo que você precisa fazer…</span><span>Operação</span></div><div class="process-layout"><div class="process-index"><h4>O que o Steve sabe fazer</h4><span class="active">Revisar uma reunião</span><span>Organizar prioridades</span><span>Preparar um resumo</span></div><article class="process-doc"><h4>Revisar uma reunião</h4><p>Transformar notas em decisões e próximos passos para revisão humana.</p><p class="micro-note">Identificador de exemplo: meeting-review<br>Disponível para consulta · execução não confirmada</p><div class="doc-toc"><span>Propósito</span><span>Etapas</span><span>Limites</span></div><ol><li><strong>Organizar o contexto</strong>Separar assunto, participantes e decisões.</li><li><strong>Preparar os próximos passos</strong>Identificar responsável e prazo quando informados.</li><li><strong>Apresentar para revisão</strong>Respeitar as aprovações definidas no processo original.</li></ol><p class="micro-note">Exemplo de estrutura editorial. As instruções reais continuam vinculadas à fonte autorizada.</p></article></div>`)
  },
  {
    id:'memory', title:'Memória', priority:'P2', summary:'Saber de onde veio, o que mudou e quando passa a valer.',
    issue:'Título e corpo podem repetir a mesma informação da fonte. A orientação sobre novas sessões existe, mas fica distante do contexto e do resultado da edição.',
    evidence:'Evidência: live.js · renderMemory e editMemory; título, entry.text e confirmação pós-consulta.',
    direction:'Usar um título curto, conteúdo sem repetição e origem legível. Colocar o efeito da alteração junto ao editor; confirmar somente após reler a fonte.',
    why:'A pessoa corrige o contexto do agente com confiança e entende por que uma conversa já iniciada pode manter a informação anterior.',
    checks:['Origem e contexto aparecem sem expor caminhos privados.','Edição informa o efeito em novas sessões.','Conflitos preservam o rascunho e pedem nova consulta.'],
    mock:shell('Memória',`<div class="mock-heading"><h3>Memória</h3>${pill('Itens existentes')}</div><div class="memory-layout"><div class="memory-index"><strong>Informações guardadas</strong><span class="active">Preferências de resposta</span><span>Contexto de trabalho</span><span>Horário de referência</span></div><article class="memory-content"><h4>Preferências de resposta</h4><div class="provenance"><span>Origem: perfil do usuário</span><span>Revisão confirmada na fonte</span></div><div class="sample-field">Apresentar primeiro a próxima ação e manter as respostas objetivas.</div><div class="sample-save"><span class="micro-note">Vale para novas sessões.<br>Conversas iniciadas mantêm o contexto anterior.</span>${sampleButton('Salvar alteração','primary')}</div><div class="success-line"><strong>Exemplo de confirmação</strong><br>Alteração relida e confirmada na fonte. Nenhuma edição foi feita nesta prancheta.</div><p class="micro-note">Em conflito: manter o rascunho local e oferecer “Consultar versão atual”. Inclusão e remoção continuam fora deste escopo.</p></article></div>`)
  },
  {
    id:'connections', title:'Conexões', priority:'P1', summary:'Estado observado, evidência e próximo passo no mesmo lugar.',
    issue:'A tela informa estados e limites com honestidade, mas os cartões de consulta deixam a pessoa sem uma orientação contextual ao encontrar uma conexão não verificada.',
    evidence:'Evidência: live.js · renderConnections; estados e detalhes do runtime, sem gestão de credenciais.',
    direction:'Mostrar evidência e recência por componente. Orientar a recuperação e explicar ações indisponíveis. Nunca oferecer reconexão ou configuração sem suporte real.',
    why:'“Configurado”, “sinal observado” e “entrega confirmada” não são equivalentes. Um estado só ajuda quando permite entender o que fazer a seguir.',
    checks:['Estado indica componente, evidência e recência.','Botões indisponíveis têm explicação ao lado.','Consulta sem evidência recente não fica verde.'],
    mock:shell('Conexões',`<div class="mock-heading"><h3>Conexões</h3>${sampleButton('Atualizar sinais')}</div><div class="connection-row"><div><strong>Canal de mensagens</strong><p>Sinal disponível, entrega ainda não confirmada.<br>Exibir o horário real da observação.</p></div><div>${pill('Sinal observado','good')}</div><div class="connection-action">${sampleButton('Gerenciar canal','unavailable')}<small>Gestão ainda indisponível nesta tela.</small></div></div><div class="connection-row"><div><strong>Provedor do agente</strong><p>Sem confirmação recente.<br>Configuração cadastrada não prova disponibilidade.</p></div><div>${pill('Não verificado','warn')}</div><div class="connection-action">${sampleButton('Configurar','unavailable')}<small>Requer suporte operacional autorizado.</small></div></div><div class="connection-row"><div><strong>Agendador</strong><p>Mostrar o sinal e seu horário de origem.<br>Não comprova execução das rotinas.</p></div><div>${pill('Aguardando consulta')}</div><div class="connection-action">${sampleButton('Consultar','unavailable')}<small>Exemplo visual, sem consultar o agente.</small></div></div><p class="micro-note">Estado ausente ou antigo fica explicitamente não verificado. Nenhuma chave, número de telefone ou configuração privada é mostrada.</p>`)
  },
  {
    id:'office', title:'Escritório', priority:'P0', summary:'O espaço visual precisa apontar para uma operação verificável.',
    issue:'Na base anterior, a entrada “Escritório” levava à demonstração separada. Essa lacuna motivou a integração real entregue nesta revisão; movimento visual continua sem comprovar execução ou entrega.',
    evidence:'Base anterior: demo.html#office e escritório-demo.jpg. Agora: conversa, tarefa, negação de aprovação, reunião com consolidação e interrupção validadas na interface real.',
    direction:'O escritório real já reúne conversa, tarefas, reuniões com 2–4 participantes e consolidação pelo Steve, histórico, interrupção e aprovações nativas. Aqui o desenho permanece ilustrativo; o aceite distingue o que foi implementado do que foi validado ao vivo.',
    why:'P0 de origem tratado pela integração real. Conversa, tarefa, reunião e interrupção validadas na interface real; saída parcial preservada ao interromper. 71 testes Linux passaram.',
    checks:['Conversa, tarefa e reunião operam com o mesmo acesso do painel.','Aprovação, interrupção e histórico refletem confirmação do motor.','Movimento não cria tarefas, presença ou mensagens fictícias.'],
    mock:shell('Escritório',`<div class="mock-heading"><h3>Escritório</h3>${pill('Integração real entregue')}</div><p class="micro-note" style="margin:0 0 12px">Conversa, tarefa, reunião e interrupção validadas no painel real. Ao interromper, a saída parcial foi preservada. Aqui as ações são desenhos e não executam solicitações.</p><div class="office-layout"><div><div class="office-plan" aria-label="Diagrama ilustrativo do escritório com a mesa do Steve"><strong>ESPAÇO DE TRABALHO</strong><div class="desk"><span class="monitor"></span><span class="avatar">S</span><small>Steve · selecionar para conversar</small></div><div class="desk empty"><span class="monitor"></span></div><div class="desk empty"><span class="monitor"></span></div><div class="desk empty"><span class="monitor"></span></div></div><div class="office-key"><span>Posição é visual · estado vem do motor</span></div><section class="room-proposal"><h4>Sala de reunião</h4><p>Participantes e objetivo antes de abrir a sessão.</p><div><span class="pill neutral">Steve</span>${sampleButton('Abrir reunião')}</div></section></div><div class="office-feed"><div class="chat-header"><span class="avatar">S</span><div><h4>Steve</h4><p>Conversa vinculada ao agente selecionado</p></div></div><div class="chat-empty">Seu pedido entra na sessão real do agente. Respostas e andamento precisam vir do motor.</div><div class="chat-compose-sample"><span>Escreva uma solicitação…</span>${sampleButton('Enviar','primary')}</div><div class="office-actions">${sampleButton('Nova tarefa')}${sampleButton('Interromper')}</div><div class="activity-proposal"><h4>Tarefas e histórico</h4><p>Mostrar solicitação, estado, horário e resultado confirmado.</p><div class="task-states">${pill('Na fila')}${pill('Em execução','good')}${pill('Precisa aprovar','warn')}</div><div class="approval-sample"><span>Uma ação pede sua decisão</span>${sampleButton('Revisar aprovação')}</div></div></div></div><p class="micro-note">Caminho: painel autenticado → API privada → motor do agente → confirmação e histórico. Sem resposta fictícia, sucesso antecipado ou interrupção presumida.</p><div class="future-strip"><strong>Depois · propostas</strong><span>Mais salas e equipamentos · Kanban e integrações · onboarding de provedores e WhatsApp</span></div>`)
  }
];

let persisted = {}, storageAvailable = true;
try { persisted = JSON.parse(localStorage.getItem(storageKey) || '{}'); if (!persisted || typeof persisted !== 'object' || Array.isArray(persisted)) persisted = {}; } catch { storageAvailable = false; }
const positions = Object.fromEntries(frames.map((frame, index) => [frame.id, {x:(index % 3)*(FRAME_WIDTH+GAP), y:Math.floor(index/3)*(FRAME_HEIGHT+GAP)}]));
for (const frame of frames) {
  const saved = persisted.positions?.[frame.id];
  if (Number.isFinite(saved?.x) && Number.isFinite(saved?.y) && Math.abs(saved.x)<10000 && Math.abs(saved.y)<10000) positions[frame.id] = saved;
}
let review = {checks:{}, comments:{}, ...persisted, positions};
if (!review.checks || typeof review.checks !== 'object') review.checks = {};
if (!review.comments || typeof review.comments !== 'object') review.comments = {};
let selected = 'overview', view = {x:32, y:30, zoom:.75}, listMode = matchMedia('(max-width:760px)').matches;
const announce = message => { $('#announcement').textContent = message; };
function save() {
  try { localStorage.setItem(storageKey, JSON.stringify(review)); storageAvailable = true; $('#save-status').textContent = 'Salvo neste navegador'; }
  catch { storageAvailable = false; $('#save-status').textContent = 'Armazenamento indisponível · exporte suas notas'; }
}
function updateProgress() {
  const total = frames.reduce((sum, frame) => sum + frame.checks.length, 0);
  const done = frames.reduce((sum, frame) => sum + frame.checks.filter((_, index) => review.checks[`${frame.id}-${index}`] === true).length, 0);
  $('#progress').textContent = `${done} de ${total}`;
  $('#progress-bar').style.width = `${done / total * 100}%`;
}
function render() {
  $('#frame-nav').innerHTML = frames.map(frame => `<button class="frame-link" data-focus="${frame.id}" aria-current="${frame.id===selected}"><span class="nav-square" aria-hidden="true"></span>${frame.title}<span class="priority ${frame.priority.toLowerCase()}">${frame.priority}</span></button>`).join('');
  canvas.innerHTML = frames.map(frame => `<article id="frame-${frame.id}" class="review-frame ${frame.id===selected?'selected':''}" style="left:${positions[frame.id].x}px;top:${positions[frame.id].y}px" aria-labelledby="title-${frame.id}"><header class="frame-heading" data-drag="${frame.id}"><svg class="drag-mark" viewBox="0 0 16 20" aria-hidden="true" fill="currentColor"><circle cx="5" cy="5" r="1.2"/><circle cx="11" cy="5" r="1.2"/><circle cx="5" cy="10" r="1.2"/><circle cx="11" cy="10" r="1.2"/><circle cx="5" cy="15" r="1.2"/><circle cx="11" cy="15" r="1.2"/></svg><h2 id="title-${frame.id}">${frame.title}</h2><span class="priority ${frame.priority.toLowerCase()}">${frame.priority}</span><button class="button" data-focus="${frame.id}" aria-label="Focar proposta de ${frame.title}">Focar área</button></header><div class="frame-body"><div class="finding"><div><h3>O que melhorar</h3><p>${frame.issue}</p><p class="evidence">${frame.evidence}</p></div><div><h3>${frame.summary}</h3><p>${frame.direction}</p></div></div><div class="proposal"><div class="proposal-caption"><strong>Proposta de interface</strong><span>Conteúdo ilustrativo · sem dados ao vivo</span></div><div class="mockup">${frame.mock}</div></div><div class="review-checks"><div class="acceptance"><h3>Critérios para aprovar</h3>${frame.checks.map((check, index) => `<label class="check-row"><input type="checkbox" data-check="${frame.id}-${index}" ${review.checks[`${frame.id}-${index}`]===true?'checked':''}><span>${check}</span></label>`).join('')}</div><div class="comment-area"><label class="comment-label" for="comment-${frame.id}">Sua decisão ou comentário</label><textarea id="comment-${frame.id}" data-comment="${frame.id}" maxlength="4000" placeholder="O que aprovar, mudar ou priorizar?">${esc(typeof review.comments[frame.id]==='string'?review.comments[frame.id]:'')}</textarea><small>Salvo só neste navegador. Não inclua informações de clientes.</small></div></div></div><footer><span>${frame.why}</span></footer></article>`).join('');
  document.querySelectorAll('[data-focus]').forEach(button => button.addEventListener('click', () => focusFrame(button.dataset.focus, true)));
  document.querySelectorAll('[data-check]').forEach(input => input.addEventListener('change', () => {review.checks[input.dataset.check] = input.checked; updateProgress(); save();}));
  document.querySelectorAll('[data-comment]').forEach(input => input.addEventListener('input', () => {review.comments[input.dataset.comment] = input.value; save();}));
  updateProgress();
}
function applyView() {
  canvas.style.transform = `translate(${view.x}px,${view.y}px) scale(${view.zoom})`;
  $('#zoom-level').textContent = `${Math.round(view.zoom*100)}%`;
  $('#zoom-in').disabled = view.zoom >= 1.6;
  $('#zoom-out').disabled = view.zoom <= .08;
}
function select(id) {
  selected = id;
  document.querySelectorAll('.review-frame').forEach(frame => frame.classList.toggle('selected', frame.id === `frame-${id}`));
  document.querySelectorAll('.frame-link').forEach(button => button.setAttribute('aria-current', String(button.dataset.focus === id)));
}
function focusFrame(id, moveFocus=false) {
  if (!positions[id]) return;
  select(id);
  document.body.classList.remove('mobile-sidebar-open');
  $('#mobile-review-menu').setAttribute('aria-expanded','false');
  const frame = $(`#frame-${id}`);
  if (listMode) frame.scrollIntoView({block:'start',behavior:'instant'});
  else {
    const padding=30;
    view.zoom=Math.max(.2,Math.min(1,(board.clientWidth-padding*2)/FRAME_WIDTH,(board.clientHeight-padding*2)/FRAME_HEIGHT));
    view.x=(board.clientWidth-FRAME_WIDTH*view.zoom)/2-positions[id].x*view.zoom;
    view.y=(board.clientHeight-FRAME_HEIGHT*view.zoom)/2-positions[id].y*view.zoom;
    applyView();
  }
  if(moveFocus){const title=$(`#title-${id}`);title.tabIndex=-1;title.focus({preventScroll:true});}
  announce(`Proposta de ${frames.find(frame=>frame.id===id).title} em foco.`);
}
function fitAll() {
  const xs=Object.values(positions).map(p=>p.x),ys=Object.values(positions).map(p=>p.y);
  const minX=Math.min(...xs),minY=Math.min(...ys),maxX=Math.max(...xs)+FRAME_WIDTH,maxY=Math.max(...ys)+FRAME_HEIGHT;
  view.zoom=Math.max(.08,Math.min(1,(board.clientWidth-60)/(maxX-minX),(board.clientHeight-60)/(maxY-minY)));
  view.x=(board.clientWidth-(maxX-minX)*view.zoom)/2-minX*view.zoom;
  view.y=(board.clientHeight-(maxY-minY)*view.zoom)/2-minY*view.zoom;
  applyView();announce('As seis propostas estão na prancheta. Use Focar área para ler os detalhes.');
}
function zoomBy(factor, cx=board.clientWidth/2, cy=board.clientHeight/2) {
  const previous=view.zoom, next=Math.min(1.6,Math.max(.08,previous*factor));
  view.x=cx-(cx-view.x)*next/previous;view.y=cy-(cy-view.y)*next/previous;view.zoom=next;applyView();
}
function setMode(mode) {
  listMode=mode==='list';document.body.classList.toggle('list-view',listMode);
  $('#canvas-mode').setAttribute('aria-pressed',String(!listMode));$('#list-mode').setAttribute('aria-pressed',String(listMode));
  board.setAttribute('aria-label',listMode?'Lista de seis propostas de interface.':'Prancheta de propostas. Use a lista de áreas ou o modo Lista para navegar por teclado.');
  if(!listMode){board.scrollTop=0;focusFrame(selected);}else board.scrollTop=0;
}
let pointer=null;
board.addEventListener('pointerdown',event=>{
  if(listMode||event.button!==0||event.target.closest('button,input,textarea,a,label,summary'))return;
  const handle=event.target.closest('[data-drag]');
  if(event.target.closest('.review-frame')&&!handle)return;
  const id=handle?.dataset.drag;
  pointer={id,eventId:event.pointerId,x:event.clientX,y:event.clientY,origin:id?{...positions[id]}:{x:view.x,y:view.y}};
  if(id)select(id);board.setPointerCapture(event.pointerId);board.classList.add('is-panning');event.preventDefault();
});
board.addEventListener('pointermove',event=>{
  if(!pointer||event.pointerId!==pointer.eventId)return;
  const dx=event.clientX-pointer.x,dy=event.clientY-pointer.y;
  if(pointer.id){positions[pointer.id]={x:Math.round(Math.max(-9000,Math.min(9000,pointer.origin.x+dx/view.zoom))),y:Math.round(Math.max(-9000,Math.min(9000,pointer.origin.y+dy/view.zoom)))};const element=$(`#frame-${pointer.id}`);element.style.left=`${positions[pointer.id].x}px`;element.style.top=`${positions[pointer.id].y}px`;}
  else{view.x=pointer.origin.x+dx;view.y=pointer.origin.y+dy;applyView();}
});
function endPointer(event){if(!pointer||event.pointerId!==pointer.eventId)return;const changed=pointer.id;pointer=null;board.classList.remove('is-panning');if(board.hasPointerCapture(event.pointerId))board.releasePointerCapture(event.pointerId);if(changed){review.positions=positions;save();}}
board.addEventListener('pointerup',endPointer);board.addEventListener('pointercancel',endPointer);board.addEventListener('lostpointercapture',()=>{pointer=null;board.classList.remove('is-panning');});
board.addEventListener('wheel',event=>{
  if(listMode||event.target.closest('textarea,.mock-main,.table-scroll'))return;
  event.preventDefault();
  if(event.ctrlKey||event.metaKey){const rect=board.getBoundingClientRect();zoomBy(Math.exp(-event.deltaY*.005),event.clientX-rect.left,event.clientY-rect.top);}
  else{view.x-=event.deltaX;view.y-=event.deltaY;applyView();}
},{passive:false});
document.addEventListener('keydown',event=>{
  if(event.key==='Escape'&&document.body.classList.contains('mobile-sidebar-open')){$('#close-review-menu').click();return;}
  if(event.key==='Escape'&&event.target.matches('textarea,input')){event.target.blur();board.focus({preventScroll:true});return;}
  if(listMode||event.target.matches('input,textarea,select')||event.ctrlKey||event.metaKey||event.altKey)return;
  if(!board.contains(event.target)&&event.target!==document.body)return;
  const shifts={ArrowLeft:[80,0],ArrowRight:[-80,0],ArrowUp:[0,80],ArrowDown:[0,-80]};
  if(event.key==='+'||event.key==='='){event.preventDefault();zoomBy(1.15);}
  else if(event.key==='-'){event.preventDefault();zoomBy(1/1.15);}
  else if(event.key==='0'){event.preventDefault();fitAll();}
  else if(shifts[event.key]){event.preventDefault();view.x+=shifts[event.key][0];view.y+=shifts[event.key][1];applyView();}
});
$('#zoom-in').onclick=()=>zoomBy(1.15);$('#zoom-out').onclick=()=>zoomBy(1/1.15);$('#fit-all').onclick=fitAll;$('#focus-frame').onclick=()=>focusFrame(selected,true);$('#canvas-mode').onclick=()=>setMode('canvas');$('#list-mode').onclick=()=>setMode('list');
$('#mobile-review-menu').onclick=()=>{const open=document.body.classList.toggle('mobile-sidebar-open');$('#mobile-review-menu').setAttribute('aria-expanded',String(open));if(open)$('#close-review-menu').focus();};
$('#close-review-menu').onclick=()=>{document.body.classList.remove('mobile-sidebar-open');$('#mobile-review-menu').setAttribute('aria-expanded','false');$('#mobile-review-menu').focus();};
$('#export-review').onclick=()=>{
  const payload={format:'doers-ui-review-v1',exported_at:new Date().toISOString(),data_scope:'Illustrative review; no live agent data',frames:frames.map(frame=>({id:frame.id,title:frame.title,priority:frame.priority,comment:typeof review.comments[frame.id]==='string'?review.comments[frame.id]:'',criteria:frame.checks.map((text,index)=>({text,checked:review.checks[`${frame.id}-${index}`]===true})),position:positions[frame.id]}))};
  const url=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='doers-revisao-interface.json';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);announce('Notas exportadas em arquivo JSON.');
};
let resetArmed=false, resetTimer;
$('#reset-review').onclick=()=>{
  if(!resetArmed){resetArmed=true;$('#reset-review').textContent='Confirmar limpeza local';$('#save-status').textContent='Exporte suas notas antes. Clique novamente para limpar.';announce('Clique novamente em Confirmar limpeza local para apagar apenas esta revisão do navegador.');resetTimer=setTimeout(()=>{resetArmed=false;$('#reset-review').textContent='Limpar revisão local';$('#save-status').textContent=storageAvailable?'Revisão local pronta':'Armazenamento indisponível · exporte suas notas';},6000);return;}
  clearTimeout(resetTimer);resetArmed=false;$('#reset-review').textContent='Limpar revisão local';review={checks:{},comments:{},positions};frames.forEach((frame,index)=>{positions[frame.id]={x:(index%3)*(FRAME_WIDTH+GAP),y:Math.floor(index/3)*(FRAME_HEIGHT+GAP)};});save();render();if(!listMode)focusFrame(selected);announce('Revisão local limpa.');
};
render();setMode(listMode?'list':'canvas');
if(!listMode){view={x:32,y:28,zoom:.75};applyView();}
if(!storageAvailable)$('#save-status').textContent='Armazenamento indisponível · use Exportar minhas notas';
let resizeTimer;window.addEventListener('resize',()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(()=>{if(!listMode&&board.clientWidth<580)setMode('list');},120);});
