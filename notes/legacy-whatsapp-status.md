# WhatsApp já conectado no Steve original

O Steve da organização Doers existe no gateway do host, enquanto as réplicas
novas usam seu próprio broker de integração. Ausência desse broker no binding
não comprova WhatsApp desconectado. O serviço `whatsapp_status_service` observa
a sessão existente sem chamar connect/disconnect, importar adaptador nativo,
ler credenciais ou alterar configuração/reload do gateway.

Uma resposta conectada exige estado nativo recente (até 75 s) e GET loopback
`/health` com a sessão exata administrada. Falha, fonte antiga ou sessão alheia
produz estado não confirmado, sem botão de conectar/desconectar. A resposta
omite paths, dados nativos extras e identidades do WhatsApp. O socket Unix
confere UID e o protocolo fixa organização, agente e perfil `default`.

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
