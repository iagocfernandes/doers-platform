# Marco 8b: Steve da Doers em container (desenho e decisões pendentes)

Escrito em 17/12/2026. **Este documento ainda não é um procedimento de
janela.** Ele descreve a mudança e lista as decisões que o titular precisa
tomar antes de o agente escrever o código e o passo a passo.

Decisão já registrada (item 17 de `docs/decisoes/decisoes-plataforma.md`): o
Steve da Doers vai para container, porque sem isso o uso interno não testa o
caminho dos clientes.

## Como está hoje (leitura de 17/12)

O Steve roda no host como `steve-staging` (uid 999). Seu home Hermes fica em
`/srv/doers/steve` e o runtime em `/srv/doers/steve-runtime`. Sete serviços do
host trabalham sobre esse home:

| Serviço | Papel |
| --- | --- |
| `steve-gateway` | Gateway Hermes do Steve, com a bridge do WhatsApp em `127.0.0.1:3000` |
| `doers-control` | Broker de controle: memória, rotinas, processos e agentes pelo painel |
| `doers-office` | Office: trabalho, aprovações e ferramentas conectadas |
| `doers-provider-office` | Conexão de provedor de IA do Office |
| `doers-whatsapp-status` | Status do WhatsApp do Steve no painel |
| `doers-whatsapp-native-pairing` e `-activation` | Pareamento e ativação do WhatsApp nativo do Steve |
| `doers-chief-whatsapp-relay` | Relay do WhatsApp do Chief (grupo `steve-staging`) |

## Como ficam os clientes

O Gustavo já segue o formato que o Steve vai usar. Um container por organização
(`deploy/tenants/`), com uid próprio a partir de 22000, rede própria e home em
`/srv/doers/tenants/<slug>/home`. Dentro do container, `supervise.py` sobe os
mesmos brokers que o host tem para o Steve: controle, Office, provedor,
integrações e, quando houver, acesso ao WhatsApp. Os sockets ficam em
`/run/doers-<slug>/…`. O painel encontra cada agente pelos sockets do
`agent-bindings.json`.

## O que a mudança faz

1. **Provisionar o tenant `doers`** com `render.py` e `bootstrap.py`, com perfil
   em `deploy/tenants/profiles/doers.json`, uid novo e sub-rede `/24` própria.
2. **Copiar o home do Steve**, sem mover:
   - `/srv/doers/steve` → `/srv/doers/tenants/doers/home`, com `chown` para o
     uid novo;
   - `/srv/doers/steve` fica intacto para o rollback.
3. **WhatsApp.** Levar a sessão atual para o WhatsApp nativo do tenant, como
   foi feito com o Gustavo (`NATIVE-WHATSAPP-MIGRATION.md`), sem pedir QR de
   novo.
4. **Trocar os sockets do Steve no `agent-bindings.json`** pelos do tenant e
   montar `/run/doers-doers` no painel.
5. **Parar no host** `steve-gateway`, `doers-control`, `doers-office`,
   `doers-provider-office` e os três serviços de WhatsApp do Steve. Eles
   ficam desabilitados, não apagados, até a semana de uso passar.
6. **Mudar o deployer.** Hoje ele reinicia os serviços do host a cada
   publicação. Depois disso, a publicação do painel não reinicia nada no host,
   e os tenants seguem `update-runtime.py`. Tanto `services` quanto
   `protected_services` mudam.
7. **Retirar a regra da porta 3000** (marco 6), que deixa de ter função.

## Decisões para o titular

**D1. Slug e nome.** Recomendado: slug `doers`, usuário `doers-doers`, uid
22003, GID 987. O agente continua "Steve" e a organização continua Doers.

**D2. WhatsApp.** Duas opções:
- recomendado: migrar a sessão atual para o WhatsApp nativo do tenant, como
  no Gustavo, sem novo QR;
- alternativa: parear de novo pelo painel, sem copiar a sessão. É mais simples,
  mas o titular lê o QR e há minutos sem WhatsApp.

**D3. Office e processos em andamento.** Recomendado: fazer a troca com o
Office drenado (sem trabalho em curso), como o deployer já exige. O histórico
de trabalho fica no `actions.sqlite` do host. A pergunta é se o histórico do
Office vai junto para o tenant ou se o tenant começa com Office vazio e o
histórico antigo fica só para consulta. Recomendado: levar o histórico.

**D4. Integrações no privado do titular (relay "Chief").** O
`doers-chief-whatsapp-relay` não é outro agente. Ele dá ao Steve original as
integrações de leitura no privado do titular
(`docs/specs/chief-whatsapp-integrations.md`) e depende de três arquivos do
gateway do Steve, trocados por `deploy/chief_whatsapp_release.py`. Ele só
aceita como par o `MainPID` e o cgroup do `steve-gateway.service` do host.
Manter o gateway antigo ligado só para ele está fora de questão: seriam dois
Steves no mesmo WhatsApp. Opções:
- recomendado: levar a função junto. Os três arquivos entram na imagem do
  tenant `doers`, e o relay passa a conferir o processo do gateway dentro do
  container. Isso exige código novo no relay (identidade do par por
  container, não por unit do host) e testes, antes da janela;
- alternativa: ficar sem essas integrações no privado durante a semana de uso
  e trazê-las de volta depois.

**D5. Ordem.** Recomendado: depois dos marcos 4, 5 e 8a e antes da semana de
uso (marco 9). A semana de uso só conta com o Steve já no container.

## Riscos conhecidos

- **Uid diferente:** todo arquivo do home troca de dono. Um arquivo
  esquecido com uid 999 deixa o Hermes sem permissão de escrita. O
  procedimento confere com `find ! -uid`.
- **Rotinas:** o cron do Hermes passa a rodar no container. As rotinas do
  host não podem disparar junto: o `steve-gateway` do host fica parado.
- **Integrações:** credenciais em `.env` e bindings privados viajam com o home,
  só pelo host e nunca pelo Git.
- **Rollback:** religar os serviços do host e voltar o `agent-bindings.json`.
  O que o Steve fizer no container nesse meio tempo não volta para o home
  antigo.

## Próximo passo

Com D1–D5 respondidas, o agente:
1. abre o PR com o perfil do tenant, a configuração nova do deployer e os
   testes;
2. transforma este documento no procedimento da janela, como os dos marcos
   4 a 8a.
