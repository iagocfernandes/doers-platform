# Composio obrigatório no onboarding de novas organizações

**Produção ativada em 16/11/2026 (America/Sao_Paulo), código `c08a111164091bfce541b21e1253167efe59f371`.** A administração autorizou a instalação central e o projeto próprio da Operação Gustavo foi criado. A chave do projeto foi ativada por recarga protegida; catálogo real, paginação e busca foram verificados. O WhatsApp permaneceu pareado e reconectou pelo adapter nativo. O bootstrap histórico não é um provisionador genérico e não deve ser reaplicado para habilitar Composio.

## Gate operacional obrigatório

O helper é o gate automático do processo administrativo padrão: esse fluxo deve chamá-lo para cada nova organização e só liberar a ativação após `ready`. Isso não é um trigger de banco: não há automação implementada que observe um `INSERT` de organização no Supabase e provisione o projeto sozinha. O dry-run retorna `pending / explicit_apply_required` por definição; esse resultado solicita a aplicação autorizada, não indica falha de provisionamento.

1. Prepare o tenant isolado e valide seu `config/integration.json`: `organization_id` e `agent_id` próprios. Para tenant novo, mantenha o runtime parado até o helper confirmar `ready`. Para uma instância existente, a chave do projeto pode ser preparada atomicamente em `runtime.env` enquanto o processo segue ativo; ela só terá efeito após a recarga protegida descrita em [CONFIG-RELOAD.md](CONFIG-RELOAD.md), com drenagem sem interromper trabalhos. O helper não reinicia serviços.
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
