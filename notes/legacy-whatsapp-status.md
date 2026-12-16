# WhatsApp já conectado no Steve original

O Steve da organização Doers existe no gateway do host, enquanto as réplicas
novas usam seu próprio broker de integração. Ausência desse broker no binding
não comprova WhatsApp desconectado. O serviço `whatsapp_status_service` observa
a sessão existente por consultas de leitura. Com a sessão confirmada, o observador
extrai apenas o número associado ao JID telefônico no arquivo de autenticação local.

Uma resposta conectada exige estado nativo recente (até 75 s) e GET loopback
`/health` com a sessão exata administrada. Falha, fonte antiga ou sessão alheia
produz estado não confirmado, sem botão de conectar/desconectar. A resposta
omite caminhos, chaves e outros dados nativos. O painel disponibiliza o número
somente para responsáveis e operadores. O socket Unix confere UID e o protocolo
fixa organização, agente e perfil `default`.

O binding privado do serviço de configurações recebe `whatsapp_status_socket`.
Esse observador sobrepõe somente o item WhatsApp no snapshot; não substitui
catálogo, Composio ou o runtime de integrações. Não configurar `legacy_socket`
para este observador: ele não implementa catálogo ou mutações. O binding do
painel mantém `integration_socket` ausente para esse Steve; não apontar as
permissões gerenciadas para um socket inexistente.

A interface diferencia `policy_runtime_pending` de falha de consulta. Exibe
ativação inicial pendente sem formulário de permissões ou confirmação falsa.
Este patch não migra o gateway original para o caminho público gerenciado.

Publicação: imagem e código aprovados, unit do observador pinada ao release,
mount somente leitura de seu diretório Unix no container de configurações Doers
e campo privado explícito. Preservar configuração/vault/SQLite existentes.
Recriar somente configurações Doers e painel; gateway, Office, provedores,
Gustavo e seus serviços permanecem nos mesmos processos. Conferir estado real
no painel e ausência de reload, novo QR, escrita no home ou mensagem enviada.

## Consulta das permissões nativas atuais

O GET owner-only de `/whatsapp/access` usa o caminho gerenciado quando existe; no
Steve original consulta `whatsapp_native_policy` pelo serviço de configurações e
seu observador explícito. A resposta `mode=native` é somente leitura e não cria
papéis/tarefas/grupos falsos nem permite PUT. Atualizar consulta de novo e expõe o
horário da leitura. Falha remove a observação antiga da tela.

O leitor confere sessão conectada, PID/UID/parentesco/cmdline/executável do bridge,
sete hashes do código auditado e configuração/fontes anteriores ao processo.
Lê somente campos de política do ambiente do filho (o ambiente inicial do pai
não contém o dotenv carregado depois), sem retornar ambiente bruto, telefones,
JIDs, caminhos ou credenciais. YAML é parseado como dados com PyYAML já disponível
no sistema, sem importar inicializadores Hermes. Alterações de fonte, processo,
layout não suportado ou configuração posterior ao início tornam a consulta não
confirmada; não se presume que o gateway já aplicou um arquivo editado.

A projeção distingue pairing declarado de acesso efetivo aberto por allow-all ou
wildcard; grupos pairing não são tratados como allowlist. O gatilho restrito só
é confirmado quando `mention_patterns=[]` está explícito. Observação sem menção
configurada mas sem implementação verificada não é apresentada como ativa.
Ferramentas habilitadas pertencem ao agente e preservam suas aprovações gerais;
essa leitura não instala RBAC por remetente ou controles granulares no legado.

A publicação destes comentários requer ponte Office coerente (e runtime de cada
tenant para o protocolo tipado); o gateway Steve original continua no mesmo
processo. Não usar a publicação do painel como prova de atualização do Office.
