# Frente F: inventário e reconciliação inicial

Base local: `0b45ac698b2f19f874ec6057fc0d92243824d323`. O SHA e o runtime instalados no host do Steve não foram confirmados nesta sessão. Nenhum resultado abaixo é aceite real na Doers.

## Comparação reproduzível por perfil

Execute `python -m unittest backend.test_profile_scoping.ProfileScopeTests.test_inventory_identifiers_states_and_unavailable_source` com as dependências de `backend/requirements.txt`. O teste cria arquivos temporários diretamente, fora da Doers:

| Perfil de teste | Fonte | Identificador | Estado esperado e observado |
| --- | --- | --- | --- |
| Steve (`default`) | skill local | `external-created` | desativada |
| Especialista (`alpha`) | skill local | `external-created` | ativada |
| Steve (`default`) | cron | `outside-default` | pausado |
| Especialista (`alpha`) | cron | `outside-alpha` | agendado |
| Especialista (`empty`) | cron ausente | — | cobertura indisponível |

Na primeira rodada, o identificador da skill acima era relativo à pasta local; a segunda rodada abaixo substitui `source_identifier` pelo `load_name` nativo. `id` continua sendo um hash usado pela interface. A leitura de skills é explicitamente parcial: não representa o conjunto nativo completo nem prova disponibilidade no canal. Itens de fontes externas, precedência, colisões, plugins e filtros do runtime precisam ser reconciliados usando o runtime instalado no contexto autorizado. Uma skill omitida por erro ou limite também impede afirmar paridade. O teste prova projeção de fixtures, não equivalência com o resolver nativo.

O painel projeta `cron/jobs.json` do perfil, inclusive pausados e itens criados fora do painel. A leitura direta evita chamadas nativas que possam reparar o arquivo, mas não demonstra equivalência integral com `list_jobs(include_disabled=True)` e seus dados de execução. Confirmar versão instalada, timezone e projeção antes de declarar cobertura nativa completa. Alterações pelo painel devem ser relidas no Hermes e vice-versa no aceite real.

## Agenda WhatsApp e memória

Na linha `ab68f10`, `wa_dm_routines` é uma tabela SQLite própria do gateway, com chave composta por escopo, pessoa, conversa, mensagem, hora, minuto e dias; não existe ID de cron Hermes correspondente. Usa `America/Sao_Paulo`, avança `next_run` por compare-and-swap antes de enviar e só trabalha em condições específicas de organização e gateway. Falhas de entrega não têm histórico recuperável demonstrado. A linha não é ancestral de `origin/main`; confirme o SHA realmente instalado e faça inventário protegido da base real antes de definir equivalência linha a linha, estratégia de corte, deduplicação, preservação de destinatário e rollback. Não transferir disparos nesta entrega.

A memória lê `memories/MEMORY.md` e `USER.md` do perfil e a edição existente tem efeito em sessões futuras. Falta demonstrar, no Steve e em especialista reais, ensinar uma preferência, corrigi-la e confirmar seu uso em conversa nova; testes de leitura e isolamento não comprovam uso pelo modelo.

## Snapshot histórico local (não é o runtime instalado)

O preseed local de 11/11 contém 59 arquivos de skill no Steve e 40 no `product-engineer`; os 40 caminhos são subconjunto dos 59 e não há desativações configuradas nesse snapshot. É uma contagem de arquivos, não comparação com o resolver nativo. O cron histórico do Steve contém os IDs `96e94da307b2`, `05e25325cf77`, `ecba7db742ef`, `7f04bf00d737`, `a1d6f78cdd0c`, `1e76313bec3c`, `e9d07a66aed5`, `0fe3828e44cb`, `3ed4e309cdf5`, `9c55a125104f`, `93f892921cda` e `a685ff4f1dff`: todos têm `enabled=false`; cinco têm `state=paused` e sete têm `state=scheduled`. A projeção exibe os desativados como pausados e agora também preserva `source_state`; o significado nativo dessa combinação precisa ser conferido no runtime da versão instalada.

## Descoberta nativa local — segunda rodada

Com Hermes 0.23.1 disponível, `process_payload` usa o catálogo nativo no home do perfil autorizado, incluindo `skills.create_dir` e `skills.external_dirs`, respeitando precedência, ambiguidade e estado desativado. O identificador exposto agora é o `load_name` nativo; caminhos absolutos não são expostos. Arquivos inacessíveis, inválidos ou que cruzam links simbólicos continuam omitidos e contados; detalhes podem ser omitidos pelo limite de leitura. Se o runtime ou a configuração não puderem ser usados, a leitura local permanece parcial. A descoberta nativa também permanece marcada como parcial: não inclui plugins e depende do diretório de trabalho e das condições de plataforma, ambiente e aplicativos da consulta.

Teste reproduzível com o runtime temporário instalado nesta máquina: `/private/tmp/doers-frente-f-venv/bin/python -m unittest backend.test_hermes_native_inventory -v`. Os caminhos podem ser substituídos por `DOERS_HERMES_RUNTIME`, `DOERS_HERMES_DEPS` e `DOERS_HERMES_PYTHON`. As fixtures comparam identificadores e estados com `find_all_skills`, exercitam fonte externa, precedência, desativação, restrição de canal e alternância Steve → especialista → Steve no mesmo processo. O teste não usa perfis reais, não altera cron e não substitui aceite na instalação publicada. O resolver `_skill_catalog` é privado no Hermes 0.23.1; compatibilidade com a versão instalada precisa ser confirmada e uma falha retorna ao fallback parcial.
