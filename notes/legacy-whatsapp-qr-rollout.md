# Renovação do WhatsApp nativo do Steve da Doers

O titular gera o QR em **Canais → WhatsApp → Renovar sessão** e escaneia com o
número em uso. O Steve continua a atender pela sessão original enquanto a nova
vinculação é preparada. A equipe de operação troca as sessões em uma segunda
janela, depois de confirmar o mesmo número e esvaziar as filas.

Esta revisão foi validada localmente com credenciais, eventos de pareamento,
PNG e unidades systemd simulados. O aceite com telefone real cabe à
coordenação com Iago.

## Instalar no release aprovado

1. Confirme o SHA do painel e dos serviços no host. A implementação parte de
   `7a9caf5`. Compare os arquivos desta mudança no painel, no serviço de
   configurações e no release do host. Confira os hashes de `bridge.js`,
   `allowlist.js`, `_shared.py` e `adapter.py` da candidata com a fonte
   instalada. O executor roda o Node e o bridge já instalados.
2. Instale `deploy/doers-whatsapp-native-pairing.service` em
   `/etc/systemd/system/` e `deploy/doers-whatsapp-pairing.tmpfiles.conf` em
   `/etc/tmpfiles.d/`. Fixe o `WorkingDirectory` da unit no release aprovado.
   Confirme UID 999, GID 987, Linux com `renameat2`, Python ≥3.11 e os
   pacotes de sistema `python3-qrcode` e `python3-png`.
3. Preencha `/etc/doers/whatsapp-pairing.env` com os SHA-256 completos do
   Node e do `bridge.js` aprovados nas chaves `DOERS_PAIRING_NODE_SHA256`
   e `DOERS_PAIRING_BRIDGE_SHA256`. O executor confere ambos ao iniciar e
   antes de criar cada subprocesso. A árvore `observer/vendor` do release
   inclui apenas a biblioteca extra aprovada `libatomic.so.1.2.0`. O
   executor confere seu SHA-256 e exige diretórios e arquivo de root, sem
   escrita para grupo ou outros. Ele testa `node --version` com o mesmo
   ambiente limpo do bridge e interrompe a tentativa se o loader falhar.
   O probe confere os primeiros 16 hex
   do digest do bridge no `/health`.
   Prepare também `/etc/doers/whatsapp-native-pairing-cutover.json` como root,
   modo `0600`. Use `schema: 1`, os IDs `organization_id` e
   `agent_id` da unit, `session` e `gateway_state` absolutos, `port: 3000`,
   `bridge_script_hash` com os primeiros 16 hex do SHA aprovado e
   `version_file` absoluto com `version_sha256` do manifesto de release
   root-owned. Use os caminhos reais, sem aliases ou symlinks.
4. Na publicação, rode `systemd-tmpfiles --create doers-whatsapp-pairing.tmpfiles.conf`
   e `systemctl daemon-reload`. Monte `/run/doers-whatsapp-pairing`
   somente leitura no serviço de configurações, no mesmo caminho. No binding
   original que já possui `whatsapp_status_socket`, acrescente
   `whatsapp_pairing_socket: /run/doers-whatsapp-pairing/broker.sock`.
5. Com o executor parado, confirme a leitura de **Conectado** e do número
   ativo em Canais. A unit de pareamento é iniciada sob demanda na janela.
   Seu sandbox deixa a sessão em uso somente leitura e restringe o broker
   ao socket Unix e UID esperados. O painel e o serviço de configurações
   continuam sem montar o home Hermes.

## Preflight obrigatório antes do QR

A coordenação observou a sessão oficial e seu pai em `0755`, UID 999, sem
symlinks. Também conferiu `bridge.js` em `0664`, Node em `0755`,
`scriptHash=9cf724d7898165d8` no bridge vivo e `queueLength=0`.
Essas leituras são evidência daquela conferência. Repita os probes na janela.

1. Com o original ativo e o pareamento ainda parado e desarmado, confira o
   caminho exato da unit, nomes de usuário, ausência de symlinks e modo,
   proprietário e device/inode da pasta oficial e do pai. Confirme sessão,
   hash, número e fila no `/health` e no observador do perfil.
