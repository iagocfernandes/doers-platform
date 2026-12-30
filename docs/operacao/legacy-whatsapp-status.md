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
para este observador. Ele tem um protocolo próprio para status e política nativa. O binding do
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
seu observador explícito. A resposta `mode=native` traz as regras observadas. Atualizar consulta de novo
e expõe o horário da leitura. Falha remove a observação antiga da tela. O PUT
continua reservado à política gerenciada.

O leitor confere sessão conectada, PID/UID/parentesco/cmdline/executável do bridge,
os hashes de uma das duas versões auditadas do Hermes (0.23.1 e 1.0.8) e
configuração/fontes anteriores ao processo. Lê os campos de política do ambiente
do filho. Na 1.0.8, o filho não recebe mais `WHATSAPP_ALLOW_ALL_USERS`: esse campo
vem do ambiente inicial do gateway, dos dotenvs e do YAML, e fontes que discordam
saem como não confirmadas. A ponte 1.0.8 exige a senha da sessão também no
`/health`; o observador só a envia depois que a ponte prova que já a conhece. A consulta básica retorna contagens e
modos, com os dados de processo restritos ao host. YAML é parseado como dados com PyYAML já disponível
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

## Frente B · lista nativa de grupos

Em **Canais → WhatsApp → Grupos**, o titular do perfil `default` pode autorizar
um grupo pelo JID ou revogar um da lista lida no bridge. Para passar de grupos
abertos para uma lista, o titular marca a opção que restringe o acesso aos
grupos da lista. Revogar o último mantém a lista vazia e impede entrada em todos
os grupos. As regras de contatos e o gatilho de grupo continuam como no Hermes.

O POST usa a revisão da consulta. O serviço aplica a edição atômica dos campos
`whatsapp.group_policy` e `whatsapp.group_allow_from` no `config.yaml` do
perfil. Até a recarga coordenada do serviço, a resposta é HTTP 202 e o painel
mostra que a regra aguarda recarga. Após nova consulta, o painel só oferece a
lista para editar quando o processo observado e a configuração concordam.
O JID fica disponível somente ao titular nesta consulta habilitada.

### Dependências da publicação

1. Confirme o SHA instalado do painel e a fonte do Hermes no host. A base local
   é `0b45ac6`, descendente do `origin/main` local `34f8bf9` em 53 commits.
   O histórico de 17/11 comprova apenas o status conectado junto àquela versão.
2. Confirme o binding da Doers e o estado de `steve-gateway.service`. A edição
   requer o layout nativo de raiz, os hashes do observador e os hashes de
   `_shared.py` e `allowlist.js`. Uma variável de ambiente fixando a política
   de grupos tem precedência sobre YAML. Se estiver presente e a política
   vigente precisar mudar, coordene a escolha de uma única fonte nativa antes
   de habilitar a edição. Layout, sessão ou código divergentes seguem sem edição.
3. Publique o painel, o serviço de configurações e o observador com o mesmo
   protocolo. O opt-in `DOERS_WHATSAPP_NATIVE_GROUP_EDITS=1` pertence à unit
   privada do observador. O rename atômico requer escrita no diretório pai de
   `config.yaml` no sandbox dessa unit. Antes do opt-in, revise o drop-in do
   host e mantenha o diretório `platforms` da sessão, `.env`, credenciais e
   perfis somente leitura para o observador. A unit versionada mantém o opt-in
   desligado. A imagem do painel continua sem acesso ao home.
4. Reserve a janela de recarga e evite edições simultâneas do mesmo YAML.
   Guarde os dois valores originais no registro privado. Com trabalho e entregas
   drenados, use a recarga graciosa suportada pelo Hermes instalado. Em v0.23.1,
   o PID principal recebe `SIGUSR1` e o supervisor o relança após o drain.
   Confirme antes o handler e o contrato de restart da unit instalada.

### Aceite coordenado com Iago

1. Na Doers, abra Canais e confirme o número conectado e as regras atuais.
   Use dois grupos de teste em que o telefone do Steve esteja presente e um
   participante de teste distinto do telefone pareado. Se houver restrição de
   remetentes, use um participante que já esteja admitido pelas regras vigentes.
