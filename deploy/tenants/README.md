# Runtime isolado por organização

Este diretório provisiona a stack Gustavo, independente do runtime Steve existente.
O catálogo não contém paths, credenciais nem IDs reais de organização/agente.

A [base de comunicação](../../notes/agent-communication-baseline.md) de cada
home novo usa Steve por padrão; `--agent-name` e `--organization-name` separam
agente e cliente. O SOUL inclui o corpo completo da skill no slot nativo de
identidade, com limite próprio suficiente para preservar a persona inteira.
Instruções e skill também ficam em arquivos próprios do perfil. Esta base é
reutilizável; rede, UID e units do bootstrap histórico abaixo continuam específicos.

Novas organizações devem cumprir o [gate de provisionamento Composio](COMPOSIO-ONBOARDING.md) antes da ativação: `pending` bloqueia conclusão; somente `ready` libera a etapa de deploy. O helper é reutilizável por UUID e tenant root; o bootstrap histórico abaixo continua específico de Gustavo. Esta regra de onboarding ainda depende da instalação e autorização administrativa em produção.

1. Prepare um release privado com `backend/` e `deploy/tenants/`. Execute `bootstrap.py --organization-id UUID --agent-id UUID --root /srv/doers/tenants/gustavo` somente em um home novo. Um home já configurado é recusado. Os UUIDs vêm do catálogo autorizado; não versione os bindings gerados.
2. Construa `Dockerfile` usando como contexto o diretório privado que contém `runtime/` e `release/`. As únicas cópias do runtime anterior são fonte e dependências imutáveis. `.env`, auth, sessões, memória, bancos e `.pth` de instalação editável são excluídos. `Dockerfile.release` recebe a imagem base por `TENANT_BASE_IMAGE` e atualiza o código sem clonar estado.
3. Instale `doers-gustavo.tmpfiles.conf` em `/etc/tmpfiles.d/doers-gustavo.conf` e a unit em `/etc/systemd/system/`. `firewall.sh` cria somente a chain dedicada, dois jumps por origem e os diretórios exclusivos. Não substitui regras de outros serviços. A unit deve ser o supervisor: Compose usa `restart: "no"` para não iniciar antes do firewall após reboot.
4. Execute `smoke.py --organization-id UUID --agent-id UUID` como UID999:GID987; execute `isolation_smoke.py` dentro do container como UID22001:GID987. O script `whatsapp_smoke.py` exige autorização explícita: inicia um QR novo, confere PNG/expiração sem imprimir ou salvar seu conteúdo e desconecta em `finally`. Ele não escaneia, vincula número ou envia mensagens.

A imagem roda como UID22001:GID987, sem capabilities, sem Docker socket, com raiz somente leitura e limites de 2GiB/1CPU/256 processos. API Hermes e WhatsApp ficam em loopback do namespace, sem portas publicadas. Somente os quatro diretórios de sockets são compartilhados com o painel; home, configuração e SQLite permanecem privados.

O broker atende exclusivamente o par organização/agente e o perfil `default` registrado no provisionamento. Perfis nomeados recusam a integração com 404; não existe fallback para outra identidade. Cada mutação exige ator e chave UUID, com idempotência SQLite. Composio está conectado ao helper real e começa `not_configured` sem uma chave/configuração própria.

WhatsApp inicia somente após `whatsapp_connect`. Um evento de conexão não basta: `/health` precisa confirmar sessão exata e conexão real. Ao confirmar, o broker ativa o adapter apenas no home próprio; SIGUSR1 pede ao Hermes drenagem de turns antes de relançar o gateway. Desconectar desabilita o adapter, exige logout do bridge e resposta `authenticated:false`, encerra o processo e arquiva a sessão sem reutilizá-la. QR expira em 45 segundos e nunca é persistido no banco de idempotência.

## Slack Events (não publicado por padrão)

O supervisor mantém o receptor Slack desligado, inclusive quando existe configuração de Office. Para habilitar a **instalação local** de um tenant já aprovado, o operador cria `config/slack-events.json` fora do Git, em modo `0600`, com exatamente `organization_id`, `agent_id`, `app_id`, `team_id`, `signing_secret` e `office_socket`. O último valor deve ser exatamente `/tenant/sockets/office/broker.sock`. Em seguida define `DOERS_SLACK_EVENTS_MANAGED=1` no `config/runtime.env` privado e reinicia o runtime pela mudança aprovada.

O processo só escuta `127.0.0.1:8662` dentro do namespace do tenant. Este release **não tem reverse proxy, regra de firewall ou rota pública para `/slack/events`**; portanto não recebe tráfego da Slack por si só. A publicação deve ser desenhada e aprovada separadamente, mantendo o proxy no mesmo namespace ou em uma fronteira que preserve o corpo assinado e não amplie o acesso ao socket Office. Não configure URL de Events API nem ligue o opt-in antes de validar a identidade do executor, membership e transporte Hermes no ensaio coordenado.

A geração real de QR e a desconexão foram verificadas sem vincular um telefone. Recebimento/resposta após escanear dependem da autorização humana do WhatsApp e de um provedor próprio. Nenhuma inferência ou mensagem de teste foi executada. A skill e instrução permanente para todos os canais estão instaladas; comportamento de linguagem em inferência ainda não foi exercitado.
