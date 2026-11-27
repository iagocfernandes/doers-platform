# Frente F — candidato para aceite de leitura

Base local: branch `codex/frente-f-cerca-integracao`, depois de `323c6b4`; execução e publicação coordenadas separadamente. A consulta observada no Steve está documentada em `frente-f-runtime-steve-20261127.md`. Ela não é aceite da interface publicada.

O painel identifica Skills pelo identificador resolvido pelo Hermes, mantém ativação desconhecida como desconhecida e sinaliza inventário parcial, omissões e indisponibilidade. Skills continua consultável quando a fonte de Rotinas falha. O vínculo de uma Skill com uma rotina é exibido somente por identificador exato, e sua ausência em inventário parcial não é afirmada.

Rotinas preserva estados cancelado, concluído, erro e inconsistência, sem tratar `enabled` isolado como prova de execução futura. Resultado de execução, sinal de envio e histórico são apresentados separadamente. O registro de envio no Hermes não comprova recebimento ou leitura; uma falha no ledger pode representar resultado incerto. A confirmação após edição verifica o perfil antes de substituir o snapshot. Nenhuma rotina é executada pelo painel.

No aceite coordenado: abrir Skills e Rotinas no perfil default do Steve; verificar identificadores/estados contra o Hermes no mesmo contexto, os avisos de cobertura e a distinção entre execução e envio. Conferir um perfil especialista e testar indisponibilidade com fixture ou janela coordenada. Não alterar, disparar nem migrar agendamentos durante essa leitura. Histórico ausente continua distinto de histórico vazio e os limites de cobertura permanecem visíveis.
