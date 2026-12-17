# Recarga administrativa de configuração de um runtime já ativo

Uma edição em `config/runtime.env` só chega ao ambiente do container quando ele é recriado. O gateway pode reler `home/.env` ao vivo. Se a configuração exige mudar os dois ambientes, prepare cópias encenadas e aplique a troca com o runtime parado.

`config_reload.py` é um wrapper operacional externo, root-owned em `/srv/doers/tenants/gustavo/ops/config_reload.py`, que reutiliza o transporte já revisado. O fluxo comum observa políticas resumidas. Com `--staged`, o wrapper também valida, copia e guarda os arquivos privados de configuração. O Docker inspect é projetado sem `Config.Env`.

O wrapper aceita `--tenant <slug>` com `gustavo` como padrão. Um slug
desconhecido é recusado antes de abrir a janela ou alterar estado. Instale-o
na pasta `ops` junto de `transport_update.py`, `native_whatsapp_migrate.py`,
`verify_native_whatsapp.py`, `tenant_profile.py` e da pasta
`profiles/` do catálogo público revisado. Mantenha todos sob propriedade do
root e sem escrita pelo usuário do tenant. Para Gustavo, a recarga usa o
updater já fixado. Nos demais perfis, usa o updater do release de
provisionamento revisado em `ROOT/release`, também protegido contra escrita do
tenant. O worker e o cleanup recebem o mesmo `--tenant` do wrapper.

Sem flags, só observa estado/policies. A janela é iniciada somente após revisão e autorização do operador root, com:

```sh
python3 /srv/doers/tenants/gustavo/ops/config_reload.py --tenant gustavo --apply --reload-config
```

O guardian transient systemd limita o worker a 180 s no fluxo comum e a 360 s com arquivos encenados. Ele repete `--cleanup JOURNAL` via `ExecStopPost` após término ou SIGKILL. O journal com modo 600 fica em `private-updates/config-reload-NONCE/` com modo 700. A recarga fecha admissões do painel nos sockets do tenant, aplica DROP temporário nas duas direções da subnet própria e exige zero trabalho e fila vazia, com metadados da sessão estáveis por três observações. Depois usa `systemctl stop` sem logout e `docker compose create --force-recreate runtime`, preservando a imagem exata e todos os binds e dados. `systemctl start` inicia a nova instância. O bloqueio de rede sai depois de confirmar o novo container em execução com a imagem aprovada.

Sucesso exige health, gateway/WhatsApp conectados na sessão própria, policies iguais e `connection_setup.configured=true` pelo protocolo privado do catálogo. Essa consulta pode ler o catálogo Composio com a chave própria do projeto; não cria consentimento OAuth externo nem envia mensagens. O wrapper nunca imprime a resposta integral ou qualquer chave.

No fluxo comum, o cleanup remove o bloqueio de rede e mantém as admissões já fechadas até concluir a recuperação. Se a recarga parou intencionalmente o serviço e ele está inativo ou falho, o cleanup tenta iniciá-lo. Um serviço ativo, iniciando ou de estado desconhecido fica para acompanhamento do operador. No modo somente-env, o helper administrativo mantém a responsabilidade pela configuração e pelos backups.

## Configuração encenada

Use o [roteiro de migração](NATIVE-WHATSAPP-MIGRATION.md) para preparar o diretório e revisar o diff. Passe o caminho relativo ao tenant com `--staged private-updates/native-whatsapp-NONCE`. O verificador testa os arquivos encenados e a imagem antes do fechamento de admissões. A recarga também confere os hashes do encenamento e dos arquivos vivos para detectar um plano desatualizado.

O wrapper consulta o `ExecStartPre` efetivo da unit, incluindo os drop-ins.
Exige pelo menos uma chamada direta ao verificador pelo Python e confere
todas as chamadas a `verify_native_whatsapp.py`. Cada arquivo precisa ser
regular, de propriedade do root, sem symlink ou permissão de escrita para
grupo ou outros, e ter bytes idênticos ao verificador revisado da recarga.
Cada interpretador precisa importar PyYAML em modo isolado. A recarga também
executa cada verificador efetivo contra os arquivos encenados e a imagem
selecionada. A abertura da janela e o worker repetem a validação antes de
fechar admissões.

O worker confirma a parada do serviço e do container, guarda o conjunto anterior em `original/` ao lado do journal e troca cada arquivo por renomeação atômica, mantendo dono e modo. A recarga compara a política do novo container com a política encenada, incluindo o valor de allow-all no arquivo. Se a subida falhar ou expirar, o guardian pode restaurar o backup e recriar a instância anterior. Se a nova instância estiver ativa, a restauração só avança depois de fechar entradas e confirmar que ela está ociosa. Serviço ocupado ou de estado desconhecido exige acompanhamento do operador.

