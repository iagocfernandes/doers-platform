# Frente F — integração com os caminhos presentes

Base `e6bcb7d`. Esta rodada **não liga o ledger ao cron nem ativa a transição**: os pontos necessários não estão no código integrado, e inferir uma ocorrência a partir de uma mensagem comum quebraria o isolamento. Nenhum scheduler ou envio real foi executado.

## Caminhos comprovados

- `backend/app.py` e `backend/assistant_mcp.py` encaminham alterações de rotinas para `ControlBroker` em `backend/broker.py`; este usa `cron.jobs` para editar, pausar e retomar. Não cria, reivindica ou executa ocorrências. Um bloqueio apenas nesses comandos não cercaria jobs criados fora da Doers nem o scheduler nativo.
- `backend/whatsapp_access_broker.py:deliver` revalida a política e emite tíquete para `/send`, mas seus chamadores são conversas e ações; o contexto não contém uma identidade comprovada de ocorrência, instante agendado ou correspondência cross-scheduler. Não se pode aplicar a deduplicação de rotinas por suposição ou alterar o comportamento desses envios.
- `wa_dm_routines` e seu worker estão em `ab68f10`, não em `e6bcb7d`. Aquela versão faz criação/cancelamento, claim e envio próprios; sem o código instalado e sem substituir também as escritas e o worker antigos, o SQLite desta cerca não impede sua execução.

## Contrato que falta comprovar e integrar

1. Confirmar SHA, processos ativos, banco e schema do legado instalado; integrar criação, cancelamento, claim e envio **todos** no mesmo SQLite e mesma cerca. Drenar workers anteriores que possam ignorá-la.
2. Fixar versão e caminho de instalação do Hermes efetivo. Na fonte oficial local 0.23.1, o tick atualiza `next_run_at` antes da execução; um hook apenas no executor pode perder o slot. Existem caminhos de tick, provider e execução manual, que precisam de identidade e instante confiáveis antes do avanço. O manual pode omitir o instante agendado.
3. Definir vínculo persistente e autenticado entre organização, agente, perfil, owner, chave da rotina legada, job Hermes, instante e `execution_id`. A fila nativa deduplica por `execution_id`, insuficiente para identidade comum entre os dois agendadores. Provar restauração e concorrência também nos processos reais, com essa identidade.
4. Interceptar todas as entregas reais e obter resultado por destino. `_deliver_result` no Hermes pode suprimir ou enviar a múltiplos destinos e seu retorno não é recibo. O bridge WhatsApp inspecionado retorna `messageId` quando disponível, mas não prova idempotência por chave fornecida e timeout não cancela necessariamente o envio. A política/tíquete Doers precisa ser aplicada ao caminho do cron; o adapter nativo observado não fornece esse tíquete.
5. Validar a imagem/runtime instalada: o overlay na base espera trecho de bridge diferente da fonte 0.23.1 local. Confirmar configuração privada de opt-in por perfil, autenticidade do owner, disponibilidade do ledger e falha fechada, sem fallback para execução não cercada. Restaurar após corte exige cercar e drenar Hermes antes de reabrir o legado; não há implementação comprovada desse caminho.

6. Criar e validar recuperação dos claims `admitted`: após o commit do claim legado, `next_run` já avançou e a varredura normal não reencontra a ocorrência se o processo parar antes do encaminhamento. A recuperação precisa consultar o ledger e a linha legada, revalidar owner, destinatário, política e digest, e disputar `begin_forward` por CAS. `forwarding` e `unknown` não podem ser reenviados automaticamente. O `AccessStore` observado suporta somente `default`; sua vinculação entre pessoa e JID precisa ser preservada.

## Entrega segura nesta rodada

`FenceStore.restore_legacy` aborta apenas uma drenagem **antes** do corte e somente após reconciliação de todas as ocorrências pendentes. Serializa restauração e corte na mesma transação; exige atestação externa nova por tentativa de drenagem, auditada, e permite replay imediato idempotente após reinício. Não verifica a atestação e não opera workers. Não restaura depois de a autoridade passar para Hermes.

Testes sintéticos: `python3.12 -m unittest backend.test_routine_fence_restore backend.test_routine_delivery_fence backend.test_routine_forwarding -q`. Eles exercitam reconciliação, reinício, replay, reuso de atestação e corrida de restauração contra corte em conexões separadas. Não comprovam integração operacional nem entrega WhatsApp.
