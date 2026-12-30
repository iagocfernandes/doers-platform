# Janela: religar a tela do WhatsApp com o Hermes 1.0.8

**Executada em 30/12/2026, com o ok do titular. Os três serviços estão ligados.** O resultado está no fim.

A conversa do Steve pelo WhatsApp já funciona. Esta janela só devolve a tela **Canais → WhatsApp** do painel. Nenhum agente reinicia e nenhum contêiner de cliente é tocado.

O código foi provado antes em cópia, com as duas versões do Hermes e uma conexão falsa do WhatsApp.

## O que muda na leitura

| Ponto | Na 0.23.1 | Na 1.0.8 |
| --- | --- | --- |
| Situação da ponte | Pergunta direta | O painel confere se a ponte é a certa e só então mostra a senha da sessão |
| Arquivos do Hermes | Pasta comum | Pasta comum ou o atalho criado na troca de versão |
| Quem fala no privado | Ajuste lido na ponte | Ajuste lido no Hermes, de todas as fontes dele. Se elas discordam, a tela mostra "não confirmado" |

## Como estava no servidor

Lido em 30/12/2026, sem mudar nada:

- Os três serviços estão parados e desabilitados. O Steve está ativo.
- Os três rodam de uma só pasta, do root: `/srv/doers/platform/releases/steve-whatsapp-onboarding-284ca5e63934/observer`.
- Os resumos do Node e da ponte ficam na própria unit de `doers-whatsapp-native-pairing`. Não há arquivo `.env` separado.
- A pasta do Node é `node-26.15.1-linux-x64`, como o código espera.
- Não há código de conexão pendente.

**Não instale as units do repositório por cima:** elas citam um arquivo e uma pasta que não existem lá. Esta janela muda só as linhas abaixo nas units instaladas. O instalador `steve-whatsapp-release.py` ainda é da 0.23.1 e não entra nesta janela.

## Antes

1. Conferir que ninguém está publicando e que `steve-gateway` está ativo. Anotar o PID dele.
2. Ler de novo os dois pontos de parada. Se a pasta do Node for outra, ou se o segundo comando listar algo, **parar**. Com conexão pendente, o último serviço trocaria a sessão do WhatsApp.

   ```bash
   sudo ls /srv/doers/steve-runtime/tools
   ```

   ```bash
   sudo find /srv/doers/steve/platforms/whatsapp -maxdepth 1 \( -name '.doers-whatsapp-ready-*' -o -name '.doers-whatsapp-pair-*' \)
   ```

3. Guardar cópia, com os mesmos donos e permissões, das três units, do drop-in `doers-whatsapp-status.service.d/70-doers-number.conf` e de `/etc/doers/whatsapp-native-pairing-cutover.json`.

## Publicar com os serviços parados

1. Criar a pasta nova `/srv/doers/platform/releases/steve-whatsapp-tela-<commit>/observer`, do root e sem escrita para os outros. Ela recebe a pasta `vendor` atual e os mesmos arquivos de `backend` e `deploy` da pasta antiga, agora na versão do commit aprovado, mais dois que a pasta antiga não tem e o código novo exige: `backend/service_protocol.py` e `backend/profile_config_lock.py`. A pasta antiga fica como está.
2. Conferir o resumo de cada arquivo contra o commit e a importação dos três módulos.
3. Trocar somente estas linhas:

   | Arquivo | O que muda |
   | --- | --- |
   | Drop-in `70-doers-number.conf` | `WorkingDirectory` para a pasta nova |
   | `doers-whatsapp-status.service` | Caminho do Node |
   | `doers-whatsapp-native-pairing.service` | `WorkingDirectory`, `PYTHONPATH`, caminho do Node e os dois resumos abaixo |
   | `doers-whatsapp-native-activation.service` | `WorkingDirectory` para a pasta nova |
   | `whatsapp-native-pairing-cutover.json` | `bridge_script_hash`, `version_file` e `version_sha256` |

   | Campo | Valor |
   | --- | --- |
   | `DOERS_PAIRING_NODE_SHA256` | `6ed25b3b5f44fc7cc4802bd4e71535b0a55a0b693f4d60c7f134b0ee06042a33` |
   | `DOERS_PAIRING_BRIDGE_SHA256` | `b4f0ae20b022a6a7fb563adc6a263d5be053c71cd7851237c71506661914488e` |
   | `bridge_script_hash` | Os 16 caracteres que o comando abaixo mostra |
   | `version_file` | Sempre o `deploy/whatsapp_native_pairing_cutover.py` da pasta nova |
   | `version_sha256` | O resumo desse mesmo arquivo |

   Na 1.0.8, `bridge_script_hash` cobre dois arquivos da ponte. Rodar dentro da pasta nova:

   ```bash
   sudo python3 -B -c 'from pathlib import Path; from backend.whatsapp_native_policy import bridge_script_hash as h; print(h(Path("/srv/doers/steve-runtime/source/scripts/whatsapp-bridge/bridge.js").resolve()))'
   ```

4. Conferir o resumo do Node e da ponte. Se um deles não for o da tabela, **parar**:

   ```bash
   sudo sha256sum /srv/doers/steve-runtime/tools/node-26.15.1-linux-x64/bin/node /srv/doers/steve-runtime/source/scripts/whatsapp-bridge/bridge.js
   ```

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
| Consulta indisponível (503) | Arquivo, Node ou processo diferente do esperado | Conferir as linhas trocadas e os resumos |

## Desfazer

```bash
sudo systemctl disable --now doers-whatsapp-native-activation.timer doers-whatsapp-native-pairing doers-whatsapp-status
```

Devolver as cópias guardadas e rodar `sudo systemctl daemon-reload`. A pasta antiga continua no lugar. A tela volta a ficar indisponível, e a conversa pelo WhatsApp continua.

Se o Hermes voltar para a 0.23.1, estes serviços também precisam das units e dos valores antigos: o código serve às duas versões, mas o Node e os resumos são outros.

## Resultado, 30/12/2026

- Código do commit `747c653` (PR #204), em `/srv/doers/platform/releases/steve-whatsapp-tela-747c653a217bf88b224991930e82e3caa7f920c5/observer`. Os 18 arquivos têm o mesmo SHA-256 do commit.
- Revisão independente feita pela sessão que executou a janela, que não escreveu o código. Nenhum defeito encontrado.
- **Leitura:** conectado, permissões confirmadas pelo Hermes. Foi conferida pelo serviço, só com situação e contagens; nenhum número ou contato saiu do servidor.
- **Código de conexão e conclusão:** ligados, sem erro no registro. Nenhuma conexão pendente antes de cada um.
- O Steve não reiniciou: mesmo processo antes e depois. Nenhum contêiner mudou.
- Cópia para a volta: `/var/lib/doers-tela-whatsapp-copia-747c653a217bf88b224991930e82e3caa7f920c5/copia.tgz`, só do root.

**Ainda não comprovado:** a tela aberta no painel com a conta do titular, e uma conexão nova por código.
