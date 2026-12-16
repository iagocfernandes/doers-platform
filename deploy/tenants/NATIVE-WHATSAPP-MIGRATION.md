# Migrar um tenant para o WhatsApp nativo

Roteiro para o operador root, após aprovação do titular. Os exemplos usam o
tenant Gustavo, o vínculo já instalado e o perfil Hermes `default`. A migração
mantém a sessão WhatsApp existente. Use o catálogo público de tenants para
escolher o slug e prepare uma janela dedicada de recarga.

## Prepare a sessão do ClickUp

Use as cópias revisadas de `composio_mcp_session.py`, `native_whatsapp_migrate.py`,
`verify_native_whatsapp.py`, `config_reload.py`, `transport_update.py`,
`tenant_profile.py` e `profiles/` na pasta privada `ops/`, sob propriedade
do root. O Python do operador precisa ter PyYAML e, para criar a sessão,
httpx.

Observe primeiro. O comando confirma a presença da conexão e da configuração
de autenticação do ClickUp no SQLite do vínculo, em modo somente leitura. O
SQLite pode atualizar marcas de leitura no arquivo auxiliar `-shm` de um WAL
ativo.

```sh
cd /srv/doers/tenants/gustavo
python3 ops/composio_mcp_session.py --tenant gustavo
```

Com a observação aprovada, crie a sessão como root e guarde o caminho privado
informado. Substitua `NONCE` pelo sufixo exibido.

```sh
python3 ops/composio_mcp_session.py --tenant gustavo --apply
composio_session=private-updates/composio-mcp-NONCE
```

O comando usa a chave de `config/runtime.env`. O diretório 700 contém apenas
`session.json` de root, modo 600. Trate a URL da sessão como dado privado.
Se o resultado for `unknown_session_outcome`, reconcilie a tentativa no
Composio antes de emitir outro POST. A validade e a expiração da sessão
precisam ser confirmadas no ambiente real.

