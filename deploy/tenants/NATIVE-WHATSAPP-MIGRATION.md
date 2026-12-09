# Migrar um tenant para o WhatsApp nativo

Roteiro para o operador root, após aprovação do titular. Os exemplos usam o
tenant Gustavo, o vínculo já instalado e o perfil Hermes `default`. A migração
mantém a sessão WhatsApp existente. Use o catálogo público de tenants para
escolher o slug e prepare uma janela dedicada de recarga.

1. **Confirme o pré-check e observe o runtime.** Use as cópias revisadas de
   `native_whatsapp_migrate.py`, `verify_native_whatsapp.py`,
   `config_reload.py`, `transport_update.py`, `tenant_profile.py` e `profiles/`
   na pasta privada `ops/`, sob propriedade do root. O Python usado pelo
   operador e pelo pré-check precisa ter PyYAML. Confira o destino efetivo de
   `ExecStartPre` na unit e nos drop-ins. Se o wrapper instalado ainda delegar
   ao verificador somente-overlay de `e738a9b`, atualize a delegação para a
   versão revisada pelo procedimento de instalação autorizado antes da janela.
   O pré-check deve validar tanto o runtime nativo como a configuração legada
   que será usada em um possível rollback.

   ```sh
   cd /srv/doers/tenants/gustavo
   python3 ops/config_reload.py --tenant gustavo --allow-open-whatsapp
   ```

   Confirme que o WhatsApp está conectado e que a fila está vazia. A saída
   `scheduled_cron` mostra rotinas habilitadas, expressão e próximo disparo
   quando disponíveis. Escolha um intervalo entre os disparos. Se
   `requires_allow_scheduled_cron_window` for verdadeiro, a aplicação requer
   `--allow-scheduled-cron-window`.

2. **Simule e revise o diff.** Passe os nomes como aparecem no overlay. O
   script consulta a política e o diretório do mesmo escopo em SQLite
   somente leitura. A regra aprovada para Gustavo usa `--groups any`.

   ```sh
   python3 ops/native_whatsapp_migrate.py --tenant gustavo \
     --person 'Iago Amorim' --person Gustavo --person Diego \
     --group Doers --group 'Doers & Gustavo' --groups any
   ```

   Confirme a DM fechada aos três contatos, dois grupos com menção e
   allow-all verdadeiro para permitir os demais participantes desses grupos.
   Use `--groups list` se o titular quiser restringir também os remetentes de
   grupo à lista de DM. O diff mostra apenas campos de política e exibe
   rótulos como `<número de Iago Amorim>`.

   A migração deixa de aplicar permissões por pessoa, `can_send` por grupo,
   `public_chat`, rotinas de DM e a rota privada do overlay com ClickUp e cron
   do dono. Confirme que a perda dessas funções foi aprovada.

3. **Encene e valide.** Repita o comando anterior com `--stage`. Revise o
   diff emitido na mesma execução. Use no comando abaixo o caminho
   `private-updates/native-whatsapp-NONCE` que o script informou.

   ```sh
   staged=private-updates/native-whatsapp-NONCE
   python3 ops/verify_native_whatsapp.py --tenant gustavo --config-root "$staged/staged"
   ```

   Os três arquivos e o manifesto ficam somente em `staged/`, dentro da
   pasta privada 700, com arquivos 600 de root. Use o diretório encenado
   sem editar seu conteúdo. Se a configuração viva mudar depois de encenar,
   gere e revise outro encenamento.

4. **Recarregue na janela aprovada.** Acrescente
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

5. **Valide manualmente após a recarga.** Somente o operador e os
   participantes autorizados fazem estes testes, com uma mensagem de teste
   combinada. Os scripts de recarga fazem as sondas sem enviar mensagens.

   - DMs de Iago e Diego recebem resposta. Confirme também a DM de Gustavo
     conforme o modo WhatsApp já configurado.
   - Um número fora da lista envia uma DM de teste e fica sem resposta.
   - Em cada grupo selecionado, uma mensagem comum sem menção fica sem
     resposta. Uma mensagem com @menção ao agente recebe resposta.
   - Em `any`, repita a @menção com um participante fora da lista de DM.
     Em `list`, o teste desse participante deve ficar sem resposta.

6. **Confira o rollback se a recarga falhar.** O guardian restaura os três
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
