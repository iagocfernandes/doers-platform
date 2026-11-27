# Frente F — transição de rotinas WhatsApp para Hermes

Base local `9bc3668`. Esta entrega é um desenho e ensaios isolados: não há ferramenta de migração operacional habilitada, nenhum banco real foi lido e nenhum envio foi feito.

## Fontes e autoridade

| | WhatsApp legado em `ab68f10` | Cron Hermes 0.23.1 |
| --- | --- | --- |
| Cadastro | SQLite `wa_dm_routines`, chave composta por escopo, pessoa, conversa, mensagem, hora, minuto e dias úteis | `cron/jobs.json` e `cron/executions.db` de um perfil Hermes |
| Agenda | Privado, diário ou dias úteis, `America/Sao_Paulo`; `next_run` em epoch | Expressão, fuso e próxima ocorrência por job; pausas e retomadas nativas |
| Disparo | Worker do broker a cada 10 segundos; exige readiness e revalida autorização | Scheduler nativo do perfil, claim e ledger de execuções |
| Evidência | Avança `next_run` com CAS **antes** de enviar. Não registra recibo durável; erro e atraso de 15 minutos ou mais podem perder a ocorrência | Claim e ledger identificam ocorrência; `completed_occurrence` só reconhece conclusão registrada. `unknown`, falha ou registro podado não comprovam entrega |

O cron Hermes é a autoridade desejada para agenda, pausa e retomada após o corte. O transporte e as autorizações WhatsApp continuam sob a frente B. O scheduler legado não tem pausa seletiva nem cerca de corte comprovada; apagar uma linha não interrompe um envio já reivindicado. `create_job` gera ID aleatório e não fornece idempotência de criação por chave externa. Uma mensagem Hermes gerada pelo agente também não garante reprodução literal do texto legado; destino, autorização e modo de entrega devem ser demonstrados antes da migração.

`ab68f10` não é ancestral da base `9bc3668`, e nela não há implementação `wa_dm_routines`. A existência ou atividade dessa linha no ambiente instalado precisa ser comprovada antes de planejar qualquer corte; o histórico Git, isoladamente, não comprova seu estado atual.

## Contrato proposto para o corte

1. Em janela coordenada, confirmar o SHA realmente instalado e fazer inventário e backup protegidos. Reconciliar cada linha pelo vínculo `(organização, agente, perfil)` e pela chave composta legada inteira. Usar identificador opaco com HMAC/chave privada versionada e manter o vínculo privado e durável; não incluir mensagem, telefone ou chave em logs. Preservar frequência, fuso, destinatário e o instante `next_run`.
2. Instalar e comprovar uma cerca durável que bloqueie tanto novas criações/cancelamentos quanto novos claims legados e alterações concorrentes do job Hermes durante o corte; drenar e comprovar o término dos envios já reivindicados. Esperar um número fixo de segundos não comprova ausência de envio em voo. O legado atual não registra esse estado: se um resultado anterior ao corte for desconhecido, suspender a transferência e reconciliar com evidência externa e revisão humana.
3. Preparar no perfil autorizado um job Hermes **pausado** por linha e registrar seu vínculo. Como cadastro Hermes e registro de migração são armazenamentos distintos, é necessário um único coordenador cercado e uma marca opaca estável no job: após queda entre criação e vínculo, localizar exatamente um candidato e conferir sua configuração. Zero candidatos permite preparar; dois candidatos, configuração diferente ou identidade incerta bloqueiam o corte. A busca isolada não é um lock e não evita duas criações concorrentes.
4. Reconciliar novamente, ainda com ambos os disparos bloqueados. O próximo instante, timezone, destino, permissões, texto e política de atrasos devem coincidir com a decisão aprovada. Após confirmar exclusivamente Hermes como autoridade, ativar o job e verificar leitura nativa. Se houver uma ocorrência de fronteira vencida ou resultado de entrega desconhecido, registrar incidente e exigir decisão humana; não reenviar automaticamente.
5. Na reversão, pausar Hermes e drenar execuções e entregas, reconciliar ocorrências e próximo instante, e somente então retirar a cerca legada. Não manter os dois emissores ativos. Preservar o cadastro legado para auditoria e recuperação.

