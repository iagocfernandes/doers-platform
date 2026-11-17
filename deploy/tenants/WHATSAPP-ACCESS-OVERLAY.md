# Fronteira nativa de permissões WhatsApp

No modo gerenciado, CLI e adapter usam obrigatoriamente a ponte e seus helpers
imutáveis em `/opt/hermes/scripts/whatsapp-bridge`. Cópias anteriores no home e
`config.extra.bridge_script` não podem substituir essa fronteira. O resolver não
consulta, atualiza ou copia arquivos do home; imagem incompleta falha fechado.

O overlay é aplicado somente à árvore de imagem `/opt/hermes`. Não habilita o modo
sozinho: `DOERS_WHATSAPP_ACCESS_MANAGED=1` é uma decisão explícita de implantação.
Sem esse opt-in, mantém o caminho nativo existente. Não executar este instalador
sobre código de produção em execução.

1. A ponte Node, antes das políticas nativas e de `extractBridgeEvent`, extrai
   somente texto atual, IDs de transporte, menções estruturadas e referência ao
   autor citado. Não baixa mídia, não lê mídia citada, não preenche os caches e
   não executa a reação automática. Eventos de mídia levam apenas `hasMedia`.
2. `_build_message_event` encaminha o evento JSON ao socket fixo
   `/tenant/sockets/access/gateway.sock` e retorna `None` inclusive em falha.
   Aceitação é rápida e durável no broker; não aguarda inferência. Falha ou timeout
   de 1,5 s descarta a entrada. `_hm_admit_event` também descarta WhatsApp legado
   antes de rotas internas, FIFO, autenticação, sessão ou contexto Hermes.
3. O broker fixa organização, binding e perfil pelo socket/processo. O cliente
   não aceita esses campos da entrada. Deduplicação, política e gatilhos AND/OR
   pertencem ao broker. Menções no corpo e comandos slash não viram evidência de
   endereçamento. O cliente não encaminha texto citado, URLs de mídia, caminhos,
   metadados nativos, ferramentas ou seleção de autoridade.
4. A última milha Node exige ticket opaco em cada execução da fila imediatamente
   antes de `sock.sendMessage`. Cada chunk pede autorização novamente. Também
   valida leitura, digitação e reação. Envio legado/standalone sem ticket falha.
   `/edit`, `/send-media`, `/send-poll` e `/send-location` são recusados no modo
   gerenciado antes de manipular arquivos. O broker precisa revalidar epoch,
   principal, destino e recursos do ticket em cada RPC.
5. Heartbeats a cada 20 s anunciam a versão 1 das fronteiras Python e Node.
   O timer Python é daemon; o Node usa `unref`. Não concedem permissão de envio.
   O broker usa validade curta para indicar capacidade disponível na interface.

## Contrato do socket

JSONL, um pedido/resposta por conexão. Sucesso está em `data`, erro em `error`;
campos ausentes, tipos incorretos e erros recusam a operação. Não existe fallback
para um `AIAgent` privado. A implantação deve restringir o socket de gateway ao
UID de runtime 22001 e manter a administração em socket separado.

| Operação | Pedido | Sucesso obrigatório |
| --- | --- | --- |
| `whatsapp_event` | `event`: `message_id`, `sender_id`, `chat_id`, `text`, `mentioned_ids`, `bot_ids`, `reply_to_bot`, `from_me`, `is_group`, `group_name`, `has_media` | `data.accepted === true` |
| `whatsapp_send_authorize` | `ticket`, `chat_id`, `kind`: `message`, `reaction`, `typing` ou `read` | `data.allowed === true` |
| `whatsapp_groups_authorize` | `ticket` de catálogo | `data.allowed === true` |
| `whatsapp_runtime_ready` | `surface`: `python` ou `bridge`, `version`: `1` | `data.accepted === true` |

Os heartbeats repetem em caso de falha, sem produzir logs de payload. O primeiro
heartbeat Python ocorre quando o adapter importa o cliente; não depende de uma
mensagem recebida.

## Contrato HTTP da ponte própria

| Rota | Payload autorizado |
| --- | --- |
| `POST /send` | `{chatId, message, doersTicket}` |
| `POST /doers/reaction` | `{chatId, messageId, emoji, doersTicket}` |
| `POST /typing` | `{chatId, doersTicket}` |
| `POST /read` | `{key:{remoteJid,id,participant?,fromMe:false}, doersTicket}` |
| `GET /doers/groups` | Header `X-Doers-Ticket` de catálogo; sem corpo |

O catálogo chama `groupFetchAllParticipating` somente após autorização. Resposta
limitada a 250 itens `{id,name,participant_count}`: sem conversas, participantes,
avatares ou URLs. O ticket permanece no contexto assíncrono HTTP, fora do payload
Baileys. Mantém a validação nativa de Host antes dessas rotas.

## Validação offline

```sh
python3.12 -m unittest discover -s deploy/tenants -p test_whatsapp_access_overlay.py -v
```

As fixtures públicas contêm apenas trechos de código nativo e uma estrutura mínima
executável; a proveniência guarda hashes dos arquivos lidos, sem configuração,
números ou mensagens reais. Os testes executam o JavaScript instalado com broker
simulado, cobrem revogação entre chunks, destino incorreto, falta de ticket,
catálogo mínimo, typing/read/reactions, bloqueio antes de mídia, ingress legado,
identidade fixa e idempotência do instalador. O teste com cópia obsoleta no home comprova a seleção exclusiva da imagem.
Um teste Node real sobre AF_UNIX verifica framing JSONL de heartbeat e autorização.

Também foi aplicado o overlay duas vezes em cópias temporárias das fontes reais
consultadas por SSH somente leitura; Python preflight e `node --check` passaram.
Isso não comprova implantação, pareamento, inferência pública ou entrega real.
A integração da imagem, a política AND/OR do broker e a publicação são etapas
separadas, verificadas pelos respectivos testes de integração.
