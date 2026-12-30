# Janela: religar a tela do WhatsApp com o Hermes 1.0.8

**Preparada em 30/12/2026. Não executada: depende do ok do titular.**

A conversa do Steve pelo WhatsApp já funciona. Esta janela só devolve a tela **Canais → WhatsApp** do painel. Nenhum agente reinicia e nenhum contêiner de cliente é tocado.

O código foi provado em cópia, com as duas versões do Hermes e uma conexão falsa do WhatsApp. No servidor, nada foi testado ainda.

## O que muda na leitura

| Ponto | Na 0.23.1 | Na 1.0.8 |
| --- | --- | --- |
| Situação da ponte | Pergunta direta | O painel confere se a ponte é a certa e só então mostra a senha da sessão |
| Arquivos do Hermes | Pasta comum | Pasta comum ou o atalho criado na troca de versão |
| Quem fala no privado | Ajuste lido na ponte | Ajuste lido no Hermes, de todas as fontes dele. Se elas discordam, a tela mostra "não confirmado" |

## Antes

1. Conferir que ninguém está publicando e que `steve-gateway` está ativo. Anotar o PID dele.
2. Guardar cópia das três units, dos drop-ins, de `/etc/doers/whatsapp-pairing.env`, de `/etc/doers/whatsapp-native-pairing-cutover.json` e de `/usr/local/lib/doers-whatsapp-activation`, com os mesmos donos e permissões.
3. Ver o que vale hoje. Um drop-in pode trocar a pasta do código ou o comando:

   ```bash
   systemctl cat doers-whatsapp-status doers-whatsapp-native-pairing doers-whatsapp-native-activation.service
   ```

4. Conferir o nome da pasta do Node. As units esperam `node-26.15.1-linux-x64`, deduzido do Hermes e ainda não visto no servidor. Se for outro, **parar** e corrigir no repositório: o caminho também está em `deploy/whatsapp_native_pairing_activation.py`.

   ```bash
   ls -d /srv/doers/steve-runtime/tools/node-*
   ```

5. Conferir que não há código de conexão pendente. Se `/srv/doers/steve/platforms/whatsapp` tiver uma pasta `.doers-whatsapp-ready-*`, **parar**: o último serviço trocaria a sessão do WhatsApp.

## Publicar com os serviços parados

1. Publicar o commit deste trabalho no código usado pelos dois primeiros serviços e, à parte, em `/usr/local/lib/doers-whatsapp-activation`, que é do root.
2. Instalar as units novas e ajustar os drop-ins que ainda citem o Node antigo.
3. Calcular o resumo do Node e o da ponte. Na 1.0.8, o da ponte junta dois arquivos:

   ```bash
   sudo sha256sum /srv/doers/steve-runtime/tools/node-26.15.1-linux-x64/bin/node /srv/doers/steve-runtime/source/scripts/whatsapp-bridge/bridge.js
   ```

   ```bash
   cd /usr/local/lib/doers-whatsapp-activation && sudo python3 -B -c 'from pathlib import Path; from backend.whatsapp_native_policy import bridge_script_hash as h; print(h(Path("/srv/doers/steve-runtime/source/scripts/whatsapp-bridge/bridge.js").resolve()))'
   ```

4. Atualizar os valores:

   | Arquivo | Campo | Valor |
   | --- | --- | --- |
   | `/etc/doers/whatsapp-pairing.env` | `DOERS_PAIRING_NODE_SHA256` | Resumo completo do Node |
   | `/etc/doers/whatsapp-pairing.env` | `DOERS_PAIRING_BRIDGE_SHA256` | Resumo completo de `bridge.js`: `b4f0ae20b022a6a7fb563adc6a263d5be053c71cd7851237c71506661914488e`. Se vier outro, **parar** |
   | `/etc/doers/whatsapp-native-pairing-cutover.json` | `bridge_script_hash` | Os 16 caracteres do segundo comando |
   | `/etc/doers/whatsapp-native-pairing-cutover.json` | `version_file` e `version_sha256` | Os da publicação nova, se mudaram |

5. Rodar `sudo systemctl daemon-reload`.

## Religar, um de cada vez

1. A leitura:

   ```bash
   sudo systemctl enable --now doers-whatsapp-status
   ```

2. No painel, abrir **Canais → WhatsApp** e tocar em **Atualizar permissões**. Conferir número, privado e grupos com o que o Steve faz de verdade. Só seguir se estiver certo.
3. O código de conexão:

   ```bash
   sudo systemctl enable --now doers-whatsapp-native-pairing
   ```

4. A conclusão da conexão:

   ```bash
   sudo systemctl enable --now doers-whatsapp-native-activation.timer
   ```

5. Conferir os três, sem erro no registro, e o PID de `steve-gateway` igual ao anotado.

| Se aparecer | Significa | Fazer |
| --- | --- | --- |
| "Aguardando recarga" (409) | Uma configuração mudou depois que o Hermes subiu | Nada quebrou. Reiniciar o Steve pede ok do titular |
| Privado "não confirmado" | As fontes do Hermes discordam, ou uma não pôde ser lida | Descobrir qual, sem copiar valores para fora do servidor |
| Consulta indisponível (503) | Arquivo, Node ou processo diferente do esperado | Conferir os passos 3 e 4 da publicação |

## Desfazer

```bash
sudo systemctl disable --now doers-whatsapp-native-activation.timer doers-whatsapp-native-pairing doers-whatsapp-status
```

Devolver as cópias guardadas e rodar `sudo systemctl daemon-reload`. A tela volta a ficar indisponível, e a conversa pelo WhatsApp continua.

Se o Hermes voltar para a 0.23.1, estes serviços também precisam das units e dos valores antigos: o código serve às duas versões, mas o Node e os resumos são outros.