A chave de ocorrência proposta é `(identidade opaca da rotina, instante agendado em UTC)`. Para prometer uma única entrega mesmo depois de queda durante um envio, o destino precisa aceitar uma chave idempotente durável ou fornecer recibo consultável associado à mesma ocorrência. O legado não registra essa prova, e esta entrega não comprova que o transporte WhatsApp a oferece. Sem esse contrato, o resultado após uma confirmação perdida é **indeterminado** e requer reconciliação humana; não é possível prometer entrega exatamente uma vez.

## Evidências e limites locais

- `backend/test_transition_hermes_native.py` cria apenas um job e ledger em home temporária, com `deliver=local`, auditoria que bloqueia rede/processos e escritas externas. No Hermes real, verifica criação pausada em dias úteis às 09:00 no fuso de São Paulo, busca do marcador após interrupção simulada, retomada, claim exclusivo, registro sintético de conclusão, pausa e recusa da mesma ocorrência após retomada. A marca `delivered` no ledger é sintética, não recibo de WhatsApp. Não inicia tick nem scheduler.
- A fixture de transição simula o fence, coordenador e sink idempotente; estes componentes ainda não existem como contrato operacional entre os dois schedulers. Seu resultado comprova as propriedades **sob essas hipóteses**, não a entrega única real.
- Antes da janela humana, faltam: versão/SHA instalados, inventário real protegido, implementação da cerca e do dreno, equivalência exata de payload/destino/autorização com a frente B, confirmação do próximo instante e política de atrasos, contrato de idempotência ou recibo do transporte e ensaio em canário autorizado. A janela de produção e qualquer disparo ficam com o chat principal e Iago.

Execução local (dependências descartáveis):

```sh
python3.12 -m venv /tmp/doers-frente-f-transicao-venv
/tmp/doers-frente-f-transicao-venv/bin/pip install -r backend/requirements.txt 'ruamel.yaml==0.18.16' 'croniter==6.0.0'
DOERS_HERMES_DEPS=/tmp/doers-frente-f-transicao-venv/lib/python3.12/site-packages \
  /tmp/doers-frente-f-transicao-venv/bin/python -m unittest \
  backend.test_routine_cutover_fixture backend.test_transition_hermes_native -v
```

A fixture usa bancos separados para cadastro legado, coordenação, destino Hermes e recibos simulados. Ela exercita queda após criação e antes do vínculo, queda antes e depois da retomada, coordenadores concorrentes sob a cerca simulada, e perda da resposta após recibo no sink idempotente. Uma repetição concorrente usa o mesmo recibo; se o payload mudou depois de uma confirmação perdida, a fixture bloqueia a repetição. Também bloqueia destino divergente, duplicado, ocorrência vencida e envio legado em estado indeterminado; pausa, repetição após a pausa, equivalência de offsets em UTC e perfis separados são verificados. O teste modela **um lembrete por perfil**, com pausa sem envio em andamento; ele não demonstra cancelamento de entrega já iniciada, não implementa processamento em lote e não integra o fence com o worker antigo. O próximo horário legado é fornecido pela fixture, não calculado pelo worker real. O marcador e a exclusão mútua são hipóteses do coordenador da fixture, não garantias do Hermes ou do WhatsApp atuais.

O sink e o emissor da fixture também consultam a autoridade simulada. O scheduler Hermes atual não consulta esse estado: após retomar um job ele pode executá-lo antes de o coordenador terminar o registro do corte. A implementação futura precisa observar e reconciliar qualquer ocorrência nessa janela sem rearmar o mesmo instante; se não puder confirmar o resultado, deve parar para revisão humana. A fixture também pressupõe bloqueio de alterações externas do job durante a transferência e evita retomar novamente um job já ativado; uma repetição depois de concluído o corte não desfaz uma pausa feita pela pessoa.