### Recusas do pré-check encenado

Uma falha é reportada sem saída do verificador, caminhos privados, conteúdo de
arquivo ou números de telefone. Os códigos abaixo levam o prefixo
`staged_preflight_failed:`.

- `systemd_precheck_not_native_ready`
- `systemd_precheck_missing`
- `precheck_python_missing_pyyaml`
- `live_config_changed_since_staging`
- `staged_config_is_not_native`
- `staged_config_changed_during_preflight`
- `stage_invalid`
- `verifier_rejected`
- `verifier_timeout`
- `policy_snapshot_failed`

Execute a observação com `--staged` antes de autorizar a janela e exija
`systemd_precheck_ready: true`. Se o pré-check falhar, a observação retorna
`systemd_precheck_ready: false`, apresenta o código completo em
`staged_preflight_error` e encerra com status 1.

Antes da janela, a observação lista as rotinas habilitadas e seus horários em `scheduled_cron`. Escolha um intervalo entre os disparos e inclua `--allow-scheduled-cron-window` quando houver rotinas habilitadas. A autorização permite a janela com agendamentos existentes. O guard continua recusando rotinas em andamento ou cujo horário já venceu.

## Imagem-alvo opcional na mesma janela

Quando a configuração precisa de uma correção de código já aprovada, a mesma janela pode receber explicitamente `--target-image TAG --target-image-id sha256:ID --source-release ROOT/releases/SHA40 --commit SHA40`. Os quatro argumentos são obrigatórios em conjunto. O wrapper confere o manifesto Git do export, a identidade imutável da imagem nomeada e os hashes de todos os arquivos backend/deploy dentro da imagem em container descartável sem rede. A verificação repete antes de fechar admissões. Não usa `updater.apply`, cujo preflight simples recusa corretamente o WhatsApp ainda conectado.

O journal registra a imagem original e marca a intenção antes de alterar `TENANT_IMAGE` em `compose.env`. A instância nova precisa usar o ID exato aprovado. Sem `--staged`, a recuperação de imagem só ocorre se o serviço estiver inativo ou falho após uma parada intencional. Com `--staged`, o mesmo backup restaura a configuração e a recarga volta à imagem original se a janela permitir recuperar o serviço. O cleanup tenta restaurar a ACL mesmo se a recuperação falhar.


## Identidade do bridge nativo

O Hermes pode executar o bridge em `/opt/hermes/scripts/whatsapp-bridge/bridge.js` ou na cópia nativa exata `/tenant/home/scripts/whatsapp-bridge/bridge.js`. O probe aceita somente esses dois destinos, rejeita symlinks e compara todos os arquivos fora de `node_modules` com a árvore confiável da imagem. Também exige o executável Node próprio, argv0, flags exatas de porta 3000/sessão própria, modo `bot` ou `self-chat`, UID 22001 e fingerprint do processo. Não existe aceitação por prefixo genérico do home.

Uma mudança autorizada de modo usa `--expected-whatsapp-mode bot` (ou `self-chat`). O modo efetivo do processo novo precisa corresponder antes de declarar sucesso. O operador prepara `WHATSAPP_MODE` nos dois ambientes privados do tenant; o wrapper continua sem ler ou escrever suas credenciais.

Entrada aberta de DMs e grupos, quando escolhida pelo titular, exige também `--allow-open-whatsapp`. Sem essa flag, o guard continua recusando policies abertas. A autorização é persistida no journal privado e aplicada às verificações antes e depois da recarga; não altera a política por conta própria. As contagens das allowlists permanecem no snapshot, sem registrar identidades. Em 16/11/2026 o titular pediu explicitamente que os agentes pudessem responder em qualquer conversa ou grupo em que fossem colocados.

`--allow-scheduled-cron-window` consulta o trabalho ativo de todo o gateway pelo socket nativo, usando o PID registrado e a identidade do processo que atende o socket. O comando exige contagem zero e lista vazia antes de fechar a entrada e durante a drenagem. A consulta atual pode substituir apenas uma contagem antiga sem unidades de trabalho explícitas. As verificações de estado, frescor, API, filas e próximas rotinas permanecem obrigatórias.

## Ativação verificada

Em 16/11/2026, o operador executou a recarga para o código `c08a111164091bfce541b21e1253167efe59f371`, mantendo a sessão WhatsApp. O guardian encerrou com sucesso em 36,728s; a nova instância confirmou `integration_setup=true`, gateway/WhatsApp conectados e nenhuma mensagem de teste enviada. A conferência posterior confirmou remoção das regras temporárias, ACL original restaurada e os cinco serviços residentes sem mudança. O catálogo real e a UI foram validados sem concluir consentimento OAuth de ferramenta.
