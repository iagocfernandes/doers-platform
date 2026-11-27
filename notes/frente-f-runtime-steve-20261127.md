# Frente F — leitura do Steve em 27/11/2026

Leitura autorizada, sem execução de cron, alteração de serviços ou envio. A candidata foi executada em memória no host, usando o Python e o diretório de trabalho do broker, HERMES_HOME do perfil `default` e UID 999. O ensaio instalou um audit hook que impede escritas Python, rede e subprocessos durante as consultas; nenhuma cópia de conteúdo do perfil saiu do host. Identificadores foram comparados em memória com chave HMAC efêmera.

| Inventário | Fonte consultada | Resultado na candidata |
| --- | --- | --- |
| Skills | `find_all_skills` inclusivo e ativo | 60/60, todas ativas; 0 divergências de identificador/estado, 0 omitidas |
| Rotinas | projeção somente leitura de `cron/jobs.json` | 13/13, 6 pausadas e 7 scheduled; 0 divergências de identificador/estado bruto |

A cobertura de skills continua parcial quanto a plugins e outros contextos. O cron foi comparado ao arquivo, **não** a `cron.jobs.list_jobs`, pois esta função pode reparar/gravar o cadastro. As duas projeções de cron usaram o mesmo snapshot lido pela candidata: isso valida projeção, não detecção de todos os possíveis efeitos de `load_jobs`. O estado pode mudar após a leitura; não houve aceite funcional na interface.

O `steve-gateway.service` e o `doers-control.service` estavam ativos. O marcador `SOURCE_COMMIT` da aplicação indicou `764e25dee0628934e6a3de4957d8381ef236583e`; é marcador, não prova isolada de integridade da instalação. A árvore Hermes instalada não fornece SHA Git nesse caminho; `pyproject.toml` indica `0.0.0`, portanto não se atribui versão pelo campo. Os SHA-256 de `cron/scheduler.py`, `scheduler_tick.py`, `scheduler_provider.py`, `scheduler_delivery.py`, `jobs.py` e `tools/skills_tool.py` coincidem com os mesmos seis arquivos da fonte oficial local identificada como 0.23.1. Isso não comprova identidade das demais partes ou overlays.

O broker WhatsApp instalado da aplicação não contém os símbolos `wa_dm_routines`, `handle_routine`, `send_due_routines` ou `doers-whatsapp-routines`. Dois processos do broker WhatsApp foram encontrados fora do diretório da aplicação Steve; não se inspecionaram agendas de outros tenants. A referência `ab68f10` condiciona o worker legado ao escopo Gustavo. Isso não prova ausência de qualquer outro worker não identificado no host.

No Hermes examinado, o tick pode avançar o próximo horário antes da execução, o provider reivindica por outro caminho e a entrega pode passar por fila ou ser direta. A próxima integração de controle requer ponto cercado antes do avanço, vínculo autenticado entre owner/perfil/job/instante/execução, recuperação de claims e recibo por destino. O código observado não demonstra esses contratos no runtime instalado; nenhuma cerca foi ligada ou migração iniciada.

## Comparação repetível

`scripts/frente-f-inventory-readonly.py /caminho/absoluto/do/perfil` usa o Python, cwd, HERMES_HOME e PYTHONPATH configurados do broker; rejeita home diferente de HERMES_HOME e não imprime nomes nem conteúdo. O ambiente deve incluir a candidata e a fonte Hermes. O hook protege apenas o processo do ensaio, não congela o estado do host nem outros processos. As listas de diferenças são HMACs efêmeros por execução e não servem para correlacionar ensaios.

Verificação local: `python3.12 -m unittest backend.test_inventory_parity backend.test_routine_fence_restore backend.test_routine_delivery_fence backend.test_routine_forwarding -q`.