2. Autorize o primeiro grupo, confirme o estado pendente e faça a recarga
   coordenada. Confirme que o número e a sessão continuam os mesmos. Em
   **Atualizar permissões**, confira o primeiro JID. Na janela de ensaio,
   confirme uma menção recebida no primeiro grupo e nenhuma admissão no segundo.
3. Revogue o primeiro, repita a recarga e confira a lista aplicada. Uma nova
   menção nesse grupo deve ser recusada. Ao terminar, restaure as duas regras
   iniciais registradas, recarregue e confira o estado reaplicado.
4. Faça o teste de reconexão em janela própria. No Steve original, uma recarga
   normal reaproveita a sessão atual. O observador só confirma **Conectado**
   quando o estado nativo e o `/health` mostram a sessão esperada. Se houver
   desvinculação autorizada, Iago abre **WhatsApp → Dispositivos conectados →
   Conectar dispositivo**. O operador interrompe instâncias concorrentes e usa
   o pareamento nativo em terminal privado com o usuário do gateway e o
   diretório da sessão exato da unit. Na fonte de referência, o CLI
   `hermes whatsapp` escolhe `whatsapp/session`, enquanto o observador espera
   `platforms/whatsapp/session`. Confira o caminho efetivo antes de escolher o
   comando. O bridge nativo suporta `--pair-only --session CAMINHO` explícito.
   Em QR expirado, encerre a tentativa anterior e gere outro no mesmo contexto.
   Ao concluir, suba a unit e confira o número e as regras em Canais.

O QR exibido pelo painel pertence ao transporte gerenciado dos tenants. Esse
broker usa `--pair-json`, guarda a imagem em memória por 45 s e confirma o
estado e o diretório exatos em `/health`. O Steve original usa o pareamento
operacional descrito acima. Na linha Gustavo, `41c7076` delega DMs autorizadas
ao Hermes, `6a3f193` preserva a autorização no replay e `1ef7d19` aplica as
integrações a grupos explicitamente autorizados. O próprio `ab68f10` corrige
o preflight de manutenção do desktop do tenant. A lista desta frente é lida
e escrita no Hermes do Steve original.

### Reprodução local

```sh
python -m unittest backend.test_whatsapp_native_policy backend.test_whatsapp_access_routes backend.test_whatsapp_status_service backend.test_integration_configuration_service
node scripts/check-whatsapp-access-dom.mjs
```

A fixture usa estado e PIDs sintéticos, além de uma sessão temporária. Ela cobre
gravação pendente, nova leitura, revogação e preservação das credenciais da
fixture. A homologação no Steve real permanece na janela do chat principal.

O smoke com a fonte Hermes v0.23.1 (`b65acf3`) também carregou o YAML gerado
por esta operação com `load_gateway_config`. Em processos independentes, o
adapter autorizou o JID da lista, negou o segundo JID e negou o primeiro após
a revogação. O ambiente preparado pelo adapter para o bridge carregou a
mesma lista. Os testes nativos de allowlist do Node passaram com a fonte de
referência. Os homes eram temporários e o adapter foi instanciado sem abrir
conexão ou iniciar gateway.

## Números individuais do Steve original

Em **Canais → Pessoas**, o titular pode consultar a lista confirmada, digitar um
número com código do país e selecionar **Autorizar número**. Para retirar acesso,
use **Revogar** na linha do número. O POST em `/whatsapp/access/contacts` usa
a revisão dessa leitura e altera apenas `whatsapp.allow_from` de forma atômica.
O estado fica pendente até a recarga coordenada do Hermes. Após a recarga,
**Atualizar permissões** relê o bridge associado à mesma sessão. Uma lista
vazia continua sendo restrita.

A edição usa o layout auditado `whatsapp.dm_policy: allowlist` com
`whatsapp.allow_from` explícito no YAML. O bridge e a configuração devem
concordar. Modo aberto, wildcard, pareamento, desativação, origens sobrepostas
e identificadores não confirmados ficam sem edição. A lista de contatos também
pode autorizar remetentes em grupos pelo gate central do Hermes. O painel só
edita quando o bridge bloqueia grupos ou quando o opt-in específico
`WHATSAPP_ALLOW_ALL_USERS` está confirmado, sem conflito, na configuração
de ambiente do perfil e no bridge. Com a política de DMs restrita, os
gates de entrada de mensagens privadas continuam exigindo a lista.