2. O operador confirma que gateway e observador usam o UID 999. Se a pasta
   oficial ainda estiver em `0755`, registre modo e inode e ajuste apenas
   a pasta `session` para `0700` com `chmod 0700 -- CAMINHO_OFICIAL`.
   O pai `whatsapp` pode continuar em `0755`, sem escrita para grupo ou
   outros. O Node precisa de permissão de execução. O `bridge.js` precisa
   somente de leitura e digest válido. Mantenha arquivos de credenciais,
   subpastas, proprietário e código como estão.
3. Confira novamente inode, UID, novo modo e saúde da sessão. No release
   aprovado, o operador root roda
   `/usr/bin/python3 -B -m deploy.whatsapp_native_pairing_cutover --check-qr`.
   O resultado exigido é `qr_preflight_verified`. Esse check é somente
   leitura e antecede o armamento. O executor recusa `0755` antes de criar
   subprocesso e revalida antes de declarar o candidato pronto.
4. Se houver reversão apenas da preparação de metadados, pare e desarme
   o executor. Confirme que é o mesmo inode original e que nenhuma troca
   ocorreu. O operador pode restaurar apenas o modo registrado como parte
   do rollback aprovado e então conferir a saúde. Uma nova janela volta a
   exigir `0700`.

## Abrir a janela de QR com a sessão em uso

1. Confirme `steve-gateway.service` ativo, o `gateway_state.json` recente
   e `/health` com a sessão oficial, o hash esperado e estado conectado.
   Confirme que a conta comporta mais um dispositivo vinculado. Mantenha
   o dispositivo original vinculado até aceitar a nova sessão.
2. O operador cria `/run/doers-whatsapp-pairing-arm.json` como root, modo
   `0644`. O conteúdo é `{"expires_at": EPOCH_EM_SEGUNDOS}`, com prazo de
   até 20 minutos. Inicie `doers-whatsapp-native-pairing.service`. O
   armamento abre somente a janela para preparar a nova sessão.
3. O titular abre **Renovar sessão**, lê as instruções e escaneia o QR. O
   executor abre uma única tentativa para a organização, agente e perfil
   `default`. Usa o bridge nativo em `--pair-only --pair-json --session
   <staging-irmão> --mode bot`, sem listener HTTP. O staging recebe
   ambiente próprio com DM, grupos, encaminhamento do dono e recibos
   de leitura desativados.
4. O código dura até 20 segundos. Uma rotação inicia nova validade dentro
   da mesma tentativa, que dura até 120 segundos. A interface remove o
   código vencido e acompanha o próximo. Cancelar ou expirar interrompe
   somente o subprocesso de pareamento. O gateway original segue ativo.
5. **Aguardando ativação** exige evento `connected`, saída nativa com
   código 0, JID telefônico válido nas credenciais persistidas e igualdade
   com o número da sessão original ainda observada. O executor muda o
   nome da pasta de `.doers-whatsapp-pair-*` para
   `.doers-whatsapp-ready-*` sem substituir a sessão original.

A API autentica o titular e o mesmo escopo de Canais. O GET normal acompanha
a tentativa. Os POSTs
`.../integrations/whatsapp/native-pairing/{connect,disconnect}` iniciam
e cancelam, respectivamente. O cancelamento recebe o ID da tentativa. O
titular que iniciou é o único a receber o PNG vigente. O PNG fica em memória
e a resposta usa `Cache-Control: no-store`. Operadores podem consultar a
sessão em uso conforme a política existente.

## Trocar a sessão com as filas drenadas

1. Antes de parar o gateway, confira a versão, o manifesto privado e o
   único candidato `.doers-whatsapp-ready-*`. A coordenação pausa novas
   admissões que controla, deixa o Hermes e a ponte Office concluírem
   execuções e entregas e confere as filas de saída e cron. Na janela de
   teste, interrompa estímulos de WhatsApp. Registre `queueLength=0` no
   bridge regular junto com a conferência das outras filas. A fila do
   bridge por si só cobre apenas a entrada daquele processo.
