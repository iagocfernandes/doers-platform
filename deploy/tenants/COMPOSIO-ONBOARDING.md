# Composio obrigatório no onboarding de novas organizações

Estado desta entrega: ferramenta local pronta; **não ativada em produção**. A chave administrativa central ainda exige autorização explícita para emissão e instalação. O bootstrap histórico de Gustavo não foi modificado e não é um provisionador genérico. Não o reaplique para habilitar Composio.

## Gate operacional obrigatório

1. Prepare o tenant isolado e valide seu `config/integration.json`: `organization_id` e `agent_id` próprios. O runtime deve estar parado durante a instalação e nenhuma execução deve ficar interrompida. O helper não reinicia serviços.
2. Execute o dry-run abaixo. Ele não lê a chave administrativa, não abre rede e não cria arquivos. `pending`, exit 2, significa onboarding ainda bloqueado.
3. Após aprovação administrativa, execute `--apply` como root. Só `ready`, exit 0, libera a etapa de ativação do runtime. Qualquer erro ou estado `pending` bloqueia a conclusão do onboarding. Não trate retorno da criação da organização no Supabase como conclusão desta etapa.
4. Ative/recrie o runtime pelo procedimento de deploy revisado, preservando canais e trabalhos existentes. Verifique no painel que catálogo e Conectar estão disponíveis. OAuth ou API key de cada ferramenta continua exigindo autorização própria do cliente; projeto Composio pronto não significa conta de ferramenta conectada.

```sh
python deploy/tenants/provision_composio.py \
  --organization-id UUID_DA_ORGANIZACAO \
  --tenant-root /srv/doers/tenants/SLUG

# Somente após autorização para criar projeto e instalar sua chave:
sudo python deploy/tenants/provision_composio.py \
  --organization-id UUID_DA_ORGANIZACAO \
  --tenant-root /srv/doers/tenants/SLUG \
  --admin-dir /srv/doers/provisioner \
  --org-key-file /srv/doers/provisioner/composio-org.key \
  --apply
```

Use o Python com `httpx` já instalado nas dependências do backend. O diretório `/srv/doers/provisioner` deve existir, root:root 0700. Chave central, ledger `composio.sqlite` e locks são root:root 0600. Esse diretório e essa chave nunca entram em bindings, ambiente do painel, imagem, home Hermes, mounts do tenant ou Git. Somente a chave **do projeto daquele tenant** entra em `config/runtime.env`, atomicamente, modo 0600, preservando uid/gid do arquivo original. Outras variáveis permanecem. O helper não copia a chave central para o ledger; ele guarda chaves de projetos no ledger administrativo privado para recuperar uma instalação interrompida.

## Idempotência e recuperação

Cada organização recebe nome determinístico `doers_<UUID sem hífens>`. O ledger associa UUID, tenant root, nome e ID do projeto; impede reutilizar root ou projeto entre organizações. `flock` por organização recusa concorrência; SQLite serializa registros entre organizações. Antes de criar, a listagem completa é consultada (até 20 páginas de 50). Projeto com nome coincidente **sem intenção no ledger** é recusado, inclusive projeto pessoal: não há importação automática. Uma chave Composio já instalada sem ledger também bloqueia o helper antes de qualquer chamada remota; migração de instalação existente é procedimento separado.

A intenção é persistida antes do POST. Se a resposta se perder, a próxima aplicação apenas pesquisa o nome exato e confirma ID/nome/deleted no GET de detalhes. Nunca repete POST automaticamente. Nenhum projeto encontrado retorna `unknown_creation_outcome`; múltiplos resultados bloqueiam. Não apague o ledger para “tentar novamente”.

O GET documentado pode devolver chaves mascaradas. Elas nunca são instaladas: o resultado é `project_key_requires_manual_recovery`. Recuperação/rotação deve ser autorizada e revisada separadamente; este helper não gera outra chave, não elimina projetos e não adota projetos pessoais para resolver o caso. `ready` só ocorre após confirmação do projeto e instalação da chave completa; não atesta reinício nem saúde do runtime.

## Limites verificados

API origin fixo `https://backend.composio.dev`, sem proxies do ambiente nem redirects; resposta até 1 MiB, timeouts de transporte e paginação limitada. Só `POST /org/owner/project/new` muta estado remoto. Logs exibem somente estado e identificadores; nunca respostas remotas, env ou chaves. Arquivos/symlinks e identidade do binding são validados, inclusive no diretório fixado por descritor antes da troca do env.

Testes sem rede real: dry-run, dois tenants/projetos/chaves separados, replay idempotente, resposta perdida, chave mascarada, projeto desconhecido, recusa de projeto existente, conflito de chave, binding incorreto, permissões/symlink, concorrência e preservação de owner/mode/env.

```sh
python -m unittest discover -s deploy/tenants -p test_provision_composio.py -v
```

Referências oficiais: [criar projeto](https://docs.composio.dev/reference/api-reference/projects/postOrgOwnerProjectNew), [listar projetos](https://docs.composio.dev/reference/api-reference/projects/getOrgOwnerProjectList), [detalhes e chaves](https://docs.composio.dev/reference/api-reference/projects/getOrgOwnerProjectByNanoId).
