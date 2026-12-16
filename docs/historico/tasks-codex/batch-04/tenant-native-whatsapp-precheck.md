---
id: tenant-native-whatsapp-precheck
title: Recarga encenada recusa a janela quando o pré-check do systemd não aceita o modo nativo
scope:
  - deploy/tenants/config_reload.py
  - deploy/tenants/test_config_reload.py
  - deploy/tenants/CONFIG-RELOAD.md
  - deploy/tenants/NATIVE-WHATSAPP-MIGRATION.md
checks:
  - cd deploy/tenants && python3 -m unittest test_native_whatsapp_migrate test_verify_native_whatsapp test_config_reload test_transport_update -v
---
## Contexto

Leia antes `docs/historico/tasks-codex/batch-04/tenant-native-whatsapp.md` e o item 13.1 de
`docs/decisoes/decisoes-plataforma.md`. A tarefa anterior criou
`config_reload.py --staged`. Ela confere os arquivos encenados com o
`verify_native_whatsapp.py` novo antes de fechar admissões, troca os arquivos
com o serviço parado e faz rollback se a subida falhar.

**Revisão linha a linha: o que falta.**

1. **Pré-check efetivo do systemd.** No servidor, a unit do tenant tem um
   drop-in com
   `ExecStartPre=/usr/bin/python3 /srv/doers/tenants/<slug>/ops/verify_native_whatsapp.py`.
   - Hoje esse arquivo é um wrapper que delega ao verificador do release
     `e738a9b`, que só aceita o overlay
     (`git show e738a9b:deploy/tenants/verify_native_whatsapp.py`).
   - `staged_preflight()` roda o verificador **novo**
     (`Path(__file__).with_name('verify_native_whatsapp.py')`), mas não
     confere o que o systemd vai rodar de fato.
   - Se o operador esquecer de trocar o wrapper, a subida falha como em
     09/12. O rollback recupera, mas o tenant cai de novo por alguns minutos.
2. **PyYAML no Python do pré-check.** O modo nativo do verificador precisa
   do PyYAML (`parse_yaml`). O pré-check roda com o Python do sistema
   (`/usr/bin/python3`). Se esse Python não tiver PyYAML, a subida falha.
3. **Motivo da recusa.** `staged_preflight()` converte qualquer erro em
   `staged_preflight_failed`. Com isso, o operador não sabe se foi arquivo
   vivo alterado, encenamento divergente, imagem ou verificador.

## O que fazer

1. Em `config_reload.py`, no modo `--staged`, antes de fechar admissões, no
   `launch()` e de novo no worker antes do bloqueio:
   - Leia o `ExecStartPre` efetivo da unit do tenant, incluindo os drop-ins,
     com
     `systemctl show <unit> --property=ExecStartPre --value`. Interprete
     apenas os campos `path=` e `argv[]=`. Use o `Runner`/`b.run`
     injetável, para os testes simularem.
   - Para cada entrada cujo argv chame um arquivo chamado
     `verify_native_whatsapp.py`, exija **bytes idênticos** aos do
     verificador usado por `staged_preflight()`. Leia com `O_NOFOLLOW`,
     exija arquivo regular de root e não gravável por grupo ou outros.
     - Divergência: recuse com `systemd_precheck_not_native_ready`.
     - Nenhuma entrada desse tipo: recuse com
       `systemd_precheck_missing`. O pré-check protege o tenant e não pode
       desaparecer em silêncio.
   - Para o interpretador de cada uma dessas entradas, rode
     `<interpretador> -I -c 'import yaml'` com timeout curto. Se falhar,
     recuse com `precheck_python_missing_pyyaml`.
   - Rode o próprio verificador desse argv contra os arquivos encenados
     (`--tenant`, `--image`, `--config-root`), com o mesmo interpretador.
     Ele precisa aceitar.
   - Nada disso pode alterar arquivos, units ou serviços.
2. `staged_preflight()` passa a recusar com
   `staged_preflight_failed:<código>`, usando uma lista fixa de códigos.
   Os códigos são os da etapa anterior, mais:
   - `live_config_changed_since_staging`;
   - `staged_config_is_not_native`;
   - `staged_config_changed_during_preflight`;
   - `stage_invalid`, para erros de `load_stage`;
   - `verifier_rejected`;
   - `verifier_timeout`;
   - `policy_snapshot_failed`.

   Nunca inclua saída do verificador, caminhos privados, conteúdo de
   arquivo ou números de telefone.
3. Modo de observação (sem `--apply`): quando receber `--staged`, rode a
   etapa 1 e o `staged_preflight()` somente para leitura. Informe
   `systemd_precheck_ready: true|false` e o código da recusa, sem fechar
   admissões.
4. Documentação:
   - em `NATIVE-WHATSAPP-MIGRATION.md`, o passo 1 passa a mandar rodar a
     observação com `--staged` e a exigir `systemd_precheck_ready: true`
     antes da janela;
   - em `CONFIG-RELOAD.md`, liste os códigos novos.

## Critérios de aceite

- Os testes, com `Runner` falso e filesystem temporário, provam:
  - `ExecStartPre` apontando para um wrapper diferente → recusa antes de
    `block_panel`, das regras de rede e do `systemctl stop`;
  - nenhum `ExecStartPre` de verificador → `systemd_precheck_missing`;
  - Python sem PyYAML → `precheck_python_missing_pyyaml` antes de qualquer
    mudança;
  - verificador idêntico, com PyYAML e aceitando os arquivos encenados → a
    recarga segue como antes;
  - cada causa de `staged_preflight()` aparece com o código próprio, sem
    texto privado;
  - a observação com `--staged` não fecha admissões nem roda
    `systemctl stop`.
- Todos os testes anteriores continuam passando.

## Fora do escopo

- Instalar o verificador no servidor, editar units ou drop-ins, ou
  reiniciar serviços.
- Mudar `native_whatsapp_migrate.py`. A decisão sobre `mention_patterns` é
  do titular.
- O modo `--groups list`.