2. Após o scan, pare a unit de pareamento e remova o armamento com o
   gateway original ainda ativo. Rode
   `/usr/bin/python3 -B -m deploy.whatsapp_native_pairing_cutover --check`
   no release aprovado. Aguarde `live_preflight_verified` para avançar.
3. Pare `steve-gateway.service` na janela já drenada. No diretório do release
   aprovado, execute a troca como root.

   ```sh
   /usr/bin/python3 -B -m deploy.whatsapp_native_pairing_cutover --apply --maintenance-approved
   ```

4. A ferramenta verifica as unidades paradas, a porta livre, a sessão e
   o número dos dois diretórios. Troca os diretórios atomicamente e
   mantém a sessão anterior em `.doers-whatsapp-rollback-*`. Ela inicia
   o gateway e verifica o estado nativo e o `/health` com caminho, hash,
   número e fila. Se a ativação falhar, restaura o diretório anterior,
   inicia o gateway original e verifica a recuperação.
5. Registre somente horário, operador, versão, resultado e número
   redigido. Volte a Canais e confirme **Conectado** no mesmo número.
   Retome a admissão após conferir as filas e a política do Hermes.
   Mantenha a sessão anterior e os registros privados até o fim do
   ensaio.

Se o processo privilegiado for interrompido, preserve as pastas e o journal
privado. O operador verifica o estado das units e segue a recuperação do
executor com as units novamente paradas. O journal identifica os diretórios
pela identidade no filesystem. A operação aborta se a disposição das
pastas não puder ser confirmada. Se houver falha antes de qualquer troca e
sem journal, o operador reativa a unit usando a sessão original.

## Erros e recuperação do QR

| Estado | Ação na janela |
| --- | --- |
| QR venceu, tentativa em curso | Aguarde o próximo código no mesmo cartão. |
| Tentativa venceu ou foi cancelada sem material gravado | Gere outro QR enquanto a janela estiver armada. A sessão original continua ativa. |
| Outra conta confirmada ou material parcial gravado | O operador reconcilia a pasta privada antes de rearmar. Um corte exige o mesmo número. |
| Confirmação por chave de acesso solicitada | A equipe avalia o fluxo interativo suportado pelo Hermes em uma janela própria. |
| Conta original perdeu a conexão antes da troca | A equipe verifica a sessão e os dispositivos vinculados. O executor preserva os dados existentes. |

O bridge termina em `--pair-only` sem abrir `/health`. O evento `connected`
antecede a saída em cerca de dois segundos para persistir as credenciais. O
Baileys fixado na fonte de referência é `7.0.0-rc13` e a versão do protocolo
pode ser negociada com o servidor. O limite de dispositivos e o requisito
de passkey só podem ser conferidos no ensaio real. [Hermes v0.23.1, bridge de WhatsApp](https://github.com/NousResearch/hermes-agent/blob/v0.23.1/scripts/whatsapp-bridge/bridge.js)

## Contrato de contatos e grupos

- O QR vincula o transporte do mesmo perfil `default`. O cutover troca
  somente o diretório de credenciais `platforms/whatsapp/session`.
- A política de DM permanece no Hermes e usa os controles nativos de
  contato, com identidade de telefone e resolução LID conforme o bridge.
- Grupos continuam governados pela lista de JIDs e pelo gatilho nativo
  de menção, resposta ou comando. A tela de QR não altera essas regras.
  [Consulta e edição de regras do Steve original](legacy-whatsapp-status.md)

## Reproduzir localmente

```sh
python -m unittest backend.test_whatsapp_native_pairing backend.test_whatsapp_status_service deploy.test_whatsapp_native_pairing_cutover
node scripts/check-tenant-integrations.mjs
```

As fixtures cobrem o POST do titular com número original ativo, QR visível
apenas ao iniciador, rotação, expiração, cancelamento, recusa de outro
número e falha de ativação com restauração da sessão anterior.
