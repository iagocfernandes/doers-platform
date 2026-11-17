# Comunicação dos perfis novos

`backend/agent_behavior.py` é a base pública reutilizável. Um SOUL vazio na
criação recebe identidade por nome/função e orientação de conversa em português,
direta, humana e contextual. Um SOUL informado no cadastro permanece exato.
O bootstrap de um home novo usa Steve por padrão; `--agent-name` e
`--organization-name` são campos separados, sem nome de cliente embutido no modelo.

Cada perfil novo recebe seu próprio `AGENTS.md` e
`skills/i-have-adhd/SKILL.md`. A origem canônica é
`backend/agent_templates/`; as cópias em `deploy/tenants/` são verificadas por
teste para compatibilidade com o material de provisionamento existente.
O SOUL nativo contém um bloco gerenciado com as instruções e o corpo completo
da skill antes da persona editável. Isso é necessário porque o Hermes carrega
AGENTS pelo diretório de trabalho, enquanto o slot de identidade SOUL é
independente de cwd/canal/ferramentas. A API de perfis mostra/edita somente a
persona, preservando seu texto exato e mantendo o bloco público no runtime.
O limite `context_file_max_chars` do perfil novo acomoda o bloco completo e os
12.000 caracteres permitidos de persona. Perfis legados sem marcador não são
migrados implicitamente nem têm seus limites alterados.

Perfis novos também recebem `display.language=pt`, um catálogo público próprio
em `locales/pt.yaml` e `status_phrases.yaml` com `mode: replace`. Esses mecanismos
nativos permitem o mesmo aviso humano mesmo quando o controle de perfis roda no
host, sem o overlay da imagem. Arquivos locais já existentes são preservados;
edições posteriores do idioma não são revertidas ao editar a persona. Não há
troca de destinatários, canais ou permissões nesta instalação.

Não se copia o SOUL, árvore de skills, histórico, memória ou autenticação do
home principal. Nenhuma configuração de modelo, provedor ou raciocínio é
alterada por esta instalação.

As instruções exigem aplicar a skill em todos os canais, sem apresentações
repetidas nem tom cerimonioso, respeitando `normal mode` e `stop adhd mode`
individualmente. A escolha de uma pessoa não deve virar uma regra global de
perfil. Persistência entre canais exige identidade verificada e armazenamento
individual no runtime: os arquivos não implementam essa sincronização nem
comprovam uma resposta real de inferência em cada canal.

A instalação de instruções/skill cria arquivos completos antes de publicá-los
e nunca substitui um arquivo existente. Um retry exato recupera arquivos ausentes e
preserva instruções/skills já editadas. Edits de SOUL no painel continuam usando
o contrato existente; a leitura e o início de serviços não migram personas
existentes. Para adotar o padrão em um tenant já configurado, revisar a mudança
separadamente e preservar dados privados; não reaplicar o bootstrap histórico.

Receber mensagens pelo WhatsApp não concede acesso a dados ou ferramentas.
Esta mudança de comunicação não altera entrada do canal, RBAC, políticas de
grupos ou os controles existentes de autorização.

## Validação

Os testes de comportamento verificam home default novo, arquivos próprios e
completos, opt-out individual nas instruções, preservação de edições,
recuperação de gravação interrompida e recusa de symlink para outro agente.
Os testes de perfis também exercitam criação nativa/retry sem clone, SOUL vazio,
persona explícita e edição posterior preservada por idempotência.
`scripts/native-agent-behavior-smoke.py` exercita `AIAgent._build_system_prompt`
real para API e WhatsApp com cwd sem AGENTS e ferramentas desativadas. Também
verifica que baseline e persona máxima chegam intactas a `load_soul_md` sob
contexto pequeno. O smoke usa somente um home temporário, bloqueia sockets e
não faz inferência. `scripts/native-agent-profiles-smoke.py` verifica a instalação
durante criação nativa e o contrato de SOUL separado do bloco gerenciado.

Validação de inferência/canais em produção permanece uma etapa operacional
separada; nenhum envio externo ou restart faz parte destes testes.