O código exige `id` e `mcp.headers.x-api-key` na resposta. O exemplo público
da API retorna `session_id` e omite os headers. Se esse for o formato usado
pelo projeto, o comando reporta `provider_response_invalid` e o encenamento
com ClickUp fica pendente de revisão do contrato.
[Referência da API de sessões](https://docs.composio.dev/reference/api-reference/tool-router/postToolRouterSession)

## Encene e revise antes do passo 1

Simule e revise o diff com os nomes como aparecem no overlay. O script
consulta a política e o diretório do mesmo escopo em SQLite somente leitura. A
regra aprovada para Gustavo em 11/12/2026 usa só o grupo "Doers & Gustavo" e
`--groups list`: as mesmas três pessoas da DM, com o mesmo acesso, também no
grupo. O titular tira o Steve do Gustavo do grupo "Doers" antes da janela.

```sh
cd /srv/doers/tenants/gustavo
python3 ops/native_whatsapp_migrate.py --tenant gustavo \
  --person 'Iago Amorim' --person Gustavo --person Diego \
  --group 'Doers & Gustavo' --groups list \
  --composio-session "$composio_session"
```

Confirme a DM fechada aos três contatos, um grupo com menção e allow-all
falso: no grupo, só as pessoas da lista de DM são atendidas. `--groups any`
(allow-all verdadeiro) atenderia qualquer participante dos grupos com menção. O diff mostra apenas campos de política e exibe rótulos como
`<número de Iago Amorim>`.

A migração deixa de aplicar permissões por pessoa, `can_send` por grupo,
`public_chat`, rotinas de DM e a rota privada do overlay com ClickUp e cron do
dono. `--composio-session` disponibiliza o ClickUp diretamente nas ferramentas
do Hermes no WhatsApp. Sem essa opção, a migração deixa o agente sem o ClickUp
fornecido pelo overlay. Confirme o host, o filtro `*CLICKUP_*` e o toolset
`mcp-composio` no plano. O YAML referencia a chave por variável de ambiente.
No WhatsApp, a sessão substitui o bloqueio `no_mcp` se ele estiver configurado.
[Resolução de toolsets no Hermes homologado](https://github.com/NousResearch/hermes-agent/blob/3b421578/hermes_cli/tools_config.py#L667)

Repita o comando com `--stage`, revise o diff emitido e guarde o caminho
privado informado, sem editar o conteúdo encenado. Substitua
`private-updates/native-whatsapp-NONCE` pelo caminho exibido.

```sh
python3 ops/native_whatsapp_migrate.py --tenant gustavo \
  --person 'Iago Amorim' --person Gustavo --person Diego \
  --group 'Doers & Gustavo' --groups list \
  --composio-session "$composio_session" --stage
staged=private-updates/native-whatsapp-NONCE
```

Os três arquivos e o manifesto ficam somente em `staged/`, dentro da pasta
privada 700, com arquivos 600 de root. O manifesto registra o SHA-256 do
`session.json` usado. Se a configuração viva mudar depois de encenar, gere e
revise outro encenamento.

1. **Confirme o pré-check e observe o runtime.** Passe o encenamento
   preparado acima sem `--apply`.

   ```sh
   python3 ops/config_reload.py --tenant gustavo \
     --allow-open-whatsapp --staged "$staged"
   ```

   Exija `systemd_precheck_ready: true` antes de abrir a janela. Em caso de
   recusa, use `staged_preflight_error` para identificar a causa e repita a
   observação após corrigi-la. Se o `ExecStartPre` ainda chamar o wrapper de
   `e738a9b`, use o procedimento de instalação autorizado para fazer a unit
   chamar diretamente a cópia revisada de `verify_native_whatsapp.py`. A
   cópia precisa validar tanto o modo nativo como a configuração legada
   usada em um possível rollback. Consulte os códigos em
   [Recarga administrativa de configuração](CONFIG-RELOAD.md#recusas-do-pré-check-encenado).

   Confirme também que o WhatsApp está conectado e que a fila está vazia. A
   saída `scheduled_cron` mostra rotinas habilitadas, expressão e próximo
   disparo quando disponíveis. Escolha um intervalo entre os disparos. Se
   `requires_allow_scheduled_cron_window` for verdadeiro, a aplicação requer
   `--allow-scheduled-cron-window`.

2. **Recarregue na janela aprovada.** Acrescente
   `--allow-scheduled-cron-window` se a observação identificou rotinas
   habilitadas e o horário foi revisado.

   ```sh
   python3 ops/config_reload.py --tenant gustavo --apply --reload-config --staged "$staged"
   ```

   O wrapper confirma os arquivos e a imagem antes de fechar admissões.
   Depois do stop, guarda os originais no journal e troca os arquivos antes
   de recriar o container. Aguarde `success=true`, imagem esperada, WhatsApp e
   gateway conectados e `integration_setup=true`. Anote o caminho do journal
   privado em `private-updates/config-reload-NONCE/`.

3. **Valide manualmente após a recarga.** Somente o operador e os
   participantes autorizados fazem estes testes, com uma mensagem de teste
   combinada. Os scripts de recarga fazem as sondas sem enviar mensagens.

   - DMs de Iago e Diego recebem resposta. Confirme também a DM de Gustavo
     conforme o modo WhatsApp já configurado.
   - Um número fora da lista envia uma DM de teste e fica sem resposta.
   - Em cada grupo selecionado, uma mensagem comum sem menção fica sem
     resposta. Uma mensagem com @menção ao agente recebe resposta.
   - Em `any`, repita a @menção com um participante fora da lista de DM.
     Em `list`, o teste desse participante deve ficar sem resposta.
   - Em uma DM autorizada, peça a agenda de hoje e as tarefas vencidas.
   - Crie uma tarefa de teste pelo agente, confirme no ClickUp e apague-a.
   - Confirme que o navegador abre o ClickUp quando o agente decide usá-lo.

   - Iago cria uma rotina de teste pela própria DM e confirma que a entrega
     chega nessa DM. Depois, apague a rotina de teste.

   Depois da recarga, revise com `hermes cron` a rotina “Começar o dia” e
   outras rotinas que chamavam as ferramentas do overlay pelo nome.

4. **Confira o rollback se a recarga falhar.** O guardian restaura os três
   originais de `original/` e recria e inicia a configuração anterior
   quando a nova subida falha. Se o serviço novo estiver ativo, ele só pode
   ser parado para rollback depois de fechar entradas e provar que está
   ocioso. Confira `service_recovery` e `cleanup_failures` no journal. Com
   `original_config_restored_service_started`, verifique a saúde e a sessão
   conectada do runtime anterior. Se o serviço estiver ocupado, o estado
   estiver incerto ou a recuperação falhar, preserve o journal e os backups.

   Para reverter após a janela, aprove outra janela e drene o runtime
   atual. Com o serviço e o container confirmados parados, restaure
   atomicamente `config/runtime.env`, `home/.env` e `home/config.yaml` de
   `original/`, usando dono, grupo e modo de `config_backup_metadata` no
   journal. Se houve troca de imagem, restaure também a imagem de origem
   registrada no journal. Recrie o container, inicie o serviço e confirme
   saúde, sessão e política anteriores. Faça essa restauração privada sem
   abrir os arquivos em logs ou copiar seus conteúdos para o chat.
