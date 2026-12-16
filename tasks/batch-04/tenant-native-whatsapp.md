---
id: tenant-native-whatsapp
title: Migração segura de um tenant do overlay de acesso para o WhatsApp nativo do Hermes
scope:
  - deploy/tenants/native_whatsapp_migrate.py
  - deploy/tenants/test_native_whatsapp_migrate.py
  - deploy/tenants/verify_native_whatsapp.py
  - deploy/tenants/test_verify_native_whatsapp.py
  - deploy/tenants/config_reload.py
  - deploy/tenants/test_config_reload.py
  - deploy/tenants/transport_update.py
  - deploy/tenants/test_transport_update.py
  - deploy/tenants/CONFIG-RELOAD.md
  - deploy/tenants/WHATSAPP-BASELINE.md
  - deploy/tenants/NATIVE-WHATSAPP-MIGRATION.md
checks:
  - cd deploy/tenants && python3 -m unittest test_native_whatsapp_migrate test_verify_native_whatsapp test_config_reload test_transport_update -v
---
## Contexto

Leia antes `AGENTS.md`, `CONTINUE-WITH-STEVE.md` e o item 13 de
`notes/decisoes-plataforma.md`. Esse item registra a decisão do titular de
abandonar o overlay Doers de acesso por ticket (`DOERS_WHATSAPP_ACCESS_MANAGED=1`)
e a tentativa de 09/12/2026 de migrar o Gustavo, que falhou e foi revertida.

**Regra desejada pelo titular para o Gustavo:**
- DM: só Gustavo, Iago e Diego, numa lista fechada sem `*`.
- Grupos: os dois de hoje ("Doers" e "Doers & Gustavo"), com menção
  obrigatória. Qualquer participante desses grupos pode acionar o agente com
  menção ("grupos abertos").

**Comportamento nativo do Hermes v0.23.1 (commit 3b421578), lido no servidor:**
- `dm_policy` e `group_policy` aceitam `open`, `allowlist`, `disabled` e
  `pairing`. A bridge Node e o adapter Python aplicam as duas antes do gateway.
- `allow_from` (DM) e `group_allow_from` (JIDs `@g.us`) vêm de
  `platforms.whatsapp.extra` e têm precedência sobre a env quando a chave
  existe. O adapter repassa as listas para a bridge como
  `WHATSAPP_ALLOWED_USERS` e `WHATSAPP_GROUP_ALLOWED_USERS`.
- **A ponte YAML→env copia `allow_from` para `WHATSAPP_ALLOWED_USERS` no
  processo.** Com essa variável preenchida e `WHATSAPP_ALLOW_ALL_USERS` falso,
  o gateway exige que todo remetente, inclusive em grupo, esteja na lista: o
  WhatsApp não tem `group_allowed_chats_env`.
  - Para ter "grupos abertos", `WHATSAPP_ALLOW_ALL_USERS=true` precisa
    continuar ligado. Quem fecha a DM é `dm_policy: allowlist`, na bridge e
    no adapter.
  - Para ter "só a lista também nos grupos", `WHATSAPP_ALLOW_ALL_USERS=false`.
- Com o overlay desligado e a raiz do container somente leitura, o adapter
  usaria a cópia `/tenant/home/scripts/whatsapp-bridge/bridge.js`. Ela é
  diferente da bridge da imagem, e a sonda do reload só aceita uma cópia
  idêntica à da imagem.
  - É preciso fixar `extra.bridge_script: /opt/hermes/scripts/whatsapp-bridge/bridge.js`.
  - Sem a flag, a bridge da imagem funciona de forma nativa:
    `doersAuthorize` retorna cedo e `doersManaged()` fica falso.
- Sem a flag em `1`, `supervise.py` não inicia o broker de acesso e
  `healthcheck.py` deixa de exigir a fronteira de acesso.

**O que deu errado em 09/12** (é isso que esta tarefa precisa evitar):
1. **Gravar os arquivos com o runtime antigo ativo.** O rascunho
   `deploy/ops/gustavo_native_whatsapp.py` gravou `config/runtime.env`,
   `home/.env` e `home/config.yaml` com o container antigo rodando.
   - O gateway relê o `.env` ao vivo.
   - A parte Python passou a ver `DOERS_WHATSAPP_ACCESS_MANAGED=0` e
     parou o heartbeat `whatsapp_runtime_ready`, enquanto a bridge continuou
     gerenciada.
   - Em cerca de 2 minutos, o healthcheck falhou com
     `access_boundary_not_ready`.
2. **O pré-check do systemd recusou a subida.** `config_reload.py` parou o
   serviço e recriou o container, mas o `ExecStartPre` do drop-in
   `40-native-whatsapp.conf` recusou subir.
   - Esse pré-check roda `ops/verify_native_whatsapp.py`, que delega ao
     verificador do release `e738a9b`.
   - O verificador exige `DOERS_WHATSAPP_ACCESS_MANAGED=1` e
     `DOERS_WHATSAPP_NATIVE_PRIVATE=1` e confere ganchos do overlay dentro
     da imagem.
   - O Gustavo ficou cerca de 20 minutos fora do ar, até a restauração do
     backup.
   - A versão de referência está em
     `git show e738a9b:deploy/tenants/verify_native_whatsapp.py`.
3. **O retrato de política não aceita mudar o allow-all.**
   `transport_update.policy_snapshot()` lê `WHATSAPP_ALLOW_ALL_USERS` por
   `docker exec`, ou seja, do ambiente do container **antigo**, e compara
   com o container novo. Qualquer mudança nesse valor termina em
   `policy_changed_during_reload`, mesmo com tudo funcionando.
