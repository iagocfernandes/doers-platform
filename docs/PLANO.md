# Plano de desenvolvimento da plataforma Doers

Fonte única do que vem a seguir. O porquê de cada escolha fica em
[decisoes/decisoes-plataforma.md](decisoes/decisoes-plataforma.md), item 17.
Atualize este arquivo no mesmo PR que muda o estado de um marco.

Aprovado pelo titular em 17/12/2026.

## Meta do ciclo

**Teste controlado do app com quatro organizações: Doers, Gustavo, Fazenda do
João e Todo Dia Energia (TDE).** A Doers entra primeiro, como primeiro
cliente. As outras três entram juntas quando a Doers fechar a semana dela. A
Econtabi fica de fora. O próximo bloco de produto (item 15: agente principal e
skills) fica para depois.

**Pronto quando**, para cada organização: uma semana operando o agente só
pelo app, sem terminal, SSH ou edição manual de arquivo, fechando sem nenhuma
issue `uso-interno` de prioridade alta aberta. Na Doers, a semana é do
titular com o Steve; depois entra o resto do time.

## O que o app precisa cobrir, em ordem

1. Conversar com o agente pelo painel de forma confiável.
2. Ver e ajustar memória, rotinas e processos do agente.
3. Usar Trabalho (tarefas e páginas) no dia a dia do time.
4. O assistente lateral propor e aplicar mudanças.
5. Canais (WhatsApp e outros) e integrações funcionando para o agente.

Fora do ciclo: Escritório 3D e avatares, módulos congelados, item 15.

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

## Como o trabalho anda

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

## Pendências do titular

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

