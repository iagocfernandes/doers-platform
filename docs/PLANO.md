# Plano de desenvolvimento da plataforma Doers

Fonte da ordem de execução e do estado das etapas. A [decisão 20](decisoes/20-nucleo-modular.md) atualiza
os itens 14, 15, 17 e 18 do [registro](decisoes/decisoes-plataforma.md).
Atualize este arquivo no PR que mudar o estado de uma etapa.

## Meta do ciclo

Uma pessoa não técnica cria uma equipe, ensina o trabalho, conecta ferramentas
e acompanha uma entrega com colegas e dois agentes. Trocar de modelo não deve
obrigar a empresa a reconstruir a operação. O agente principal do item 15 entra
na base agora, não após o teste de quatro organizações.

## Etapas e critérios de saída

A [decisão 21](decisoes/21-governanca-conhecimento.md) antecipa ensino e uma integração de leitura. A ordem sozinha não autoriza mudanças no servidor: a etapa precisa estar acordada com o titular, e a execução segue o [mandato de CTO](decisoes/22-mandato-cto.md). Os números não são os marcos operacionais antigos.

**Estado na revisão 1.1:** plano inicial e PRD 1.0 integrados (#99); 1A (#98) e 1B (#100, `d9166ca`) na `main`. A 1C precisa demonstrar o padrão da ocasião sem escolha explícita na conversa. Não há aceite do P0. Da etapa 2, só cabe antecipar a análise 2A; a comparação com a instalação real depende de janela específica.

| Etapa | Prioridade | Evidência para avançar |
| --- | --- | --- |
| 0 · Plano | Referência inicial | Plano, decisões e entradas coerentes, links e diff verificados, revisão independente e humana. |
| 1 · Fundação | Organizações, agentes, perfis, provedores e permissões | Com duas empresas e papéis distintos, verificar identidade e provedor por perfil, leituras e escritas autorizadas e recusadas, revogação antes da execução e ausência de fallback. O recorte 1A sozinho não conclui a etapa. |
| 1A · Isolamento de Skills | Primeiro recorte de 1, sem redesenho | Com dados fictícios, desativar e reativar a mesma habilidade em A. Repetir a chave sem duplicar o efeito; reler após cada ação e comparar B no mesmo vínculo, raiz e outra empresa: nada muda neles. Recusar perfil omitido, divergente, vínculo indevido e ator sem permissão antes da escrita. Separar prova da rota, persistência e efeito em sessão nova. |
| 1B e 1C · Modelo por agente | Antes de P0 | Separar configuração autorizada, valor salvo e resposta efetiva do mesmo perfil e turno. Testar sessão nova sem seleção, seleção explícita e retorno ao padrão, retomada e revogação. |
| P0 · Primeiro teste real | Doers publicada | [Provar o padrão de Snoop e Steve do app](PRD.md#81-p0--snoop-e-steve-do-app). P0 e a saída integral da Fundação são condições distintas para 2B. |
| 2A · Capacidades do Hermes | Análise em paralelo | Por operação, comparar documentação, referência, interface, restrição e evidência. Separar disponível, condicional, não exposta por segurança e a avaliar. Registrar suporte instalado desconhecido até verificação permitida. |
| 2B · Conhecimento e acesso | Após Fundação, P0 e análise aplicável | Provar autorização por item antes do modelo e das ferramentas, origem, versão, convite e saída, privacidade, invalidação e recusa de contexto antigo. |
| 2C · Memória auditável | Após 2B | Mesma busca, alcance e correção em lista e teia; sem metadados de terceiros. |
| 2D · Uma integração | Após 2B, em paralelo com 2C | Mesma consulta nas três entradas, conferir o efeito na conta certa e revogar sem afetar outro perfil. |
| 2E e 2F · Skill e ensino | Convergência de 2C e 2D | Ensinar por conversa e fonte permitida, testar outro exemplo e comprovar aprovação, rejeição e versão sem vazamento. |
| 2G · P0.5 | Antes de automatizar | [Prova supervisionada de trabalho ensinado](PRD.md#prova-ensino) com colega e consulta verificável. |
| 3 · Processos, rotinas e autonomia | Depois de 2G | Agenda, fuso, histórico e destino comprovados. Revogar na pausa, retomar sem duplicação e exigir evidência antes de aumentar autonomia. |
| 4 · Agentes e primeiro acesso | Gestão completa | Nomear o coordenador sem IA, verificar o provedor e criar por conversa um segundo agente. Cancelar e retomar sem duplicar. Trocar o modelo preservando identidade, memória, processos, rotinas e acessos. |
| 5 · Experiência multiplayer | Sessões, canais e delegação juntos | Demonstrar o roteiro abaixo sem Slack. Testar também cancelamento, revogação durante pausa e entrega pendente após mudança de sessão. |
| 6 · Canais externos e expansão das integrações | Por agente | Provar isolamento de contas, destino correto e desconexão individual; conectar e revogar uma ferramenta sem afetar outro perfil. Verificar o resultado no serviço, não só no painel. |
| 7 · Pilotos empresariais | Doers primeiro, depois Todo Dia Energia (TDE) | Cumprir o aceite por empresa, respeitando as travas de publicação. |
| 8 · Gestor avançado | Só após validar a base | Em projeto ou Kanban, @menção leva contexto e resposta ao próprio cartão. Aprovar ali exige intenção explícita, responsável autorizado e versão exata; impedir repetição. |

**Demonstração em teste:** uma rotina autorizada publica um relatório em
`#marketing`. Sem marcação, os agentes ficam em silêncio. Com @menção na
thread, um agente prepara e delega a revisão a outro. Uma pessoa autorizada
acompanha, corrige e aprova. A resposta volta uma vez à mesma thread; outro
participante não vê as DMs. Sem envio externo.

**Aceite dos dois pilotos:** definir antes o responsável, ferramenta de origem,
processo real e resultado verificável. Na Doers, fábrica de software é hipótese;
na TDE, validar com Vitor o fluxo de marketing, da segmentação à programação.
Usar agente de teste separado, sem tocar no Tobi de produção. Cobrir ferramentas
existentes e alternativa interna. Uma conta individual não valida colaboração.

Em **cada empresa**, observar uma pessoa não técnica criar, configurar e ensinar,
conectar canal e integração, agendar, acompanhar dois agentes, aprovar,
interromper e recuperar uma falha. Registrar versão, período, resultado e desvios:
**sete dias seguidos só pelo app**, sem ajuda técnica, terminal, SSH ou edição
manual e sem `[alta]` de `uso-interno` aberta ao final. Simulação não conta.

## Requisitos por etapa

O [PRD](PRD.md) define o resultado e a prova de produto. P0, P0.5, P1 e P2 são
horizontes de aceite, não números de etapa. Este mapa orienta a leitura;
não muda a ordem, não conclui etapas nem autoriza execução ou publicação.

| Etapa ou recorte | Requisitos relacionados |
| --- | --- |
| 0 · Plano | [Escopo e horizontes do PRD](PRD.md#3-o-que-entra-no-ciclo). |
| 1 · Fundação e garantias contínuas | [CTX-01](PRD.md#ctx-01), [AUT-01](PRD.md#aut-01), [AUT-02](PRD.md#aut-02), [PRE-01](PRD.md#pre-01), [HER-01](PRD.md#her-01), [HER-02](PRD.md#her-02). [GOV-01](PRD.md#gov-01) desde a primeira operação auditável. A cada atualização do Hermes: [HER-03](PRD.md#her-03). |
| 1A · Isolamento de Skills | Recorte de [CON-02](PRD.md#con-02) com [CTX-01](PRD.md#ctx-01) e [AUT-01](PRD.md#aut-01), sem antecipar toda a gestão de Skills. |
| 1B e 1C · Primeiro teste real (P0) | [IA-01](PRD.md#ia-01), [IA-02](PRD.md#ia-02), [IA-03](PRD.md#ia-03). [Prova no painel publicado](PRD.md#81-p0--snoop-e-steve-do-app), não aceite do piloto. |
| 2A · Análise | [HER-01](PRD.md#her-01), [HER-03](PRD.md#her-03). |
| 2B · Garantias mínimas antes de compartilhar | [EQP-03](PRD.md#eqp-03), [EQP-04](PRD.md#eqp-04), [COL-01](PRD.md#col-01), [CON-07](PRD.md#con-07), [CON-09](PRD.md#con-09). |
| 2C · Memória | [CON-01](PRD.md#con-01), [CON-07](PRD.md#con-07), [CON-08](PRD.md#con-08), [CON-09](PRD.md#con-09). |
| 2D · Intenção, conexão e operação | [INT-01](PRD.md#int-01), [INT-02](PRD.md#int-02), [INT-03](PRD.md#int-03), [INT-04](PRD.md#int-04). |
| 2E a 2G · Ensinar e provar | [CON-02](PRD.md#con-02), [CON-04](PRD.md#con-04), [CON-05](PRD.md#con-05), [CON-06](PRD.md#con-06) e [P0.5](PRD.md#prova-ensino). |
| 3 · Processos, rotinas e autonomia | [CON-03](PRD.md#con-03), [AUT-02](PRD.md#aut-02), [GOV-01](PRD.md#gov-01). |
| 4 · Agentes e primeiro acesso assistido | [EQP-01](PRD.md#eqp-01), [EQP-02](PRD.md#eqp-02), [EQP-03](PRD.md#eqp-03), [EQP-04](PRD.md#eqp-04), [EQP-05](PRD.md#eqp-05), [EQP-06](PRD.md#eqp-06). |
| 5 · Experiência multiplayer | [COL-01](PRD.md#col-01), [COL-02](PRD.md#col-02), [COL-03](PRD.md#col-03), [COL-04](PRD.md#col-04), [COL-05](PRD.md#col-05). |
| 6 · Canais externos e integrações | [CAN-01](PRD.md#can-01), [INT-01](PRD.md#int-01), [INT-02](PRD.md#int-02), [INT-03](PRD.md#int-03), [INT-04](PRD.md#int-04). |
| 7 · Pilotos (P1) | [Aceite por empresa](PRD.md#82-p1--aceite-separado-por-empresa), reunindo as provas anteriores. |
| Conforme o processo, sem etapa própria | [EXT-01](PRD.md#ext-01), [EXT-02](PRD.md#ext-02), [EXT-03](PRD.md#ext-03), [EXT-04](PRD.md#ext-04) só quando a extensão for necessária. |
| 8 · Gestor avançado (P2) | [TAR-01](PRD.md#tar-01). Outras evoluções sem etapa definida: [AUT-03](PRD.md#aut-03) e [BIB-01](PRD.md#bib-01). |

## Publicação e limites

- O PR #96 (8b, Steve do app) segue separado. **D1–D5 já foram respondidas**
  no #96; menções a decisões pendentes abaixo são históricas. O item 19 é dele.
- Gustavo não é piloto empresarial. Fazenda permanece suspensa: não pedir coleta,
  executar comandos antigos ou retomar a frente. Econtabi permanece intocada.
  Adiar módulos setoriais não libera publicação: manter o bloqueio do marco 3
  enquanto houver divergência não resolvida com o que está em uso. Se não for
  possível preservar os serviços existentes, não publicar.
- Exigir backup com restauração testada, reversão revisada, identidade restrita,
  painel e serviços compatíveis, verificações nativas aplicáveis, ausência de
  execuções ou entregas em risco e validação pós-troca. CI e release não são deploy.
  [Procedimento e limites](../ARQUITETURA.md#ci-e-publicação).
- PR para `main` com pedido, critérios, exclusões e evidências. Revisão
  independente e CI verde. Merge, janela de servidor, migração aditiva e
  publicação seguem o [mandato de CTO](decisoes/22-mandato-cto.md): o Steve
  executa dentro da etapa acordada, cumprindo os portões. Migração destrutiva,
  contratação e envio real continuam com o titular.
- Registrar semanalmente o avanço. Cada saída obrigatória do app vira issue
  `uso-interno` com `[alta]` ou `[baixa]`, conforme [fluxo](../CONTRIBUTING.md).

## Histórico operacional · plano anterior de 17/12/2026

Registro de origem, não fila de execução. Estados, pendências, comandos e regras
antigas de merge abaixo não são instruções vigentes. O teste previa Doers e,
após uma semana do titular, Gustavo, Fazenda e TDE juntos; adiava o item 15.

## As organizações no teste

| Organização | Agente | Onde roda hoje | Para o teste |
| --- | --- | --- | --- |
| Doers | Steve | host (`steve-gateway`) | vai para container (marco 8) |
| Gustavo | Steve do Gustavo | container (`doers-gustavo`), WhatsApp nativo | código em produção volta para a `main` (marco 3) |
| Fazenda do João | agente da Fazenda | container (`doers-fazenda-runtime`), código fora do repositório | código entra na `main` (marco 3), backup (marco 4), provider corrigido (marco 8) |
| Todo Dia Energia | agente novo de teste | não existe na nossa VPS | container novo (marco 10). O Tobi de produção continua na DigitalOcean da TDE e não é tocado |
| Econtabi | Marina | Hermes da Hostinger e `doers-econtabi-*` | **fora do teste**: serviços intocados, fora do deployer e do backup |

## Marcos

| # | Marco | Toca o servidor? | Estado |
| --- | --- | --- | --- |
| 1 | Arrumação do repositório: este plano, testes do assistente e SQL no CI, item 13 atualizado, #73 e #79 fechados, rótulo `uso-interno` | Não | Feito (#85) |
| 2 | Inventário do servidor ([operacao/inventario-servidor.md](operacao/inventario-servidor.md)) e decisões sobre cada serviço | Só leitura | Feito (#86) |
| 3 | **Produção = `main`:** trazer para a `main`, em PRs pequenos, o que está no ar e falta nela (painel de `release/rotina-fazenda`, runtime do Gustavo, código da Fazenda do João, pareamento do WhatsApp do Steve). Sem publicação nova até terminar | Só leitura | Quase feito: painel (#87), runtime do Gustavo (#88), relay do Chief e publicador (F4). Falta a camada `jota-herd` da Fazenda, que exige `sudo` (ver Pendências do titular) |
| 4 | Backup com restauração testada (`deploy/backup/`) das organizações do teste, cópia local e depois externa criptografada (B2 ou R2) | Sim | Pronto para a janela: código, manifesto, units e [procedimento](operacao/janelas/marco-4-backup.md). Falta o titular criar a chave `age` e o bucket, e aprovar a janela |
| 5 | Publicação pelo deployer, com monitor e alertas (`deploy/deployer/`, `deploy/monitor/`) | Sim | Pronto para a janela: [janelas/marco-5-deployer.md](operacao/janelas/marco-5-deployer.md). Depende da janela do marco 4 |
| 6 | Segurança: `needrestart` só lista; porta 3000 do Steve fechada para outros usuários do host (regra do nftables por UID, em vez de token: ver a janela) | Sim | Pronto para a janela: [janelas/marco-6-seguranca.md](operacao/janelas/marco-6-seguranca.md) |
| 7 | Teste nativo da administração dos agentes, fase 1 (`docs/operacao/hermes-agent-admin.md`) | Sim | Pronto para a janela: passa contra o Hermes v0.23.1 (agora no CI); falta rodar com o Hermes do Steve no servidor ([janelas/marco-7-admin-nativa.md](operacao/janelas/marco-7-admin-nativa.md)) |
| 8 | Steve da Doers em container; `doers-provider-joao` corrigido; `assistant-pilot` desligado (dados no backup) | Sim | 8a pronto para a janela: [provider e piloto](operacao/janelas/marco-8a-provider-e-pilot.md). 8b (Steve em container) aguarda as decisões D1–D5 do titular: [desenho](operacao/janelas/marco-8b-steve-container.md) |
| 9 | Semana de uso da Doers | Não | Não começado |
| 10 | Agente de teste da TDE em container novo. Antes, o bootstrap de tenant precisa criar o WhatsApp no modo nativo (hoje cria no overlay, e o nativo exige allowlists com números) | Sim | Não começado |
| 11 | Semanas de uso de Gustavo, Fazenda do João e TDE | Não | Não começado |
| — | Limpeza de releases antigas, pastas `rollback-before-*` e containers parados | Sim | Depois do marco 4 |

## Regras de trabalho do ciclo anterior · substituídas

- **Servidor:** tudo que muda o servidor (marcos 4 a 10, a limpeza e cada publicação) só
  acontece com o OK do titular na conversa, uma vez por janela. Consultas só de
  leitura não precisam de OK.
- **PRs:** um PR por marco, ou mais de um se o marco for grande, com o pedido na
  descrição. Desde 17/12, o agente mescla na `main` os PRs com CI verde que só
  executam decisões já registradas aqui ou em `decisoes/`. Decisão nova espera
  o titular.
- **Objetivo em curso (17/12):** levar os marcos 3 a 8 até ficarem prontos
  para publicar. Cada marco termina em PR mesclado, com testes passando e este
  plano atualizado. Antes de cada janela de servidor, o titular recebe o
  procedimento escrito e revisado em `docs/operacao/janelas/`.
- **Falhas de uso:** cada vez que alguém precisar sair do app, abre uma issue
  com o rótulo `uso-interno` e prioridade alta ou baixa no título
  (`[alta]` ou `[baixa]`).
- **Prazo:** sem data final. Um ponto de controle por semana, registrado abaixo.

## Pendências do titular · registro histórico, não executar

Itens que o agente não faz sozinho. Cada um diz o que destrava.

- **Camada `jota-herd` da Fazenda (marco 3).** A pasta
  `/srv/doers/agents/81aa4232-…/runtime-app/releases/20261216-jota-herd-proposals`
  só é legível com `sudo`. Rode no servidor (copia só código, sem `profiles/`
  nem `knowledge/`):

  ```bash
  sudo tar -C /srv/doers/agents/81aa4232-1086-4853-878f-a34b7abb892c/runtime-app/releases/20261216-jota-herd-proposals --exclude=profiles --exclude=knowledge --exclude='*.pyc' -czf /tmp/jota-herd.tgz . && sudo chown "$USER" /tmp/jota-herd.tgz
  ```

  Depois disso, o agente compara os arquivos com a `main` e abre o PR.

- **Chave e bucket do backup (marco 4).** Criar a chave `age` e o bucket B2
  com chave sem permissão de apagar, como no passo "Antes da janela" do
  [procedimento](operacao/janelas/marco-4-backup.md). Destrava a janela do
  marco 4.
- **Contas do deployer e dos alertas (marco 5).** Ter três coisas prontas antes da janela:
  - um token do GitHub só com `read:packages`, para o servidor baixar a imagem do painel;
  - acesso de admin ao repositório, para cadastrar a deploy key só de leitura que a janela gera;
  - o canal de alertas, por exemplo um tópico ntfy com nome aleatório e o app no celular.

  Isso destrava a janela do [marco 5](operacao/janelas/marco-5-deployer.md).
- **Decisões do Steve em container (marco 8b).** Responder D1–D5 em
  [marco-8b-steve-container.md](operacao/janelas/marco-8b-steve-container.md):
  slug e uid, WhatsApp, histórico do Office, Chief e ordem. Destrava o código e
  a janela do 8b.
- **Backup do Supabase.** Confirmar no painel do Supabase o que o plano atual
  guarda. É só informação; não bloqueia nenhum marco.

## Pontos de controle

### 17/12/2026

- Plano aprovado. Marco 1 em andamento.
- Comprovado no servidor (leitura): o Steve do Gustavo já usa o WhatsApp nativo
  (`DOERS_WHATSAPP_ACCESS_MANAGED=0` e `DOERS_WHATSAPP_NATIVE_PRIVATE=0` nos
  dois arquivos de ambiente).
- Achado para o marco 2: a VPS roda serviços que o repositório não descreve
  (`doers-assistant-pilot`, `doers-econtabi-*`, `doers-chief-whatsapp-relay`,
  `doers-fazenda-routines`, `doers-whatsapp-native-pairing`, entre outros), e o
  `doers-provider-joao` está reiniciando em loop.
- Marco 1 mesclado (#85). Inventário do marco 2 feito, só leitura.
- **A produção não roda a `main`.** O painel no ar é um build de
  `release/rotina-fazenda` (27/11) e os serviços do painel rodam um commit do
  piloto Gustavo (23/11). O que entrou na `main` depois disso, como a
  administração dos agentes (#75), não está no ar. Isso precisa ser decidido
  antes do deployer (marco 4).
- O `doers-provider-joao` falha desde 23/11 por permissão na pasta da release.
- Teste controlado decidido: Doers primeiro, depois Gustavo, Fazenda do João e
  TDE juntos; Econtabi fora e intocada. Na TDE, um agente novo de teste; o
  Tobi real fica na DigitalOcean deles. `assistant-pilot` será desligado
  depois do backup. Novos marcos 3, 8, 10 e 11.
- Marco 3, decisões F1–F5 e G1–G2 (item 18 das decisões): a linha de produção
  (`release/rotina-fazenda`) entra na `main` num único merge; funções
  duplicadas mantêm o que o usuário vê e a implementação mais completa por
  baixo. Depois deste merge, a primeira publicação precisa trocar painel e
  broker do host juntos.

