# Recarga administrativa de configuração de um runtime já ativo

Uma gravação atômica autorizada em `config/runtime.env` pode ser preparada enquanto o runtime existente continua funcionando: ela não altera `os.environ` de processos já iniciados. A ativação exige recriar o container. Isso difere do bootstrap de um tenant novo, em que ainda não há serviço em execução.

`config_reload.py` é um wrapper operacional externo, root-owned em `/srv/doers/tenants/gustavo/ops/config_reload.py`, que reutiliza o transporte já revisado. Não lê/escreve runtime.env ou valores de credenciais; não recebe parâmetro de chave, não usa a chave administrativa da organização e não chama `updater.apply`. O Docker inspect é projetado sem `Config.Env`.

O wrapper aceita `--tenant <slug>` com `gustavo` como padrão. Um slug
desconhecido é recusado antes de abrir a janela ou alterar estado. Instale-o
na pasta `ops` junto de `transport_update.py`, `tenant_profile.py` e da pasta
`profiles/` do catálogo público revisado. Mantenha todos sob propriedade do
root e sem escrita pelo usuário do tenant. Para Gustavo, a recarga usa o
updater já fixado. Nos demais perfis, usa o updater do release de
provisionamento revisado em `ROOT/release`, também protegido contra escrita do
tenant. O worker e o cleanup recebem o mesmo `--tenant` do wrapper.

Sem flags, só observa estado/policies. A janela é iniciada somente após revisão e autorização do operador root, com:

```sh
python3 /srv/doers/tenants/gustavo/ops/config_reload.py --tenant gustavo --apply --reload-config
```

O guardian transient systemd limita o worker a180s e repete `--cleanup JOURNAL` via `ExecStopPost` após término/SIGKILL. O journal privado600 fica em `private-updates/config-reload-NONCE/` sob diretório700. A recarga fecha admissões UID999 só dos sockets Gustavo, aplica DROP temporário nas duas direções só da subnet própria e exige zero trabalho/fila/metadata estável por três observações. Depois usa `systemctl stop` nativo sem logout e `docker compose create --force-recreate runtime`, preservando a imagem exata e todos os binds/dados. `systemctl start` inicia a nova instância com o env preparado. O bloqueio de rede só é removido após comprovar ID de container novo, imagem idêntica e processo em execução.

Sucesso exige health, gateway/WhatsApp conectados na sessão própria, policies iguais e `connection_setup.configured=true` pelo protocolo privado do catálogo. Essa consulta pode ler o catálogo Composio com a chave própria do projeto; não cria consentimento OAuth externo nem envia mensagens. O wrapper nunca imprime a resposta integral ou qualquer chave.

Em falha, cleanup remove rede e ACL antes de tentar recuperação. Se o serviço foi intencionalmente parado e está inativo/falho, inicia-o sem exigir o snapshot antigo de um gateway já parado. Serviço ativo, iniciando, ocupado ou desconhecido nunca recebe restart do cleanup. Uma parada que ainda termina pode ser reconhecida na repetição do guardian. No modo somente-env, a imagem não sofre rollback porque não há troca de código; a configuração privada preparada permanece responsabilidade do helper administrativo, com seus backups600.

## Imagem-alvo opcional na mesma janela

Quando a configuração precisa de uma correção de código já aprovada, a mesma janela pode receber explicitamente `--target-image TAG --target-image-id sha256:ID --source-release ROOT/releases/SHA40 --commit SHA40`. Os quatro argumentos são obrigatórios em conjunto. O wrapper confere o manifesto Git do export, a identidade imutável da imagem nomeada e os hashes de todos os arquivos backend/deploy dentro da imagem em container descartável sem rede. A verificação repete antes de fechar admissões. Não usa `updater.apply`, cujo preflight simples recusa corretamente o WhatsApp ainda conectado.

O journal registra a imagem original e marca a intenção antes de alterar somente `TENANT_IMAGE` em `compose.env`. `runtime.env` permanece intocado pelo wrapper. A instância nova precisa usar o ID exato aprovado. Em falha, imagem original só é restaurada se o serviço estiver intencionalmente parado/inativo/falho. Um serviço ativo, inclusive saudável e aparentemente ocioso, permanece intacto e exige acompanhamento do operador; não há rollback ativo depois de liberar a barreira de rede. ACL é restaurada em finally mesmo se a recuperação falhar. O env preparado continua sob responsabilidade e backup do helper administrativo.


## Identidade do bridge nativo

O Hermes pode executar o bridge em `/opt/hermes/scripts/whatsapp-bridge/bridge.js` ou na cópia nativa exata `/tenant/home/scripts/whatsapp-bridge/bridge.js`. O probe aceita somente esses dois destinos, rejeita symlinks e compara todos os arquivos fora de `node_modules` com a árvore confiável da imagem. Também exige o executável Node próprio, argv0, flags exatas de porta 3000/sessão própria, modo `bot` ou `self-chat`, UID 22001 e fingerprint do processo. Não existe aceitação por prefixo genérico do home.

Uma mudança autorizada de modo usa `--expected-whatsapp-mode bot` (ou `self-chat`). O modo efetivo do processo novo precisa corresponder antes de declarar sucesso. O operador prepara `WHATSAPP_MODE` nos dois ambientes privados do tenant; o wrapper continua sem ler ou escrever suas credenciais.

Entrada aberta de DMs e grupos, quando escolhida pelo titular, exige também `--allow-open-whatsapp`. Sem essa flag, o guard continua recusando policies abertas. A autorização é persistida no journal privado e aplicada às verificações antes e depois da recarga; não altera a política por conta própria. As contagens das allowlists permanecem no snapshot, sem registrar identidades. Em 16/11/2026 o titular pediu explicitamente que os agentes pudessem responder em qualquer conversa ou grupo em que fossem colocados.

## Ativação verificada

Em 16/11/2026, o operador executou a recarga para o código `c08a111164091bfce541b21e1253167efe59f371`, mantendo a sessão WhatsApp. O guardian encerrou com sucesso em 36,728s; a nova instância confirmou `integration_setup=true`, gateway/WhatsApp conectados e nenhuma mensagem de teste enviada. A conferência posterior confirmou remoção das regras temporárias, ACL original restaurada e os cinco serviços residentes sem mudança. O catálogo real e a UI foram validados sem concluir consentimento OAuth de ferramenta.
