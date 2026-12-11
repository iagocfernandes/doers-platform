# Padrão WhatsApp por organização

O bootstrap de um tenant novo prepara modo `bot`, DMs e grupos com policy `open`, menção obrigatória, observação de grupos e encaminhamento de mensagens do owner ativados. A entrada aberta foi autorizada explicitamente pelo titular para as conversas e grupos do WhatsApp próprio da organização. O bridge exige `allow_from: ["*"]` para DMs abertos; esse wildcard só é criado quando não há escolha privada de lista ou policy restritiva. Listas vazias explícitas são preservadas. Nenhuma identidade, allowlist, sessão, credencial, histórico ou instrução pessoal do Steve é copiada. O canal continua desativado até a conexão autorizada.

O adapter nativo escolhe modo por `WHATSAPP_MODE`, não pelo YAML. O bootstrap grava `WHATSAPP_MODE=bot` , `WHATSAPP_FORWARD_OWNER_MESSAGES=true` e `WHATSAPP_ALLOW_ALL_USERS=true` em `config/runtime.env` e no `.env` do home próprio antes do primeiro start. Mantenha esses dois arquivos coerentes quando um operador escolher `bot` ou `self-chat` e encaminhamento do owner. O gateway nativo não importa `forward_owner_messages` do YAML para o bridge, portanto a variável efetiva é obrigatória. O broker resolve primeiro o ambiente privado efetivo pelo getter nativo; uma declaração YAML é fallback apenas do broker e não reconfigura o gateway. Valores diferentes devem ser reconciliados pelo operador antes da ativação.

O broker só preenche defaults ausentes e preserva escolhas privadas existentes, inclusive allowlists, policies e `self-chat` explícito. Modo inválido é recusado antes de iniciar o bridge. Alterar tenants existentes exige o procedimento operacional de recarga protegida; nunca reaplicar o bootstrap. Provider, modelo e autenticação de IA existentes são preservados.

`AGENTS.md` e `skills/i-have-adhd/SKILL.md` já integram o bootstrap: o estilo é permanente para plataforma e WhatsApp, com opção individual de sair. A presença dos arquivos não comprova execução; valide comportamento por canal após a ativação.

Com menção obrigatória, grupos respondem a @menção nativa, resposta citando mensagem do bot, comando iniciado por `/` ou `mention_patterns` explicitamente configurado. O nome textual “Steve” sozinho não ativa o bot sem um pattern; nenhum resolver de nomes é presumido. Mensagens do próprio owner em grupos continuam filtradas pelo bridge nativo; o ingresso normal vem dos demais participantes.

DMs abertos exigem dois controles nativos independentes: `allow_from: ["*"]` autoriza o bridge Node e `WHATSAPP_ALLOW_ALL_USERS=true` autoriza o adapter Python. Somente o wildcard não abre o adapter. O opt-in específico do WhatsApp deve existir nos dois ambientes próprios; não usar o opt-in global do gateway. Um opt-in privado explicitamente falso é preservado.

## DM fechada e grupos selecionados no Hermes v0.23.1

A bridge Node e o adapter Python aplicam `dm_policy` e `group_policy` antes do gateway. O Hermes aceita `open`, `allowlist`, `disabled` e `pairing`. Quando presentes em `platforms.whatsapp.extra`, `allow_from` (telefones) e `group_allow_from` (JIDs `@g.us`) prevalecem sobre o ambiente. O adapter repassa essas listas à bridge como `WHATSAPP_ALLOWED_USERS` e `WHATSAPP_GROUP_ALLOWED_USERS`.

A ponte YAML→env também copia `allow_from` para `WHATSAPP_ALLOWED_USERS` no gateway. Como o WhatsApp não tem `group_allowed_chats_env`, com allow-all falso o gateway exige que até remetentes dos grupos permitidos estejam na lista de DM.

- Com `--groups any`, mantenha `WHATSAPP_ALLOW_ALL_USERS=true`. `dm_policy: allowlist` fecha as DMs na bridge e no adapter e `group_policy: allowlist` limita os grupos. Qualquer participante dos grupos selecionados pode acionar o agente com menção.
- Com `--groups list`, use `WHATSAPP_ALLOW_ALL_USERS=false`. Nos grupos selecionados, apenas as pessoas da lista de DM podem acionar o agente com menção.

No modo nativo, fixe `platforms.whatsapp.extra.bridge_script` em `/opt/hermes/scripts/whatsapp-bridge/bridge.js` para usar a bridge da imagem. Com `DOERS_WHATSAPP_ACCESS_MANAGED=0`, o supervisor deixa de iniciar o broker de acesso e o healthcheck deixa de exigir a fronteira do overlay.

**Nunca edite `home/.env` com o runtime ativo.** O gateway relê esse arquivo durante a execução. Mudá-lo enquanto a bridge antiga roda pode separar as políticas em uso e derrubar a saúde do serviço. Use a [migração encenada](NATIVE-WHATSAPP-MIGRATION.md) para trocar os três arquivos dentro da janela parada.
