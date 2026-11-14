# Assinatura e chave de API — 13/11/2026

Publicado na área Conexões. Assinatura ChatGPT em destaque e OpenAI/OpenRouter por chave como alternativa explícita, sem fallback automático. Os dois caminhos dependem da autorização e das capacidades reais do agente. Código de autorização, cancelamento, expiração, retomada, erro e nova tentativa são estados distintos. API não abre login do ChatGPT ao tentar novamente; chave é limpa após envio/fechamento/troca de contexto. Polling preserva foco e mantém um contador. Conexões abre antes de existir gateway, rotina ou canal.

## Cliente preparado

Fazenda do João Antônio, org `6e996801-1255-4cc1-837c-388c5d1078f0`; Agente da Fazenda, ID `81aa4232-1086-4853-878f-a34b7abb892c`. Cadastro nas tabelas existentes, membership owner somente para o titular já confirmado. Nenhum convite externo. Agente permanece pausado: preparação não significa gateway ativo nem WhatsApp conectado.

Usuário de sistema `doers-joao`, UID997/GID986; serviço de provedores usa UID997/GID987 para o socket. Home privado `/srv/doers/agents/81aa4232-1086-4853-878f-a34b7abb892c/home`, modo0700. Fonte própria extraída do arquivo Hermesv0.23.1/commit3b421578 com hash original conferido; PM oficial instalou Python3.14.9 e dependências fixadas em ambiente próprio. Sem copiar credenciais, memórias ou WhatsApp do Steve. O código e os serviços existentes do Steve não foram reiniciados.

## Fronteiras

API exige Supabase Auth, membership atual, organização/agente e papel. Serviço Unix separado repete verificação do JWT e do papel, incluindo no momento de ativar a credencial. Isso é necessário porque o painel e o Steve compartilham UID999: identidade de processo sozinha não autentica o usuário. JWT fica em memória e IPC, nunca em SQLite. Viewers não recebem desafio. Cada tentativa é privada por usuário/empresa/agente, tem idempotência e prazo; cancelamento/expiração vencendo o lock bloqueiam commit tardio.

Credenciais passam somente pelo stdin privado do helper e são salvas no home por funções nativas. Saída nativa, erros crus e tokens não são retornados. Hosts API são fixos; redirecionamento e proxies herdados são recusados. OpenRouter verifica `/key` antes do catálogo. Modelo API precisa existir no catálogo. A assinatura usa a função de device-code do Hermes instalado, sem copiar um client ID para um cliente OAuth inventado e sem importar logins do Codex/Steve.

`configured`, `needs_reauthentication`, `authenticated` e `credential_validated` não equivalem a inferência comprovada. A interface informa necessidade de nova sessão; não inicia gateway, rotinas ou canais. Uma integração SIWC comercial diretamente em nome da Doers continua sendo assunto separado de elegibilidade perante a OpenAI.

## Validação

- 142 testes Python passaram na imagem Linux, sem rede, rootfs somente leitura e capacidades removidas. Incluem autenticação, tenants/atores, JWT expirado, revogação durante OAuth, falha no commit, cancelamento, redirecionamentos, modelos e ausência de segredos nas respostas/SQLite.
- Check JavaScript e testes DOM de provedor passaram. Cobrem os dois fluxos, nenhuma troca automática, retomada/retry coerentes, limpeza da chave, resposta tardia, viewer, código/URL hostis, runtime ausente e identidade/foco do diálogo durante polling.
- Smoke nativo real como UID997, rede isolada: imports/status do Hermes, sem credenciais. Assinaturas das funções nativas usadas também conferidas.
- Fluxo nativo real de assinatura recebeu desafio da OpenAI; foi cancelado imediatamente. Hashes de auth.json/.env/config.yaml permaneceram iguais. Não houve consentimento, token salvo ou inferência.
- Navegador com fixture descartável: tela dos dois métodos, desafio, cancelamento e formulário API conferidos. Não foi usada chave real. O navegador público está aguardando login do titular; login/consentimento real do cliente e consumo da assinatura ainda não foram comprovados.

O catálogo público OpenRouter observado tinha851.714bytes/471modelos, dentro do limite2MiB; observação de tamanho, não validação de credencial.

## Publicação

Imagem final `doers-platform:20261113-providers-v3`, digest `sha256:d140dfa5cefe643a3895cc9e5bd4ef86be513fd2607a07a3c332a328db73842c`, release `/srv/doers/platform/releases/20261113-providers`. Base v2 passou142testes; v3 adicionou somente preservação de foco/contador em provider-ui.js, coberta pelo teste DOM. Assets públicos têm hashes iguais aos locais. Panel healthy. Nova unit `doers-provider-joao` ativa; socket privado montado readonly no painel. Chamada privada sem JWT foi recusada mesmo com UID do painel. Office, controles e gateway do Steve preservaram PIDs e contadores de reinício. Provas em `test-results/providers/release.json`.

Rollback: parar o novo serviço de provedor e restaurar compose/symlink de `/srv/doers/platform/rollback-before-providers-20261113`; recriar somente panel. Preservar home e banco de tentativas. Cadastro do cliente pode permanecer pausado; não restaurar banco antigo nem apagar credenciais que venham a ser autorizadas depois.

## Pendente para uso real

Titular entrar no painel, escolher Fazenda do João Antônio e autorizar a assinatura desejada ou informar uma chave válida. Não enviar senha/chave no chat. Depois de confirmar a conexão, ainda será necessário iniciar o runtime do novo agente e conectar o WhatsApp. Criação genérica de clientes/agentes pelo painel continua etapa separada; o primeiro cadastro foi provisionado administrativamente.
