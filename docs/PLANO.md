# Plano de desenvolvimento da plataforma Doers

Fonte única do que vem a seguir. O porquê de cada escolha fica em
[decisoes/decisoes-plataforma.md](decisoes/decisoes-plataforma.md), item 17.
Atualize este arquivo no mesmo PR que muda o estado de um marco.

Aprovado pelo titular em 17/12/2026.

## Meta do ciclo

**A Doers é o primeiro cliente.** O app fica redondo para o time da Doers
operar os próprios agentes por ele. O segundo cliente e o próximo bloco de
produto (item 15: agente principal e skills) ficam para depois.

**Pronto quando:** o titular passa uma semana operando o Steve só pelo app,
sem terminal, SSH ou edição manual de arquivo, e a semana fecha sem nenhuma
issue `uso-interno` de prioridade alta aberta. Depois disso, o resto do time
entra.

## O que o app precisa cobrir, em ordem

1. Conversar com o Steve pelo painel de forma confiável.
2. Ver e ajustar memória, rotinas e processos do agente.
3. Usar Trabalho (tarefas e páginas) no dia a dia do time.
4. O assistente lateral propor e aplicar mudanças.
5. Canais (WhatsApp e outros) e integrações funcionando para o Steve.

Fora do ciclo: Escritório 3D e avatares, módulos congelados, item 15.

## Marcos

| # | Marco | Toca o servidor? | Estado |
| --- | --- | --- | --- |
| 1 | Arrumação do repositório: este plano, testes do assistente e SQL no CI, item 13 atualizado, #73 e #79 fechados, rótulo `uso-interno` | Não | Feito (#85) |
| 2 | Inventário do servidor: cada serviço `doers-*` ativo, de onde vem o código, se está no repositório e se continua | Só leitura | Levantamento feito ([operacao/inventario-servidor.md](operacao/inventario-servidor.md)); faltam as decisões do titular |
| 3 | Backup com restauração testada (`deploy/backup/`), cópia local e depois externa criptografada (B2 ou R2) | Sim | Não começado |
| 4 | Publicação pelo deployer, com monitor e alertas (`deploy/deployer/`, `deploy/monitor/`) | Sim | Não começado |
| 5 | Segurança: `needrestart` só lista; porta 3000 do Steve exige token | Sim | Não começado |
| 6 | Teste nativo da administração dos agentes, fase 1 (`docs/operacao/hermes-agent-admin.md`) | Sim | Não começado |
| 7 | Steve da Doers em container, no mesmo formato dos clientes | Sim | Não começado |
| 8 | Semana de uso pelo titular | Não | Não começado |

Pendente antes de um novo cliente, fora deste ciclo: o bootstrap de tenant
(`deploy/tenants/bootstrap.py`) ainda cria o WhatsApp no modo do overlay. O modo
nativo exige allowlists fechadas com números, que um tenant novo não tem no
bootstrap. Isso pede um desenho da conexão inicial, não só trocar a flag.

## Como o trabalho anda

- **Servidor:** tudo que muda o servidor (marcos 3 a 7 e cada publicação) só
  acontece com o OK do titular na conversa, uma vez por janela. Consultas só de
  leitura não precisam de OK.
- **PRs:** um PR por marco, ou mais de um se o marco for grande, com o pedido na
  descrição. O titular revisa ou autoriza o merge quando o CI passar.
- **Falhas de uso:** cada vez que alguém precisar sair do app, abre uma issue
  com o rótulo `uso-interno` e prioridade alta ou baixa no título
  (`[alta]` ou `[baixa]`).
- **Prazo:** sem data final. Um ponto de controle por semana, registrado abaixo.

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
