const seed={
 paused:false,
 routines:[
 {id:'r1',name:'Briefing executivo',description:'Prioridades, agenda e pendências para começar o dia.',process:'Resumo executivo',schedule:'Dias úteis, às 08:00',next:'Amanhã, 08:00',destination:'Grupo · Doers / Estratégia',active:true,last:'Hoje, 08:00',result:'Concluída'},
 {id:'r2',name:'Preparação de reuniões',description:'Contexto e decisões anteriores, antes de cada encontro.',process:'Preparar reunião',schedule:'30 min antes de cada reunião',next:'Hoje, 14:30',destination:'Conversa · Iago',active:true,last:'Hoje, 09:30',result:'Concluída'},
 {id:'r3',name:'Fechamento do dia',description:'O que avançou, o que ficou aberto e o próximo passo.',process:'Revisar pendências',schedule:'Dias úteis, às 18:00',next:'Hoje, 18:00',destination:'Grupo · Doers / Estratégia',active:true,last:'Ontem, 18:00',result:'Concluída'},
 {id:'r4',name:'Revisão semanal',description:'Uma leitura da semana para decidir o que vem depois.',process:'Revisar pendências',schedule:'Sextas-feiras, às 16:00',next:'Sexta, 16:00',destination:'Conversa · Iago',active:false,last:'06 nov, 16:00',result:'Concluída'}
 ],
 processes:[
 {id:'p1',name:'Resumo executivo',description:'Transforma agenda e pendências em um briefing objetivo.',category:'Gestão',tools:['Agenda','Tarefas'],steps:['Consultar os compromissos do dia','Reunir pendências e prioridades','Organizar o resumo com links de origem','Entregar no destino da rotina'],runs:24,updated:'Hoje, 08:00',published:true},
 {id:'p2',name:'Preparar reunião',description:'Reúne contexto, decisões anteriores e perguntas importantes.',category:'Reuniões',tools:['Agenda','Memória'],steps:['Identificar reunião e participantes','Consultar notas e decisões anteriores','Preparar uma pauta com pendências','Entregar o contexto antes da reunião'],runs:12,updated:'Hoje, 09:30',published:true},
 {id:'p3',name:'Revisar pendências',description:'Confere o que foi entregue e organiza o que segue em aberto.',category:'Gestão',tools:['Tarefas','Memória'],steps:['Consultar tarefas e compromissos','Separar concluídos e pendentes','Destacar decisões que precisam de uma pessoa','Produzir resumo para acompanhamento'],runs:18,updated:'Ontem, 18:00',published:true},
 {id:'p4',name:'Registrar compromisso',description:'Converte uma conversa em uma tarefa com contexto e prazo.',category:'Organização',tools:['WhatsApp','Tarefas'],steps:['Identificar ação, responsável e prazo','Esclarecer informações ausentes','Registrar a tarefa no contexto correto','Confirmar o registro e seu destino'],runs:36,updated:'Hoje, 11:42',published:true},
 {id:'p5',name:'Pesquisar uma oportunidade',description:'Organiza referências e fatos para uma conversa comercial.',category:'Pesquisa',tools:['Navegador','Memória'],steps:['Delimitar a pergunta de pesquisa','Consultar fontes públicas','Separar fatos e hipóteses','Apresentar uma síntese com fontes'],runs:7,updated:'09 nov, 15:10',published:true},
 {id:'p6',name:'Revisar proposta',description:'Confere escopo, entregas e pontos que precisam de validação.',category:'Comercial',tools:['Documentos','Memória'],steps:['Ler escopo e entregáveis','Conferir critérios e dependências','Sinalizar lacunas para revisão'],runs:0,updated:'08 nov, 10:20',published:false}
 ],
 memories:[
 {id:'m1',title:'Como a Doers trabalha',text:'A Doers implementa e acompanha agentes para os clientes. Cada implantação começa com um objetivo claro e uma forma de verificar a entrega.',type:'Conhecimento',scope:'Doers',source:'Contexto aprovado da empresa',date:'Hoje, 08:05'},
 {id:'m2',title:'Preferência de comunicação',text:'Respostas em português, objetivas e com o próximo passo claro. Priorizar o que precisa de uma decisão.',type:'Preferência',scope:'Privado · Iago',source:'Conversa com Iago',date:'09 nov, 16:20'},
 {id:'m3',title:'Steve será o primeiro piloto',text:'A plataforma de gestão será testada primeiro com o Steve, antes da entrada dos agentes de clientes.',type:'Decisão',scope:'Doers',source:'Planejamento da plataforma',date:'Hoje, 11:30'},
 {id:'m4',title:'Marina e Eduardo',text:'Marina e Eduardo pertencem ao espaço eContabi. Seus dados e permissões ficam separados dos agentes internos da Doers.',type:'Conhecimento',scope:'Doers',source:'Inventário de agentes',date:'Hoje, 11:35'},
 {id:'m5',title:'Rotina de preparação',text:'Antes de uma reunião, recuperar os compromissos e decisões que tenham relação com a pauta. Indicar quando não há contexto suficiente.',type:'Preferência',scope:'Doers',source:'Configuração do agente',date:'08 nov, 09:00'},
 {id:'m6',title:'Conexão por grupos',text:'A atuação em grupos de WhatsApp precisa ser habilitada por grupo. Uma conversa privada não se torna informação compartilhada automaticamente.',type:'Decisão',scope:'Doers',source:'Planejamento da plataforma',date:'Hoje, 11:40'}
 ],
 connections:[{id:'c1',name:'Steve · Principal',number:'+55 (00) 00000-0001',kind:'whatsapp',status:'connected',groups:[{id:'g1',name:'Doers / Estratégia',enabled:true,mode:'mentions'},{id:'g2',name:'Doers / Projetos',enabled:true,mode:'mentions'},{id:'g3',name:'Doers / Ideias',enabled:false,mode:'mentions'}]}],
 activities:[
 {id:'a1',title:'Compromisso registrado',description:'Revisar o escopo da plataforma de agentes.',time:'11:42',icon:'check',status:'Concluído'},
 {id:'a2',title:'Contexto de reunião preparado',description:'Pauta e pendências reunidas para a próxima conversa.',time:'09:30',icon:'document',status:'Concluído'},
 {id:'a3',title:'Briefing executivo entregue',description:'Resumo da manhã no grupo Doers / Estratégia.',time:'08:00',icon:'chat',status:'Concluído'}
 ],
 chats:[{role:'assistant',text:'Bom dia, Iago. Seu briefing está pronto e há uma reunião para preparar hoje. O que vamos colocar em movimento?'}]
};
const key='doers-steve-prototype-v1';let persisted;try{persisted=JSON.parse(localStorage.getItem(key))}catch{}
export const state = persisted?.version===1?persisted.data:structuredClone(seed);
export function saveState(){try{localStorage.setItem(key,JSON.stringify({version:1,data:state}))}catch{}window.dispatchEvent(new CustomEvent('prototype:change'))}
export function resetState(){Object.keys(state).forEach(k=>delete state[k]);Object.assign(state,structuredClone(seed));saveState()}
export function logActivity({title,description,icon='check',status='Concluído'}){state.activities.unshift({id:crypto.randomUUID(),title,description,icon,status,time:'Agora'});saveState()}