Para publicar, inclua juntos o painel, o broker de configurações e o
observador da mesma revisão. Na unit privada do observador, habilite
`DOERS_WHATSAPP_NATIVE_CONTACT_EDITS=1` e conceda ao sandbox escrita
para o rename do `config.yaml`. Preserve a sessão, o dotenv, o diretório
de perfis e as credenciais em modo somente leitura para o observador.
Confirme os hashes do observador e dos gates de contatos contra o Hermes
instalado antes de habilitar. Os hashes antigos de `bridge.js` e
`addressed_reactions.js` correspondem à edição de Hermes preparada para o
Steve. O snapshot v0.23.1 puro diverge no primeiro e omite o segundo.

Se a política efetiva atual aceita outros números por modo aberto ou
pareamento, mantenha o modo vigente até o titular decidir e conferir os
acessos afetados. Em uma janela de ensaio com o titular, confirme as regras
de contato e de grupo, autorize um número de teste, recarregue e verifique
esse número, outro que deve continuar negado e os grupos existentes. Revogue
o número temporário, recarregue e confira a lista aplicada.

### Quando o canal está conectado e a política aguarda recarga

O estado da sessão e a leitura da política são independentes. Um `config.yaml`
com data de modificação posterior ao início do gateway ou da ponte retorna
`409 policy_native_pending_restart`, inclusive quando a edição pelo painel
está desligada. Esse estado preserva a sessão e bloqueia edição. Depois de
recarregar o Hermes na janela aprovada, use **Atualizar permissões** para
confirmar as regras. Alterar a data do arquivo não prova que ele foi carregado.

Confirme PyYAML com o interpretador da unit do observador e com o da imagem
de configurações antes de publicar. No observador do host, use
`/usr/bin/python3 -B` com o UID configurado na unit. Confirme também a
importação dos módulos incluídos no release em cada superfície. Após ativar,
consulte `whatsapp_native_policy` pelo socket de configurações e registre só
o código e a confirmação. Um 409 pendente já identificado no host é esperado
até a próxima recarga. Um 503 tem outra causa e exige diagnóstico.

### Escolha de uma lista privada e fronteira de escrita

Com o observador em modo de consulta, o painel informa o modo nativo confirmado
e o motivo da indisponibilidade da edição. No Steve original, o bridge em
pareamento pode admitir qualquer número quando há wildcard ou autorização
geral. A manutenção para restringir as conversas privadas tem impacto real.
O titular escolhe a lista inicial e aprova expressamente que os números
fora dela percam o acesso privado após a aplicação. A lista deve incluir os
contatos vigentes que o titular quer preservar. O gateway não fornece uma
lista enumerável de todos os números admitidos por wildcard.

Na janela administrativa, confira as origens da política, capture um backup
restrito da configuração e coordene a recarga. Para a configuração observada
no Steve original, retire somente o carrier `WHATSAPP_ALLOWED_USERS` das
camadas que sobrepõem o YAML e escreva `whatsapp.dm_policy: allowlist` com
`whatsapp.allow_from` explícito no YAML. Deixe a política de grupos e o opt-in
`WHATSAPP_ALLOW_ALL_USERS` do perfil como estavam. Esse opt-in preserva a
autorização central dos participantes de grupo. Em DMs no modo `allowlist`,
o adapter Python e o bridge continuam exigindo a lista de números. Teste um
número da lista, um fora dela e a autorização de grupos após a recarga. Para
restringir grupos hoje abertos, trate separadamente a escolha de JIDs e o
carrier explícito `WHATSAPP_GROUP_POLICY`.

A unit de consulta usa `ProtectSystem=strict` e o diretório de seu socket
como único caminho gravável. O rename atômico de `config.yaml` exige escrita
no diretório pai. Conceder acesso gravável ao home completo ampliaria o efeito
possível para outros arquivos do gateway. Mantenha os opt-ins de escrita
desligados nessa unit. Para habilitar edição contínua pelo painel, o host
precisa de um executor com os dois verbos tipados, caminho fixo, checagem de
sessão e revisão, e confinamento que permita substituir somente o YAML e
seus arquivos temporários. O executor pode executar dentro da fronteira
administrativa do Hermes por Unix socket dedicado. O painel mantém a
autorização de titular e o broker reaplica a validação de escopo e de formato.
