# 20. Núcleo modular · 17/12/2026

Esta decisão atualiza o recorte dos itens 14–15 e substitui a sequência de
pilotos dos itens 17–18 do [registro](decisoes-plataforma.md), sem revogar as
proteções operacionais. O [plano](../PLANO.md) define ordem, aceite e limites
da autorização. São requisitos de produto, não evidência de entrega.

## O que deve sobreviver à troca de modelo

A empresa mantém agentes, conhecimento compartilhado e processos. Ao sair um
colaborador, revogar seus acessos sem transferir credenciais pessoais ou DMs;
pausar dependências sem conta válida. Distinguir memória organizacional,
departamental, do agente e pessoal. Nunca usar memória comum para repassar DMs.

1. Sem IA, cadastrar organização e nomear o coordenador obrigatório (Chief of
   Staff; na Doers, Steve do app). Aparência opcional. Permitir substituição sem
   vacância, transferência de conversas ou privilégios pelo nome.
2. Conectar o provedor do cliente e confirmar inferência no perfil antes da
   primeira conversa. Tratar cancelamento e falta de cota. Provedor e modelo por
   agente; reutilizar conexão empresarial só quando autorizado e permitido.
   Não presumir assinatura pessoal compartilhável nem cobrança híbrida agora.
3. Descobrir onde a empresa conversa e trabalha. Integrar o que funciona e
   oferecer módulos internos opcionais quando necessário. Ao criar um agente
   por conversa, distinguir convite humano, propor objetivo, função, habilidades,
   colaboradores e acesso mínimo. Mostrar a proposta, exigir **Aplicar** de quem
   pode e reler no Hermes. Não clonar histórico, canais ou credenciais.

## Mesma operação no painel e na conversa

Manter um registro comum de operações com descrição, exemplos, permissões,
validação, confirmação, auditoria e leitura posterior. Cada função nova deve ser
localizável, explicável e operável por agentes autorizados, inclusive o coordenador.
Testar sucesso e recusa nas duas superfícies, com papéis distintos, em desktop
(prioritário) e navegador móvel. Não confundir botão, configuração e execução.

- Novas escritas exigem organização, vínculo Supabase e perfil Hermes explícitos,
  inclusive na raiz. Sem fallback. Conferir revisão, idempotência, alvo, versão e
  aprovador no momento da ação, inclusive após pausa ou delegação. Prevalece a
  restrição mais forte entre empresa, pessoa, agente e processo.
- Autonomia por agente e operação: restrito, consultivo, assistido ou autônomo.
  Sem promoção automática; manter controles de ações sensíveis. Uma aprovação
  por lote vale para aquela versão, sem reconfirmar cada item inalterado.
  Mudar conteúdo, público, datas, custo ou escopo invalida a autorização afetada.
- Habilidade (Skill) ensina como fazer; rotina define quando e onde executar;
  processo combina passos reutilizáveis; objetivo descreve o resultado. Prever
  consulta, criação em rascunho, revisão, teste, edição, ativação e desativação.
  Desativar não remove do agente; remover não exclui da biblioteca. Antes de
  excluir, mostrar dependências e confirmar; proteger definições compartilhadas
  e de sistema. Ativar não concede credenciais. Redesenho e nomenclatura ficam
  adiados; partir das telas reais quando retomados.

## Conversas e trabalho conjunto

- **DM:** várias sessões privadas por pessoa e agente, sem @menção obrigatória.
  Administrar ou coordenar não dá acesso. Isolar pessoas, empresas e perfis desde
  o início; controles mais granulares por funcionário ficam para depois.
- **Canal interno:** público na empresa. Cada pedido exige nova @menção ao agente,
  inclusive na thread. Marcar não aprova. Rotinas previamente autorizadas podem
  publicar por iniciativa própria. Avaliar recursos nativos do Hermes e o piloto
  congelado `codex/modulos-slack` (`653b818`) sem importar o branch inteiro.
- **Delegação:** direta ou em cadeia, sem passagem obrigatória pelo coordenador.
  Enviar só o contexto autorizado. Mostrar origem, responsáveis, mensagens
  trocadas, revisões, intervenções e resultado apenas a quem pode ver origem e
  conteúdo. Nunca expor raciocínio interno ou abrir uma DM à equipe. Registrar
  autoria de correções e avisar o responsável. Devolver o resultado à origem,
  inclusive WhatsApp quando autorizado. Manter auditoria mínima na Doers com
  pedido, vínculos, versão aprovada, execução e evidência mesmo sem gestor externo.
- **Continuidade:** persistir objetivo e progresso, permitir interrupção e
  retomada segura. Não impor profundidade arbitrária; suspender por ciclo sem
  avanço, cota, orçamento, perda de permissão ou efeito incerto. Reconciliar antes
  de repetir uma ação externa.

## Canais não são Integrações

**Canais** de qualquer agente: WhatsApp por QR, preferencialmente no coordenador,
sem exclusividade dele. Um número ou bot Telegram pertence a um único agente;
um agente pode ter vários canais. Sem roteador compartilhado. Antes de prometer
suporte, provar contas simultâneas, desconexão individual, separação de grupo e
conversa direta e `/new` onde disponível, preservando histórico e destino de
entregas pendentes, sem duplicação. Distinguir migração de sessão e novo QR.

**Integrações:** comparar Hermes/MCP e Composio por operação dos pilotos, custo,
limites e privacidade, sem contratação. Distinguir conta conectada, autorização
por agente e ação comprovada. Testar conta errada e revogação por perfil; bloquear
localmente ações novas e pendentes mesmo se a revogação remota for incerta.

Preservar personalização, trabalho, caminhada e reuniões no escritório 3D sem
expandir o escopo. Nem módulos setoriais nem uma réplica de Slack ou Notion são
pré-requisitos do núcleo.
