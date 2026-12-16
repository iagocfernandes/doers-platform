# Runtime isolado por organização

Este diretório provisiona um runtime isolado por organização. Cada perfil em
`profiles/` guarda apenas os parâmetros públicos de provisionamento.

A [base de comunicação](../../docs/specs/agent-communication-baseline.md) de cada
home novo usa Steve por padrão; `--agent-name` e `--organization-name` separam
agente e cliente. O SOUL inclui o corpo completo da skill no slot nativo de
identidade, com limite próprio suficiente para preservar a persona inteira.
Instruções e skill também ficam em arquivos próprios do perfil Hermes.

Os comandos que selecionam um perfil aceitam `--tenant <slug>`. Se você omitir
a opção, o padrão é `gustavo`. Um slug ausente de `profiles/` é recusado antes
de qualquer operação de manutenção.

## Preparar um cliente novo

1. Adicione `deploy/tenants/profiles/<slug>.json` seguindo o exemplo fictício abaixo. Use um slug de 2 a 31 caracteres que comece com letra minúscula e tenha apenas letras minúsculas ASCII, dígitos e hífens. Escolha UID inteiro a partir de 20000, GID 987 e uma rede `/24` dentro de `172.31.0.0/16`. A validação recusa slugs, UIDs ou sub-redes repetidos. Em hosts com iptables legado, use até 22 caracteres para que o prefixo `DOERS-` caiba no limite da chain. [Implementação do iptables legado](https://android.googlesource.com/platform/external/iptables.git/+/7df66f1c13563cfbab75246b009ce36f69ee4487/iptables/iptables.c).

   ```json
   {
     "slug": "exemplo",
     "uid": 22002,
     "gid": 987,
     "subnet": "172.31.241.0/24",
     "base_image": "doers-exemplo-runtime:v1"
   }
   ```

2. Gere e revise os quatro arquivos localmente. Use um diretório de saída por cliente. A geração é offline e exige `--force` para substituir arquivos existentes.

   ```sh
   tenant_output=$(mktemp -d)
   python3 deploy/tenants/render.py --tenant exemplo --output-dir "$tenant_output"
   ```

### Instalação autorizada no host

1. Prepare um release privado com `backend/` e `deploy/tenants/` em `/srv/doers/tenants/exemplo/release/`. A partir dele, execute `bootstrap.py --tenant exemplo --organization-id UUID --agent-id UUID` para um home novo. Obtenha os UUIDs no catálogo autorizado e mantenha os bindings gerados no host. Um home já configurado é recusado.
2. Construa `release/deploy/tenants/Dockerfile` com o diretório do cliente como contexto, usando `--build-arg TENANT_UID=22002 --build-arg TENANT_GID=987 --build-arg TENANT_USER=doers-exemplo`. O valor de `TENANT_USER` é sempre `doers-<slug>` do perfil selecionado. Use como tag a `base_image` escolhida e configure `TENANT_IMAGE` em `config/compose.env` nesse diretório. O bootstrap reutiliza fonte e dependências do Hermes em uma cópia própria; credenciais, sessões, memória e bancos pertencem ao novo cliente.
3. Coloque o `compose.yml` na raiz do cliente e o `firewall.sh` em `release/deploy/tenants/` dentro dessa raiz. Instale `doers-exemplo.tmpfiles.conf` como `/etc/tmpfiles.d/doers-exemplo.conf` e `doers-exemplo.service` em `/etc/systemd/system/`. Mantenha o firewall renderizado no caminho indicado pela unit. Use a unit como supervisor, pois ela prepara o firewall antes de iniciar o Compose.
4. Cumpra o [gate de provisionamento Composio](COMPOSIO-ONBOARDING.md). Somente `ready` libera a conclusão da ativação pelo procedimento de deploy.
5. Execute `smoke.py --tenant exemplo --organization-id UUID --agent-id UUID` como UID999:GID987. Se o bootstrap usou `--agent-name`, passe o mesmo nome ao smoke. Para inspecionar o registro cron ou executar o preflight de atualização, use `empty_routines.py --tenant exemplo` e `update-runtime.py --tenant exemplo`. O update usa a `base_image` do perfil e recebe um export separado do commit aprovado. Veja as condições operacionais no [roteiro de atualização](UPDATE-RUNTIME.md).

### Compatibilidade com Gustavo

Os quatro scripts mantêm `gustavo` como padrão. O argumento legado
`bootstrap.py --root /srv/doers/tenants/gustavo` segue aceito quando Gustavo é
o tenant selecionado. Os argumentos dos Dockerfiles usam `doers-gustavo` e
UID22001:GID987 por padrão. A suíte compara o Compose, firewall, tmpfiles e
unit renderizados com os quatro arquivos históricos deste diretório.

Para Gustavo, execute `isolation_smoke.py` no container como UID22001:GID987.
O `whatsapp_smoke.py` usa o socket de integração do tenant selecionado e exige
autorização explícita. Exemplo para Gustavo:

```sh
python3 deploy/tenants/whatsapp_smoke.py --tenant gustavo \
  --organization-id UUID --agent-id UUID
```

Ele inicia um QR novo, confere PNG e expiração sem imprimir ou salvar o
conteúdo e desconecta em `finally`. O opt-in administrativo, quando previsto
pela janela aprovada, usa a mesma seleção explícita:

```sh
python3 deploy/tenants/enroll_whatsapp_access.py \
  --tenant gustavo --commit SHA40 --image-id sha256:ID
```

Acrescente `--apply` somente após a revisão root da imagem.

A imagem roda com UID/GID do perfil, sem capabilities, sem Docker socket, com
raiz somente leitura e limites de 2GiB/1CPU/256 processos. API Hermes e WhatsApp
ficam em loopback do namespace, sem portas publicadas. O painel acessa os sockets
autorizados. Home, configuração e SQLite permanecem privados.

O broker atende exclusivamente o par organização/agente e o perfil `default` registrado no provisionamento. Perfis nomeados recusam a integração com 404; não existe fallback para outra identidade. Cada mutação exige ator e chave UUID, com idempotência SQLite. Composio está conectado ao helper real e começa `not_configured` sem uma chave/configuração própria.

WhatsApp inicia somente após `whatsapp_connect`. Um evento de conexão não basta: `/health` precisa confirmar sessão exata e conexão real. Ao confirmar, o broker ativa o adapter apenas no home próprio; SIGUSR1 pede ao Hermes drenagem de turns antes de relançar o gateway. Desconectar desabilita o adapter, exige logout do bridge e resposta `authenticated:false`, encerra o processo e arquiva a sessão sem reutilizá-la. QR expira em 45 segundos e nunca é persistido no banco de idempotência.

A geração real de QR e a desconexão foram verificadas sem vincular um telefone. Recebimento/resposta após escanear dependem da autorização humana do WhatsApp e de um provedor próprio. Nenhuma inferência ou mensagem de teste foi executada. A skill e instrução permanente para todos os canais estão instaladas; comportamento de linguagem em inferência ainda não foi exercitado.