4. **O `cron` pede uma flag e o operador precisa saber antes.** O
   `--allow-scheduled-cron-window` foi exigido, e só aparece como recusa
   (`cron_requires_separate_drain`).

## O que fazer

1. **`deploy/tenants/native_whatsapp_migrate.py`**, com `--tenant <slug>`:
   - **Sem `--stage`:** só lê e imprime o plano e um diff com números
     mascarados (`<número de NOME>`), sem gravar nada.
   - **Identidades:** lê do SQLite do overlay (`state/whatsapp-access.sqlite`,
     em `mode=ro`) os nomes e grupos que o operador indicar.
     - Recusa JID que não seja telefone, grupo ausente e identidade
       duplicada.
   - **Arquivos:** gera `runtime.env`, `home/.env` e `home/config.yaml`
     coerentes, nos três lugares do YAML (`platforms.whatsapp`, `.extra` e
     `whatsapp:`).
     - Inclui `bridge_script` fixo e `DOERS_WHATSAPP_ACCESS_MANAGED=0`.
     - Tem a opção `--groups any|list`, conforme a semântica acima.
   - **Verificação:** o YAML gerado é conferido por parse contra o
     esperado, e as demais chaves não mudam.
   - **Com `--stage`:** grava **somente** em
     `private-updates/native-whatsapp-<nonce>/staged/`, com diretório 700 e
     arquivos 600 de root. Nunca grava os arquivos vivos.
   - Lista no plano o que o overlay oferece hoje e se perde: permissões por
     pessoa, `can_send` por grupo, `public_chat`, rotinas de DM e a rota
     privada nativa com ClickUp e cron do dono.
2. **`deploy/tenants/verify_native_whatsapp.py`**:
   - Porte o verificador de `e738a9b` para este branch, com testes.
   - Mantenha o modo atual (flags em `1` e a sonda do overlay).
   - Acrescente o modo nativo, aceito somente quando:
     - `DOERS_WHATSAPP_ACCESS_MANAGED=0`;
     - `dm_policy` é `allowlist`, com `allow_from` sem `*`;
     - `group_policy` é `allowlist` ou `disabled`;
     - `bridge_script` aponta para a bridge da imagem;
     - `runtime.env` e `home/.env` estão coerentes.
   - Aceite `--config-root DIR` para validar arquivos encenados antes da
     janela.
3. **`deploy/tenants/config_reload.py`**: nova opção
   `--staged private-updates/native-whatsapp-<nonce>`.
   - **Antes de fechar admissões**, roda o verificador sobre os arquivos
     encenados e **recusa** se ele falhar. É isso que evita a falha do
     item 2.
   - **Troca dos arquivos:** só troca os vivos pelos encenados **depois** do
     `systemctl stop` e **antes** do `docker compose create`. A troca é
     atômica, preserva dono e modo e guarda backup no journal privado.
   - **Retrato de política:** o retrato esperado depois da recarga é o dos
     arquivos encenados, com `allow_all_users` lido do arquivo e não do
     container. Uma mudança legítima não pode acusar
     `policy_changed_during_reload`.
   - **Rollback:** se o serviço não subir (inativo ou falho) ou não ficar
     saudável dentro do prazo, restaura os arquivos originais e inicia o
     serviço.
     - Mantenha a regra de nunca reiniciar um serviço ativo e ocupado.
     - Um serviço que nunca chegou a subir com a configuração nova deve
       voltar à anterior.
   - **Cron:** sem `--allow-scheduled-cron-window`, o modo de observação
     informa antes quais rotinas exigiriam a flag e quando elas rodam.
4. **`deploy/tenants/transport_update.py`**: `policy_snapshot()` aceita uma
   fonte de arquivos (diretório de configuração) além do container, e os
   testes cobrem as duas.
5. **Documentação:**
   - `NATIVE-WHATSAPP-MIGRATION.md` (novo): roteiro do operador. Inclui
     observar, encenar, revisar o diff, recarregar, testar e o rollback.
     Inclui também os testes manuais: DM de Iago e de Diego respondem,
     número fora da lista não recebe resposta, e a menção no grupo
     funciona.
   - `CONFIG-RELOAD.md`: atualize com `--staged`.
   - `WHATSAPP-BASELINE.md`: registre a semântica nativa acima e a regra de
     nunca editar o `.env` do home com o runtime ativo.

## Critérios de aceite

- Testes com filesystem temporário e `Runner` falso provam que:
  - sem `--stage`, nada é gravado;
  - `--stage` nunca toca os arquivos vivos;
  - números de telefone não aparecem em nenhuma saída.
- `config_reload --staged` recusa antes de parar o serviço quando o
  verificador reprova os arquivos encenados.
- `config_reload --staged`:
  - troca os arquivos só entre o stop e o create;
  - restaura os originais e inicia o serviço se a subida falhar;
  - não acusa mudança de política quando o allow-all muda de forma
    legítima.
- O verificador aceita o modo nativo coerente, recusa `allow_from` com `*`
  ou `runtime.env` e `.env` divergentes, e mantém o modo atual intacto.
- `--tenant` desconhecido é recusado antes de qualquer leitura de estado.

## Fora do escopo

- Executar qualquer coisa no servidor, instalar arquivos em
  `/srv/doers/tenants/*/ops`, alterar units systemd ou reiniciar serviços.
  A instalação e a recarga são passos do operador, com aprovação do titular.
- O painel administrando o acesso nativo, os alertas do Steve no grupo Doers
  e a retirada do overlay do bootstrap de clientes novos (demais tarefas do
  lote 4).
- Recriar no modo nativo as funções que só o overlay tem (rota privada com
  ClickUp, cron do dono, permissões por pessoa). Só liste o que se perde.
