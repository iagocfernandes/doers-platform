# Transcrição de áudios do WhatsApp no gateway nativo (Gustavo)

## Causa (comprovada em 11/12/2026)

Com o broker desligado (`DOERS_WHATSAPP_ACCESS_MANAGED=0`), o áudio passa por `gateway/run_inbound_transcription.py` do Hermes. Todas as falhas desde 30/11 registram o mesmo erro em `home/logs/gateway.log` / `agent.log`:

```
2026-12-10 00:13:50,234 INFO gateway.run: Voice transcription failed for /tenant/home/cache/documents/native-inputs/89ee…/aud_79de1ee841d5.ogg: No STT provider available. Install faster-whisper …
```

Mais 7 linhas iguais (30/11, 01/12 ×3, 02/12, 09/12, 10/12 16h29). O Hermes nem tentou transcrever:

- o gateway roda em `/opt/tenant-venv` (**Python 3.14**), sem `faster_whisper`; o modelo e as dependências ficam em `/opt/doers-voice` e servem só ao `/usr/bin/python3.13`;
- não há `stt:` no `config.yaml` do tenant, e a autodetecção não encontra backend local nem chave de nuvem;
- o `HERMES_LOCAL_STT_COMMAND` não resolveria: para `.ogg` ele exige `ffmpeg`, que não existe na imagem.

A hipótese do PyAV também se confirmou, mas como causa secundária. `faster_whisper 1.2.1` chama `av.open(..., metadata_errors="ignore")`, e o `av 19.0.2` responde `TypeError: open() got an unexpected keyword argument 'metadata_errors'`. Por isso o contorno do Steve (skill `transcrever-audio-local` com `decode_audio`) falha, e instalar o faster-whisper no venv do gateway também falharia. O transcritor de `/opt/doers-voice` já decodifica com PyAV direto e não sofre disso.

O transcritor do repositório (`backend/whatsapp_voice.py` → `deploy/tenants/whatsapp_voice_stt.py`) só entra com o broker (MANAGED=1).

## Correção

- `deploy/tenants/whatsapp_voice_stt.py`: novo modo `--input/--output/--language`, que é o contrato do provedor `stt.providers.<nome>: type: command` do Hermes. Aceita até 25 MiB e 15 min, em qualquer container que o PyAV leia (ogg, m4a…). O modo stdin do broker não muda: Ogg com até 1 MiB e 60 s.
- `deploy/tenants/configure_voice_stt.py`: grava no `config.yaml` o bloco `stt` (`provider: doers_voice`). Preserva as outras chaves e usa o `atomic_config_write` do Hermes. O comando sobrescreve `PYTHONPATH`, porque o gateway exporta o caminho dos pacotes do 3.14.
- `deploy/tenants/test_whatsapp_voice_stt.py`: dublês que imitam a assinatura do PyAV 19, limites, contrato do broker, merge da config e decoder PyAV real (este roda só na imagem).

Verificado no container de produção, sem alterar a config: o despachante real do Hermes (`_route_stt_provider`) transcreveu o áudio de 10/12 (12,5 s) pelos dois modos, com `success=True`, provedor `doers_voice` e cerca de 3 s. Um áudio sintético de ~4 min levou 93 s (o container tem 1 CPU); 15 min devem levar uns 6 min.

## Plano de implantação (aguarda aprovação)

Fora das janelas das rotinas (6h30–6h40 e 19h–19h10 nos dias úteis).

**Fase 1, sem reinício.** O Hermes relê `stt` do `config.yaml` a cada áudio, e o script do modo stdin já está na imagem `56b85f9`:

```sh
H=/srv/doers/tenants/gustavo/home
sudo cp -p $H/config.yaml $H/config.yaml.bak-20261211-stt
sudo docker exec -i doers-gustavo-runtime /opt/tenant-venv/bin/python3 -S - --mode stdin --echo-transcripts false \
  < deploy/tenants/configure_voice_stt.py
```

O primeiro comando é executado na VPS e o segundo a partir deste checkout, via `ssh doers-vps`. Efeito imediato: notas de até 60 s passam a ser transcritas. As mais longas continuam com o marcador atual.

**Aplicada em 11/12/2026 às 13h12 BRT**, com backup `config.yaml.bak-20261211-stt`. O writer do Hermes reindentou listas e trocou `null` por vazio; os dados, fora `stt`, são idênticos ao backup. Na config ao vivo, `transcribe_audio(…, 'gateway')` transcreveu o áudio de 10/12 com `doers_voice`. O container seguiu saudável e sem erros no log.

`echo_transcripts` só vale após um reinício. Até a fase 2, o gateway em execução manda de volta `🎙️ "…"` com cada transcrição. Se o eco for preferível, use `--echo-transcripts true`.

**Fase 2, com nova imagem e reinício.** Gerar a imagem com este commit e aplicar pela janela de `config_reload.py --apply --reload-config --target-image … --target-image-id … --source-release … --commit …` (ver `deploy/tenants/CONFIG-RELOAD.md`). Com a imagem nova no ar:

```sh
sudo docker exec doers-gustavo-runtime /opt/tenant-venv/bin/python3 -S \
  /opt/platform/deploy/tenants/configure_voice_stt.py --mode file
```

Não trocar para `--mode file` antes da imagem nova: o script antigo ignoraria os argumentos e todo áudio voltaria a falhar.

**Reversão:** restaurar `config.yaml.bak-20261211-stt`. Vale no áudio seguinte, sem reinício.

## Verificação com áudio real

1. Enviar uma nota de voz curta, menos de 60 s, ao Steve pelo chat do Iago. Na fase 2, mandar também uma de 2 a 3 min.
2. Nos logs deve aparecer `Transcribed aud_….ogg via command STT provider 'doers_voice' (N chars)`, e a nova nota não deve gerar `Voice transcription failed` (hoje são 8 em `gateway.log`):
   ```sh
   sudo grep -hE "doers_voice|Voice transcription failed" /srv/doers/tenants/gustavo/home/logs/{gateway,agent}.log | tail -5
   ```
3. No `state.db`, a mensagem do usuário deve trazer a transcrição entre aspas, e não `[voice message could not be transcribed automatically…]`.
4. A resposta do Steve deve tratar o conteúdo, sem pedir texto e sem recorrer à skill `transcrever-audio-local`.
