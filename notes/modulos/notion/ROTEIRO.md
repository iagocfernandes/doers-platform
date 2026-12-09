# Roteiro de implementação

**Onda 01 · 120 minutos.** Monte o shell, crie e edite uma filha pelo serviço compartilhado entre UI e agente e prove retorno da base para a árvore. Abra um registro em peek sobre a tabela e feche devolvendo foco à linha. Use o editor e as rotas já existentes, com fixture em 1440×900 e 390×844. [Homologação](UX.md#fixtures-de-homologação-visual)

## Antes de cada onda

1. Confirme o SHA e as refs integradas no worktree. Para 04, 13, 40a/40b e 59b, fixe um SHA de integração e registre a cobertura por ID, commits reaproveitados e teste de regressão em `notes/modulos/notion/`. R00 b2ee2bf e a base e0127a6 ainda não são prova de consolidação. Reuse ACL, anexos ou importador de R01 somente quando sua presença e funcionamento estiverem comprovados naquele SHA. Se a integração ainda faltar, avance na fatia local disponível, registrando os critérios dependentes como parciais. Reuse rotas, Tiptap, Office e permissões existentes. Preserve dados, execuções, revisões de entregas e URLs legadas. [Estado da Doers](EVIDENCIAS.md#estado-da-doers)
2. Ponha o módulo em arquivos próprios. Restrinja ganchos compartilhados à montagem e ao roteamento em `dist/index.html`, `dist/live.js`, `dist/ui.js`, `backend/app.py` e `package.json`. A trilha onboarding é dona do registry e dos provedores externos.
3. Feche cada fatia pelo serviço de domínio compartilhado por pessoa e agente. Toda mutação nova tem capacidade, revisão, chave idempotente e auditoria. Inclua a prova UI/API e a matriz de agente correspondente desde a primeira fatia. A onda 62 roda o conjunto cruzado.
4. Ao fim de **cada rodada de implementação ou correção**, rode a suíte completa do gate abaixo no worktree. Para falha preexistente, reproduza no SHA intacto de entrada e registre comando, SHA e log antes de classificar.
5. Registre a matriz por ação, IDs fechados, pendências e provas na nota da rodada. Faça commit pequeno em português no branch de implementação.

Cada linha tem orçamento de 60–120 minutos para desenvolvimento e prova focada. Se o orçamento estourar, feche o primeiro fluxo demonstrável e registre os IDs remanescentes para outra rodada. Os critérios já concluídos são testes de regressão. Quando um ID aparece como parcial, só a onda que fecha o critério muda seu status. Fechamento depende das operações humanas e de agente correspondentes.

## Fase 1 · Navegação e páginas

| Onda | Fatia e IDs | Prova |
| --- | --- | --- |
| 01 · 120 min | Shell e árvore · N-001, N-003, N-005. Parciais N-002 sem Inbox, N-030 no vazio inicial, N-307 no painel estreito, N-118 na tabela, N-347 na criação, N-335/N-360/N-361 na criação/edição. N-004, N-022–025, N-035, N-070–071, N-108 e N-152 em regressão | Pelo + da árvore crie filha autorizada via create_page com revisão da coleção. Exponha create_page, patch_page e patch_blocks ao agente no caminho demonstrado, reutilizando domínio, permissão e recibo do Office. Prove idempotência, ACL e perfis distintos na fixture. Em UI edite título/corpo, insira pelo / e gutter e reabra após reload. Expanda e recolha pais com contagens autorizadas e estado persistido. Vá à tabela pela árvore, abra linha em peek, feche de volta à célula e retorne à filha pela lateral com foco, seleção e scroll. Capture 1440×900 e 390×844 |
| 02 · 90 min | Rota, navegação, recolher e largura · N-006–008, N-016, N-028, N-302–303, fechamento N-307 | Reload de deep link, Back/Forward, link legado, Mod+barra invertida, criação/copiar link, resize por teclado e Voltar do sistema em tela estreita |
| 03 · 90 min | Generalizar contexto, papéis e recibo · N-249, fechamento N-335, N-360–361. N-336–337 em regressão | Cross-tenant, perfil Hermes vizinho e replay pelo mesmo ator. Tarefa antiga permanece acessível |
| 04 · 90 min | ACL privada, herança e revogação · N-012, N-250–251, N-257 | Testar leitura por árvore, anexo, view vinculada e retry depois de revogação |
| 05 · 90 min | Compartilhar e conceder papéis · N-252–253, N-261. N-352 parcial, ACL do recurso | Duas sessões, grant, auditoria e revogação por agente. Administração de área fecha em 39 |
| 06 · 90 min | Busca de títulos e Ctrl+K · N-241–242, N-247, N-300. N-346 parcial, árvore/títulos | Busca ACL-filtrada em rota real e retorno de foco. Testar shell, caret, seleção, grid, peek e IME em macOS e Windows conforme UX. Busca de corpo do agente fecha em 37 |
| 07a · 90 min | Favoritos e início · N-009–011. N-015 e N-358 parciais | Favoritar a página criada em 01, reordenar, trocar organização e provar isolamento. Atalho Minhas tarefas abre estado inicial até 20d |
| 07b · 90 min | Teamspace básico · N-264 | Criar área com árvore e membros autorizados, mover foco para sua raiz e provar que outra organização não a enumera |
| 07c · 60 min | Ícone de página · N-291 | Escolher emoji/ícone próprio, renderizar no título e lateral após reload, limpar e validar editor/viewer |
| 08a · 90 min | Menu da árvore, mover e renomear · N-013–014, N-026, N-347 | Revalidar criação UI/agente de 01. Entregar movimento, fechar N-347, testar revisão dos pais, IDs, ciclos, mouse e teclado |
| 08b · 60 min | Fronteira de movimento · N-390 | Deep link legado e referências após movimento autorizado. Outro binding falha sem mutar. Retry após revogar origem ou destino não revela recibo |
| 09 · 90 min | Autosave e recuperação · N-027, N-326 | Perder resposta após commit, reabrir documento e repetir chave original. Medir fase inicial P0 do documento de 60 blocos com o protocolo UX |
| 10a · 90 min | Editor base, gutter e inserção · N-035–045, N-070–072, N-301 | Regressão do fluxo de 01, preserve esquema, exercite teclado, títulos recolhíveis e IDs |
| 10b · 90 min | Seleção e comando de bloco · N-073–076, N-305, N-348 | Seleção de múltiplos blocos e patch atômico com falha sem mutação parcial |
| 11a · 90 min | Marcas de texto e links · N-082–088, N-090–091, N-101 | Roundtrip de marcas permitidas pela API e toolbar de seleção. Equação N-089 fecha em 49a.2 |
| 11b · 60 min | Undo, Markdown e atalho · N-092–093, N-304 | IME, seleção de texto, contexto de link e reabertura |
| 12 · 90 min | Referências e backlinks · N-054–055, N-098, N-103–105, N-297 | Retomar pelo ID com título novo. Retirar acesso sem expor origem |
| 13 · 90 min | Arquivo, imagem e PDF · N-059, N-062–063, N-133. N-359 parcial, anexos | Upload sintético com retry e leitura por ACL. Aparência em conjunto fecha em 33 |
| 14a · 90 min | Comentário de página e menções · N-096–097, N-227, N-232 | Autoria humana e dois perfis, replay e ausência de execução automática |
| 14b · 90 min | Primeira Inbox funcional e aviso de menção · N-235, N-316, fechamento N-002. N-353 parcial | Criar discussão por pessoa/agente, ler Inbox e receber aviso único. Provar ciclo documento, base, Inbox e retorno com seleção, ordem e scroll da árvore preservados. N-353 fecha em 35 após moderação em 34 |
| 15 · 90 min | Lixeira de página · N-272–273, N-280, N-354 | Restaurar após troca do pai sem perder revisão, anexo ou URL |

## Fase 2 · Bancos, views e tarefas

| Onda | Fatia e IDs | Prova |
| --- | --- | --- |
| 16 · 90 min | TaskProvider em leitura · N-338–340, N-344 | Ctx atestado, filtros, cursores, permissão e referência opaca |
| 17a · 90 min | TaskProvider em escrita · N-341–342, N-345 | Replay e conflito, provider externo fake verificado/desconectado |
| 17b · 60 min | Comentário no provedor · N-343 | Aplicar precondição no contexto atestado conforme MODELO. Via registry provar ausente, vencida, válida, replay após commit, perfil Hermes, externo desconectado e externo verificado sem suporte condicional. Levar a decisão registrada à integração |
| 18 · 90 min | Base em página e view vinculada · N-056–057, N-079, N-106–110, N-349 | Montar fonte em página livre e tarefa, com mesmas linhas nas duas. Repetir pela API de agente |
| 19a · 90 min | Consolidar peek de tabela e configuração · N-118–119 parciais, N-120 | Regressão do retorno à linha de 01. Provar central no fallback, foco, Back, página inteira e reload da escolha. N-118–119 fecham em 25 após layouts reais |
| 19b · 90 min | Ciclo de views · N-111–112, N-369–371. N-351 parcial | Expandir base na lateral, copiar link estável, reordenar e duplicar. Excluir ativa seleciona vizinha. A última produz fallback preservando linhas |
| 20a · 90 min | Tipos simples e esquema · N-124–129, N-134, N-148–150. N-350 parcial | Edição real de checkbox falso na célula genérica, revisão concorrente e conversão sem perda |
| 20b · 90 min | Status, datas e pessoas · N-130–132 | Grupo de status, data civil/instante e escolha de perfil Hermes |
| 20c · 90 min | Base de tarefas · N-364 | Mapear Status/Pessoa/Data, desfazer e refazer preservando IDs e histórico. Conectar fonte habilitada ao gestor existente |
| 20d · 90 min | Minhas tarefas · N-365–366, fechamento N-015 | Duas bases, dois perfis, um viewer, montagem duplicada e edição na origem com ID e revisão estáveis |
| 21 · 90 min | Grid e edição inline · N-152–156, N-193 | Fixture de 50 linhas, deltas, largura e persistência do foco, medição P0 do grid conforme UX |
| 22 · 90 min | Filtros, ordenação e ferramentas de view · N-183–188, N-192, N-410. Fechamento N-351 | AST de três níveis e rejeição do quarto. UI/agente/linked view concordam. Dois atores com ordenação própria e promoção revisada. Provar ciclo de 19b pela API |
| 22b · 60 min | Apresentação pessoal das abas · N-411 | Dois atores e duas bases. Texto/ícone/ambos sobrevive ao reload e nome acessível continua após alternar |
| 23 · 90 min | Quadro, lista e agrupamento · N-159–163, N-189–191. N-118 parcial | Arraste e modo mover por teclado, com restauração ao conflitar. Verificar peek lateral nos dois layouts |
| 24 · 90 min | Calendário e edição de data · N-164–166. N-119 parcial | Trocar mês/semana, validar data, fuso e peek central. Skeleton sem animação em preferência reduzida |
| 25 · 120 min | Linha do tempo e galeria · N-167–171, fechamento N-118–119 | Testar zoom, mídia e intervalos. Validar peek lateral na timeline, central na galeria, fallback estreito, filtros e foco. Skeleton timeline estático em movimento reduzido. Regressão dos layouts anteriores |
| 26 · 90 min | Campo de contato, autoria e operações de linha · N-121–122, N-135–137, N-141–144, N-146 | Seleção em lote, autoria da última edição e série única |
| 27a · 90 min | Fontes e montagens · N-114–115, N-117, N-372 | Backfill repetível. Criar fonte local e montar segunda fonte com registros e ACL independentes |
| 27b · 90 min | Desvincular e arquivar · N-373, N-375 | Remover último vínculo sem apagar, arquivar origem e conferir outras montagens antes e depois de restaurar |
| 27c · 90 min | Mover fonte · N-374 | Mover com/sem views, destino página livre e contêiner, preservar IDs/ACL e conferir permissões com agente |
| 28 · 90 min | Relações e cardinalidade · N-138, N-201–204 | Atualizar inversa na transação e ocultar título restrito |
| 29 · 90 min | Subitens · N-195–197 | Mover filho usando árvore e grid, sem ciclo e sem perder corpo |
| 30a · 90 min | Dependências e reprogramação · N-198–200 | Preview de deslocamento, validar ciclo e testar datas de descendentes |
| 30b · 90 min | Sprints · N-367–368 | Iniciar e concluir com as três escolhas de destino para incompletas, conflito/replay e histórico no mesmo ID |
| 31 · 90 min | Bloqueio e lixeira de linha/esquema · N-031, N-116, N-277–278. Fechamento N-350 | Restaurar valores, bloquear schema e conferir mutações de fontes, registros e schema pela API de agente |
| 32 · 90 min | Preenchimento de grid e cálculo · N-157–158, N-394 | Colagem, expansão e agregação autorizada. Mod+R no grid e precedência do host fora do grid ou com edição ativa |
| 33 · 90 min | Aparência e layout de registro · N-123, N-292–296, N-299. N-291 em regressão e fechamento N-359 | Captura de tema, densidade e capa própria com leitura legada. Comandos de anexos/aparência via pessoa e agente |

## Fase 3 · Colaboração e resiliência

| Onda | Fatia e IDs | Prova |
| --- | --- | --- |
| 34 · 90 min | Threads, âncoras e moderação · N-228–231, N-233, N-238. N-353 parcial | Resolver e reabrir por agente com revisão. Mover bloco preserva âncora |
| 34b · 90 min | Propor edição · N-376 | Proposta ACL em página desbloqueada, conteúdo publicado estável, modos bloqueados e API de agente |
| 34c · 90 min | Decidir e discutir sugestão · N-377–378 | Aceitar/rejeitar, conflito, thread, aviso único e captura de autoria distinta |
| 35 · 90 min | Ações e filtros da inbox · N-236–237, N-239–240, N-319, N-322. Fechamento N-353 | Bulk idempotente, duas sessões e contagem por principal. Provar ciclo de discussão/inbox de 14b e 34 com dois perfis |
| 36 · 90 min | Atividade, presença e eventos · N-234, N-327–328, N-363 | Cursores, reconnect, revogação e rascunho ativo |
| 36b · 90 min | Analytics e privacidade · N-391–392 | Totais e únicas, dedupe, retenção 90 dias, permissão e opt-out por pessoa |
| 37 · 90 min | Busca avançada e no corpo · N-243–246. Fechamento N-346 | Snippets, ranking e filtros com ACL antes de seleção. Mesma consulta por agente e usuário |
| 38 · 90 min | Teamspaces e grupos · N-256, N-265–266, N-269–270. N-264 em regressão | Área aberta, associação e principal agente, sem acesso cruzado |
| 39 · 90 min | Convites e áreas restritas · N-254–255, N-267–268, N-271. Fechamento N-352 | Convidado limitado, membro, recuperação de arquivo e agente administrando área e ACL com capacidades distintas |
| 40a · 120 min | Grants de linha · N-258 | No SHA integrado, testar regra Pessoa/Criado por por fonte, CRUD por agente, quatro níveis, maior grant, linha própria por link/Inbox e base inacessível. Provar montagem autorizada, troca de responsável, reautorização e conflito/retry |
| 40a.2 · 90 min | ACL de propriedade · N-381–383 | Separar definição, valor/célula e schema. Testar duas exceções, coluna Pessoa, título, fonte sem edição, wiki, 21ª propriedade, montagem, concorrência e efeito mobile |
| 40b · 90 min | Simulação e derivados · N-384, N-262 parcial | Simular por ator/linha. Aquecer caches com dois atores, revogar linha e Status em casos separados, comparar leitura direta/UI/agente e invalidar view, busca, agregado e eventos. Usar DTO sintético de export nesta fatia. Fórmula completa na 55c, gráfico na 56c e export na 60b |
| 41 · 90 min | Biblioteca e personalização lateral · N-017–021. Fechamento N-358 | Aba pessoal, view fixada, Mais cursorizado, limite por seção, ator e reload, foco de retorno. Agente delegado publica padrão. Perfil vizinho é negado e personalização existente sobrevive até reset |
| 41b · 90 min | Catálogo de predefinições · N-417 | Administrador e agente delegado publicam ordem e modos padrão/opcional. Membro adota e restaura, mantém a última aba e não interfere em preferências de terceiros |
| 42 · 90 min | Histórico e restauração · N-274–276, N-279, N-397 | Ler e pré-visualizar com agente, revogar grant, restaurar nova revisão e confirmar ACL vigente sem recuperar o grant |
| 43 · 90 min | Datas, lembretes e preferências por página · N-099–100, N-318, N-320, N-323 | Relógio fake, cancelamento, fuso e dedupe |
| 44 · 90 min | Canais de notificação · N-317, N-321 | Fakes de push/e-mail respeitam janela e perfil |
| 45a · 90 min | Mobile de edição e views · N-308–310, N-313 | 390/320 px, teclado virtual, zoom e visualViewport |
| 45b · 90 min | Mobile de navegação, diálogos e ajuda · N-306, N-311–312, N-314–315 | Touch target, modal, link, voltar e criação em tela estreita |
| 45c · 90 min | Atalhos desktop e navegador · N-393, N-416 | Validar ciclo Ctrl+Tab/Shift, fechar, link do título, colar, zoom, última aba, Command Search remapeado e ações equivalentes no navegador |
| 46 · 90 min | Paginação e virtualização · N-324–325, N-334 | Instanciar fixture grande do protocolo UX, provar latências p95, limite de DOM, 1.000 IDs sem truncamento, foco/scroll estáveis e atualização remota |
| 47a · 90 min | Download offline · N-330–331, N-388 | Cache só apps instalados. Pai, filha, linhas 1–50, seleção da linha 51 e anexo em dois dispositivos |
| 47b · 90 min | Fila offline e conflitos · N-329, N-332, N-389 | Dois commits em blocos distintos preservam ambos. Alteração no mesmo bloco ou de estrutura gera conflito. Criar filha offline, reaplicar texto com ACL e revisões, preservar rascunho autorizado e provar replay após reconexão |
| 47c · 60 min | Purge e reconexão · N-333 | Revogar após download, reconectar antes de liberar cache, checar nenhum replay, logout/troca remove partição |
| 47d · 90 min | Gerenciar downloads e seleção automática · N-408–409 | Pesquisar, abrir e remover, diferenciar manual/automático, desligar, testar cópia exclusivamente automática e ambas as origens, dois dispositivos e troca de ator |

## Fase 4 · Recursos avançados e interoperabilidade

| Onda | Fatia e IDs | Prova |
| --- | --- | --- |
| 48 · 90 min | Conversão e cópia de páginas e bases · N-029, N-032–033, N-113 | IDs novos, links remapeados e destino autorizado |
| 49a · 90 min | Tabela simples, callout e código · N-046–049 | Roundtrip, fallback e código legível |
| 49a.2 · 60 min | Equação de bloco e inline · N-050, N-089 | Fechar edição TeX, fallback acessível e roundtrip. Regressão de marcas de 11a |
| 49b · 90 min | Colunas, orientação e leitura · N-051–053, N-094–095, N-298 | Ordem semântica em mobile, RTL e títulos navegáveis |
| 50a · 90 min | Vídeo, áudio e bookmarks · N-060–061, N-064–065, N-102 | Preview e fallback com fonte fake |
| 50b · 90 min | Previews e nota de reunião ligada · N-066–068 | Previews fake e nota anexada pelo editor. Ler resumo, transcrição e mídia separadamente. Vazar zero dados após revogar uma variante |
| 50c · 90 min | Arquivar reunião e gerenciar índice · N-406 | Vincular nota a base autorizada, listar pelo agente, trocar destino com revisão e preservar referência/ACL |
| 50d · 90 min | Captura sintética de reunião · N-407 | Serviço Office fake com consentimento, pausa, retomada e falha parcial. Provar UI/API e autoria do perfil |
| 51 · 90 min | Transferir e sincronizar blocos · N-058, N-069, N-077–078, N-080, N-380 | HTML, Markdown, IDs e sincronização. Preservar payload experimental, fallback e reexportação |
| 51b · 90 min | Criar e operar abas de conteúdo · N-398–399 | Fixture com duas abas, teclado e foco de volta, alteração de ícone/nome, reordenação, remoção recuperável e edição por agente |
| 51c · 90 min | Apresentar página · N-401 | Três seções, abrir pela página e pelo segundo bloco, validar título/ícone, setas, Escape e projeção autorizada |
| 51d · 90 min | Importar e reexportar abas · N-400 parcial | Nesta fatia validar o roundtrip do esquema canônico com fixture sintética. Retestar o importador de pacote em 59b |
| 52 · 90 min | Templates de página e banco · N-210–213, fechamento N-030 | Aplicar versão e default, job de repetição sem duplicar, abrir template no vazio e ocultar CTA ao preencher |
| 53 · 90 min | Botões e efeitos · N-145, N-214–217, N-355 | Efeitos com preview e auditoria, operação equivalente por agente |
| 54a · 90 min | Origem, criação e edição · N-218–219, N-222 | Criação direta e por botão disparam. Automação e template recorrente não disparam, mesmo em cascata acíclica |
| 54a.2 · 90 min | Composição e recorrência · N-220–221 | Relógio fake. Qualquer e Todos com revisões distintas, 2 s, 3 s, fora da janela, mudança de versão e replay de um único evento. Recorrência, fuso e combinações proibidas |
| 54b · 90 min | Editor de automação e retries · N-223–226, N-356 | Falha por efeito e webhook fake, sem efeito repetido |
| 55a · 90 min | Rollup por relação · N-139, N-205 | Mostrar originais/únicos, ficar indisponível após revogação. Validar recálculo por valor e vínculo |
| 55a.2 · 90 min | Agregações tipadas de rollup · N-206 | Mediana par, vazio/zero/falso, datas e percentuais com as fixtures do modelo |
| 55b · 120 min | AST escalar, dependências e limites · N-140, N-207, N-209 | Precedência, curto-circuito, profundidade 15/16, ciclo e rollup de rollup |
| 55c · 90 min | Fórmulas de listas, relações e escopo · N-395 | filter/current, let/lets, Pessoa, índice e outro schema. Aquecer cache, invalidar linha ou Status em execuções distintas e provar UI/agente/derivados. Remoção legítima mantém fórmula 2 e altera Count all de 3 para 2 |
| 55d · 90 min | Fórmulas temporais e editor · N-208, N-396 | Relógio/fuso fixos, intervalo e diagnóstico de formato, sugestão de campo e preview autorizado |
| 55e · 90 min | IA de propriedade e bloco · N-151, N-379 | Provedor fake, autorização da entrada e confirmação do resultado com autoria, replay e preservação do conteúdo anterior |
| 56a · 90 min | Pipeline de gráfico · N-172–175 | Agregados autorizados, quatro representações e alternativa tabular |
| 56b · 60 min | Detalhamento e cor condicional · N-179, N-194 | Clique filtra linhas autorizadas, estados legíveis sem cor |
| 56c · 90 min | Séries e saídas do gráfico · N-412–413. N-262 em regressão | Agrupar/empilhar, comparar PNG/SVG com tabela e drilldown, ator restrito recebe só sua projeção, Android sem ação de exportar |
| 57a · 90 min | Criar formulário na fonte · N-081, N-176, N-180, N-387 | Validação, ramificação, preview e encaminhamento da montagem para a fonte proprietária |
| 57b · 60 min | Feed · N-182 | Abrir registros a partir da prévia do conteúdo e manter filtros e paginação |
| 57c · 90 min | Distribuir formulário e resposta · N-385–386 | Fechar envio em sessão aberta, visitante público não lê a base e respondente identificado acessa apenas sua linha, com replay |
| 57d · 90 min | Configurar confirmação e cópia · N-414–415 | Botão, preview, erro e sucesso só após commit. Simular timeout e retry, com uma linha, um recibo e um envio fake |
| 58a · 90 min | Mapa e Lugar · N-147, N-177 | Geocodificação fake, pins autorizados e lista equivalente |
| 58b · 90 min | Dashboard · N-178, N-181 | Reordenar widgets por teclado e preservar ACL de cada fonte |
| 59a · 90 min | Importar Markdown e CSV · N-281–283 | Preview, merge explícito e autenticação de destino |
| 59b · 90 min | Importar HTML e Notion · N-284–285, fechamento N-400 | Registrar SHA e integração de R01 ou cobrir caminho equivalente sem reutilização. Pacote sintético inclui anexos e abas. Provar mapa de IDs, âncoras e retry |
| 60a · 90 min | Exportar Markdown/CSV e HTML · N-287, N-289. N-357 parcial | Roundtrip e estado/download autorizado por job. Fechamento em 60b após provas de importação e exportação |
| 60b · 90 min | Exportar PDF e área · N-288, N-290. Fechamento N-262 e N-357 | Lote ACL-filtrado, progresso e download temporário. Repetir jobs por agente com ACL e revisão. Revalidar revogação em fórmulas, gráficos, busca, export e eventos |
| 60c · 90 min | Adaptadores adicionais · N-286 | Fazer um formato por rodada com casos sintéticos |
| 61a · 90 min | Publicação revogável · N-259–260, N-263 | Expiração, despublicação e cache após revogação |
| 61b · 90 min | Wiki e responsáveis · N-402–403 | Converter e desfazer com Início/Todas/Minhas. Transferir propriedade por agente e preservar ACL e IDs |
| 61b.2 · 90 min | Verificação de páginas e bases · N-034, N-404–405 | Verificar, revogar e disparar expiração única, publicar selo na busca/menção ACL-filtrada e testar página avulsa, wiki e propriedade em base |
| 61c · 90 min | Busca semântica · N-248 | Fake de recuperação conserva autoria, ACL e origem |
| 62 · 90 min | Regressão da matriz de agentes · N-362 | Consolidar provas UI/API das ondas, com perfis distintos, provedores fake e testes de replay, concorrência e revogação |

## Gate obrigatório de cada rodada e da integração

- Rode `npm run check`, `npm run check:office3d`, `node scripts/check-agent-context.mjs`, testes DOM/Node relevantes e `.venv/bin/python -m unittest discover -s backend -t . -p 'test_*.py'`. Para mudança no editor, gere `npm run build:task-editor` e exercite a fixture com o bundle.
- Em falha preexistente, registre comando, SHA da base intacta, resultado da reprodução e impacto em `notes/modulos/notion/`. Encaminhe a lacuna de comentário/revisão descrita em [Modelo](MODELO.md#contrato-dos-provedores-e-lacuna-de-revisão) à integração.
- Capture UX em fixtures Doers, com marca e ícones próprios. Arquivos de referência permanecem na pesquisa. Registre o primeiro caminho de UI e os IDs da próxima rodada.
