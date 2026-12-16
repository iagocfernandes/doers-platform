# Melhorias da call — publicação de 14/11/2026

## Resultado

Publicado em `https://doers.srv1954243.hstgr.cloud/`, imagem `doers-platform:20261114-work-context-v3`, ID `sha256:69100051269a031b7e2f5bb65f628294f61efc37d848b6af72e7eacee65dc51e`. Fonte preparada em `/srv/doers/platform/releases/20261114-work-context`; 74 arquivos de backend/assets conferidos por SHA-256 antes da troca. Doze assets publicados conferidos contra a fonte local após a ativação. O app Mac carrega a mesma origem; atualizar a janela aplica esta UI, sem novo instalador.

- **Trabalho:** API privada por organização/agente/usuário, CRUD com revisão otimista e idempotência, filtros Hoje/atenção/abertos/concluídos, resultados e vínculo com a conversa/execução de origem. Tabelas SQLite aditivas no banco existente da ponte Office; nenhuma mudança no Supabase. Owner/operator gravam; viewer lê somente os próprios registros. Escopo de compromisso não concede acesso às conversas privadas de colegas.
- **Contexto:** botão Conversar sobre isto em rotina, processo e memória; sugestões preenchem rascunho sem enviar. A conversa usa o mesmo histórico real do Office. Contexto anexado aparece em disclosure legível, fechado por padrão. Registrar compromisso abre um formulário, sem criar ou executar automaticamente.
- **Clareza:** processos explicam como usar, exemplos e rotinas configuradas relacionadas; Configurações de IA separa provedor de canais/ferramentas. Visão geral só apresenta atenção quando há pendências relevantes. Anexos/áudio aparecem também na primeira abertura fria do composer após carregar as permissões, preservando rascunhos e players.
- **Presença:** destinos livres reservados entre dez perfis, circulação por corredores e pausas em café/lounge/biblioteca; execução observada direciona à mesa e reuniões mantêm sua sala. Evidência nativa recente das conversas complementa o polling dos perfis. A animação não altera dados do Hermes nem inventa trabalho.

## Validação

152 testes Python passaram localmente e na imagem Linux preparada, com rede desativada, raiz readonly e capacidades removidas. O backend dessa imagem é idêntico ao publicado; as revisões posteriores foram de assets. `npm run check` e os sete checks DOM/integração de Trabalho, contexto, call, movimento, reuniões, mídia e gravação passaram. Movimento: 676 pares de rotas, 4.134 segmentos livres, dez perfis em ciclos por seis minutos simulados, mudanças rápidas, reuniões/revisão/encerramento, polling estável, estados desconhecidos, pausa com janela oculta, movimento reduzido e limpeza.

Navegador fixture: criação, persistência, edição/conclusão, conversa contextual real sobre transporte nativo fictício, registro vinculado e retorno à conversa. Em viewport móvel, tabela vira cartões e largura do documento não excede o viewport observado de 333px CSS. Nenhuma conversa ou execução real foi disparada para produzir dados de teste.

Produção: health 200; rota Trabalho sem sessão 401; leitura privada pela identidade Unix do painel respondeu `office-local-work`, zero itens existentes e notificações externas desativadas. Ponte Office com duas threads, ativa e sem reinício automático. Escritório autenticado carregou dez perfis e deslocamento idle foi observado no DOM publicado. Evidências em `test-results/call-improvements/`.

## Limites explícitos

Prazos são registros visíveis no painel; não há scheduler de lembretes/cobranças externas. Atribuir um compromisso ao agente não dispara IA. Resultado manual é registro do usuário, não comprovação de entrega externa. Até 500 compromissos por escopo, lista limitada a 100 e aviso de cobertura; paginação permanece pendente. Hoje usa o dia local do usuário; os contadores de atenção do backend usam São Paulo. Não há sincronização ClickUp/WhatsApp, extração automática de compromisso por áudio, segregação pessoal/postos/MídiaPro nem catálogo de ferramentas self-service neste ciclo.

Reuniões mantêm os participantes na sala até o encerramento explícito, inclusive após revisão do resultado. Uma conclusão nativa não apaga trabalho independente observado no perfil sem identidade comum; aguarda a próxima leitura do perfil. Trabalho que começa e termina entre leituras, fora das conversas observadas, pode não gerar movimento visível. Não prolongamos o estado Em execução para ornamentar o mapa.

## Operação e rollback

Antes da troca não havia runs ativos ou incertos no Office. Backup consistente do SQLite, compose, alvo do symlink e estados dos serviços em `/srv/doers/platform/rollback-before-work-context-20261114`, diretório 0700, banco 0600. Imagem anterior preservada com tag `doers-platform:rollback-before-work-context-20261114`.

Somente `doers-office.service` foi reiniciado, PID2027610 → 2294720; somente o contêiner panel foi recriado. Gateway Steve manteve PID2205554, controle PID2027681 e provedor João PID2186704; todos ativos e NRestarts0 antes/depois. O gateway/credenciais/WhatsApp não foram reiniciados ou alterados.

Rollback: restaurar compose e alvo do symlink do backup, reiniciar somente a ponte Office e recriar somente panel. **Preservar o banco atual**, inclusive novas tabelas; restaurar o snapshot apagaria alterações feitas depois da publicação. O código antigo ignora as tabelas aditivas.
