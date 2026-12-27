# Doers | Requisitos de produto

**PRD 1.2 · 22/12/2026** · Produto e Engenharia · [Plano do ciclo](PLANO.md) · [Documentação](README.md)

> Esta versão é uma proposta até a aprovação de Iago e a integração à `main`. Hipóteses e recomendações marcadas para validação não se tornam decisões pelo merge.

## Resumo executivo

A Doers implementa e acompanha equipes de pessoas e agentes de IA nas empresas que atende. A plataforma faz parte desse serviço. O cliente pode conduzir a operação, dividir o trabalho com a Doers ou entrar apenas para conferir resultados, conforme o contrato. Neste ciclo, não vendemos uma assinatura de software de autoatendimento.

**O problema:** hoje, uma pessoa pode ensinar seu jeito de trabalhar numa conversa. A empresa precisa que o restante da equipe consiga repetir esse trabalho amanhã, com a regra correta, sem depender de quem ensinou e sem abrir sua conversa privada.

**A entrega:** uma pessoa não técnica ensina um processo a um agente. Outro funcionário autorizado pede trabalho ao mesmo agente. Um segundo agente revisa, uma pessoa aprova quando necessário e o resultado chega ao destino combinado. Se algo falha, a equipe identifica onde parou e retoma pelo app sem duplicar a entrega. Trocar o modelo de IA não apaga o que a empresa construiu.

**Quanto mais autonomia um agente adquirir, maior deverá ser a capacidade humana de compreender, supervisionar e corrigir o conhecimento que sustenta essa autonomia.**

**Três provas distintas no ciclo:**

- **Primeiro teste real:** no painel publicado na Hostinger, escolher modelos diferentes para Snoop e Steve do app, recarregar e comprovar o modelo usado em cada nova conversa. Mudar um não altera o outro.
- **Trabalho ensinado (P0.5):** uma pessoa ensina e corrige uma regra. Um colega a aplica com o mesmo agente, sem receber a conversa privada. Conferir a entrega contra uma fonte real antes de automatizar.
- **Pilotos:** primeiro Doers, depois Todo Dia Energia (TDE). Cada empresa opera um processo real por sete dias seguidos só pelo app, sem ajuda técnica, terminal, SSH ou edição manual e sem falha grave de uso interno aberta ao final.[1]

**O que é nosso e o que não é.** Os agentes são agentes Hermes, mantidos pela Nous Research. A Doers não desenvolve um agente próprio: entrega o painel multiplayer para a empresa e hospeda os agentes. O Hermes foi feito para um único dono; pessoas, papéis, permissões e trabalho em equipe são o nosso produto. O agente evolui com o Hermes, sem ser refeito pela Doers. [Decisão 23](decisoes/23-aproveitar-o-hermes.md).

O Hermes fornece os recursos de execução e aprendizado. A Doers torna esses recursos utilizáveis pela equipe, controla quem pode acioná-los e mostra o que aconteceu. **Uma função documentada no Hermes só conta como entregue depois que funcionar no contexto autorizado da empresa.**

## 1. Para quem construímos

| Pessoa | Trabalho que precisa concluir | Como percebe valor |
| --- | --- | --- |
| Dono ou gestor não técnico | Distribuir responsabilidades entre pessoas e agentes e definir o que exige sua decisão. | Outra pessoa conduz o processo sem usar a conta do gestor. Ele confere a entrega e as exceções. |
| Funcionário que opera ou revisa | Pedir, ensinar, corrigir e acompanhar trabalho nas ferramentas que já usa. | A correção aprovada vale no próximo pedido; uma preferência privada não muda a experiência do colega; no agente da empresa, o que ele lembrar é comum ([decisão 24](decisoes/24-agente-da-empresa.md)). |
| Responsável por receber o serviço | Conferir o que foi solicitado, executado, recusado ou deixado pendente. | Consegue localizar o resultado e saber de quem depende a próxima ação, sem ler logs ou conversas privadas. |
| Equipe de implementação da Doers | Configurar e apoiar diferentes organizações, conforme o contrato. | Alterna entre organizações autorizadas, com identidade própria, na mesma experiência do cliente. Não precisa de uma central administrativa separada. |

Essas responsabilidades não criam planos comerciais ou cargos fixos. A implantação é assistida em todos os contratos. **Autonomia para trabalhar depois da implantação é diferente de instalar tudo sozinho.** O trabalho pode continuar na nuvem com o computador do usuário desligado. Operação 24/7 é uma capacidade desejada, não uma promessa contratual de disponibilidade. Dar suporte à implantação é previsto; precisar de intervenção técnica durante a semana do piloto quebra a autonomia.

## 2. Da configuração à primeira entrega

> Exemplo de uso, não compromisso de processo comercial: “Toda segunda, prepare o relatório com os dados da ferramenta de marketing. O Alex revisa. Quero conferir antes de enviar à diretoria.”

1. **Preparar.** A Doers ou uma pessoa autorizada cria a organização e nomeia o coordenador obrigatório, o *Chief of Staff*. Na Doers é o Steve do app. Aparência é opcional. A identidade pode existir sem IA; a conversa só começa após uma chamada real ao provedor no perfil correto.
2. **Formar a equipe.** O coordenador identifica onde a empresa trabalha. Distingue convite humano de criação de agente, propõe quem fará o relatório e quem revisará. Mostra acessos mínimos e aguarda **Aplicar**. A pessoa também pode criar um agente pelo painel.
3. **Ensinar.** A pessoa fornece um exemplo autorizado. O agente identifica o que é preferência pessoal, regra compartilhável, fonte de dados e procedimento. Apresenta o que propõe guardar, quem poderá usar e o que continuará privado. No agente da empresa, avisa que o que ele guardar vale para a equipe.
4. **Testar e corrigir.** A equipe testa a Skill com dados permitidos, sem envio. Corrige o formato, aprova a versão e confirma a agenda, o fuso e o destino. A autorização para preparar não permite enviar à diretoria.
5. **Trabalhar.** Com o computador do solicitante desligado, a rotina publica o relatório no canal interno autorizado. Um colega chama o mesmo agente na thread. O revisor recebe só o contexto necessário. Uma alteração relevante volta para aprovação.
6. **Conferir.** A equipe vê a entrega ou a pendência na origem. Se a conexão falhar, sabe qual conta precisa de atenção. Depois de restabelecer o acesso, confere o destino antes de repetir a ação.

## 3. O que entra no ciclo

| Horizonte | Resultado que determina o aceite | O que não bloqueia o aceite |
| --- | --- | --- |
| **P0 · Primeiro teste real** | Controle independente e comprovável dos modelos dos dois agentes existentes. | Cadastro de nova empresa, criação de agente, troca de provedor, novo QR ou migração sem dependência demonstrada. |
| **P0.5 · Trabalho ensinado** | Regra compartilhada e memória particular do agente, Skill revisada, uma integração de leitura e aplicação por outro usuário. | Automação recorrente, escrita na ferramenta, envio externo, catálogo amplo ou conclusão do piloto. |
| **P1 · Pilotos empresariais** | Jornada da seção 2, colaboração real, aprendizado reutilizável, rotina, canal e integração. Mantém as garantias de P0 e P0.5. | Catálogo completo de extensões, editor de permissões por funcionário e onboarding guiado. |
| **P2 · Evolução** | Aceite individual de cada ampliação, conforme necessidade comprovada. | O restante da evolução não bloqueia a entrega que está sendo avaliada. |

**Fora do primeiro ciclo:** venda por assinatura, checkout, cadastro público, onboarding guiado, central de clientes, marketplace, organograma rígido, redesenho de Skills, expansão do escritório 3D, módulos setoriais, cobrança híbrida e gestor avançado. A biblioteca de modelos de agente, se adotada, será interna à prestação do serviço. Não é a biblioteca de Skills que a equipe utiliza. Habblaud e Buzz são referências de experiência, não dependências.

**Regra de escopo:** as garantias da seção 4 valem desde o primeiro uso da função correspondente. O controle de compatibilidade de HER-03 vale a cada atualização. As extensões da seção 7.2 são condicionais: se um processo escolhido depende de um plugin, sua autorização, funcionamento e recuperação passam a ser obrigatórios para aquele processo. Isso não obriga outro cliente a instalá-lo.

## 4. Garantias permanentes

**Identidade e autorização.** A unidade de operação é organização, vínculo Supabase e perfil Hermes. A pessoa que solicita e a que aprova também precisam ser identificáveis. O nome ou avatar de um agente nunca concede autoridade.[2][6]

| ID | Quem usa e resultado esperado | Limite e prova de aceite |
| --- | --- | --- |
| <a name="ctx-01"></a>**CTX-01** | Quem troca de empresa ou agente precisa ler e alterar apenas o selecionado. | O alvo é empresa, vínculo Supabase e perfil Hermes, inclusive o padrão. Se faltar identificação ou houver divergência, recusar sem usar a raiz. Com perfis no mesmo vínculo e em outra empresa, atrasar o retorno de um, abrir outro e verificar que nem a tela nem os dados se misturam. |
| <a name="aut-01"></a>**AUT-01** | Quem usa o painel pode pedir a mesma ação a um agente autorizado. O agente deve saber localizá-la, explicá-la e executá-la. | Prevalece a regra mais restritiva entre empresa, pessoa, agente e processo. Repetir a operação com papéis distintos nos dois caminhos: o autorizado vê o efeito ao reler; o não autorizado não o produz. Revogar antes da execução também deve impedir o efeito, mesmo após delegação. |
| <a name="aut-02"></a>**AUT-02** | Quem aprova precisa ver ação, alvo, versão, alcance e eventual custo antes de confirmar. | Quando exigida, a aprovação separa proposta e execução. Cancelar preserva o estado anterior. Antes de executar, reconferir alvo, versão e permissão de quem aprovou. Aprovar um lote vale para aquela versão, sem reconfirmar itens intactos. Mudar conteúdo, público, data, custo ou escopo exige nova aprovação da parte afetada. Repetir a confirmação não duplica o efeito. |
| <a name="pre-01"></a>**PRE-01** | A empresa precisa manter a operação dos agentes e as personalizações existentes. | Comparar antes e depois, por meio de registros sem conteúdo privado: identidade, estado, memória, histórico, Skills, processos, rotinas, conexões e permissões permanecem, salvo a alteração solicitada. Conferir aparência, trabalho, caminhada e reuniões no escritório 3D. Ocultar e restaurar um perfil não o apaga nem interrompe suas rotinas. |
| <a name="her-01"></a>**HER-01** | Quem configura identifica o que o agente pode usar nesta empresa e nesta versão do Hermes. | Distinguir recurso disponível, desativado, sem acesso, incompatível ou com falha. Retirar uma dependência em teste: painel e agente explicam a restrição, não gravam sucesso fictício e permitem testar de novo após correção. |
| <a name="her-02"></a>**HER-02** | Quem acompanha uma execução distingue o que foi solicitado, salvo, tentado e comprovado. | Reabrir o app e localizar a versão, o agente, a autoria, o estado e a evidência permitida. Se houver custo ou consumo informado pelo provedor, vinculá-lo à execução; ausência de dado não equivale a custo zero. Uma mudança no Hermes não pode ficar mascarada por uma cópia antiga no painel. Se houver divergência, reler e pedir revisão antes de substituir. |

<a name="gov-01"></a>**GOV-01** · Antes de ampliar autonomia, o responsável precisa conferir regra, origem, autor, versão, aprovação, alcance, ação e resultado. Separar contexto disponibilizado, fonte consultada, citação e falta de evidência. Nenhuma dessas informações prova sozinha por que o modelo respondeu assim. Não revelar conversas privadas ou raciocínio interno. Retirar a evidência em teste: bloquear a ação sensível, permitir retorno à operação assistida sem duplicar efeitos e conferir o próximo pedido após a correção.

Aplicar a equivalência entre painel e conversa às funções de trabalho oferecidas na etapa, sem antecipar a criação por conversa de P1 para P0. No primeiro teste, a configuração é pelo painel e a conversa comprova a execução.

A autonomia pode ser restrita, consultiva, assistida ou autônoma por agente e operação. Delegar não eleva privilégios. Uma regra ensinada não concede autorização. Impedir leitura ou mudança por uma ferramenta indireta quando o painel recusaria a ação. Confirmar é obrigatório quando a operação ou a política exigir. O agente encaminha a pessoa para autenticação segura quando só ela puder concluir o passo; nunca pede senha, código ou chave pelo chat.

No piloto, os participantes podem ter direitos operacionais iguais sobre os recursos compartilhados. Isso não elimina recusas por contexto, acesso revogado, privacidade ou ação sensível. Testar papéis distintos em ambiente controlado, sem exigir um editor avançado de permissões.[1][2]

## 5. P0 · Provedor e modelo por agente

| ID | Quem usa e resultado esperado | Limite e prova de aceite |
| --- | --- | --- |
| <a name="ia-01"></a>**IA-01** | A pessoa autorizada vê o provedor de cada agente e escolhe seu modelo. No piloto, também pode trocar de provedor sem recriar o agente. | Salvar em um perfil não muda a escolha do outro, mesmo com conexão empresarial compartilhada. Recarregar e reler ambos após cada mudança. Se a versão mudou, mostrar o conflito e reler. No piloto, trocar também o provedor e repetir a prova de continuidade de PRE-01. |
| <a name="ia-02"></a>**IA-02** | Quem inicia uma conversa nova precisa verificar qual provedor e modelo produziram a resposta daquele agente. | Confrontar escolha, valor salvo e execução concluída para a mesma conversa e perfil. Se faltar prova da execução ou o modelo divergir, indicar que o uso do modelo escolhido não foi confirmado. Não atribuir a mudança retroativamente a sessões abertas. |
| <a name="ia-03"></a>**IA-03** | Quem configura precisa distinguir conexão pendente, cancelada, expirada, sem permissão ou sem cota e saber como retomar. | Reabrir uma tentativa pendente não inicia outra. Após cancelamento ou expiração, exigir nova ação. Se perder acesso, retirar meios de autorização e bloquear a gravação. Com cota esgotada, não trocar silenciosamente de modelo, conta ou modalidade de cobrança. Corrigir e repetir sem reconstruir o agente. |

Priorizar o provedor do cliente. A plataforma integra o serviço contratado; isso não determina quem paga o consumo de IA, nem autoriza usar uma assinatura pessoal em nome da equipe.

**O que conta como modelo usado:** o modelo principal que gerou a resposta, identificado por evidência da execução. Não confundir com modelo sugerido, modelo de uma tarefa auxiliar ou preferência específica de uma rotina. Uma rota alternativa autorizada deve aparecer na evidência. Se ela usar modelo diferente do escolhido, não satisfaz a prova de P0.[24][29][30]

## 6. P1 · Equipes operando pelo app

Parte dessa jornada já é exigida em [P0.5](#prova-ensino). A [decisão 21](decisoes/21-governanca-conhecimento.md) explica por que antecipamos o controle de acesso, o ensino e uma consulta externa, não a automação.

### 6.1. Pessoas, coordenador e agentes

O agente é um membro digital identificável como IA. Pode executar tarefas ou coordenar pessoas e outros agentes, conforme a missão. Responsabilidades mudam sem apagar identidade, conhecimentos ou trabalho anterior. Relações são flexíveis: nem toda colaboração passa pelo coordenador.

| ID | Quem usa e resultado esperado | Limite e prova de aceite |
| --- | --- | --- |
| <a name="eqp-01"></a>**EQP-01** | O responsável cadastra a empresa, nomeia e pode substituir o coordenador. | Sem provedor, concluir a identidade e pular a aparência, mas não conversar. Confirmar uma chamada real no perfil e liberar a conversa. Trocar o coordenador sem vacância, transferência de conversas ou privilégios concedidos pelo nome. |
| <a name="eqp-02"></a>**EQP-02** | A gestora cria o segundo agente por conversa com objetivo, função, Skills, colaboradores e acessos mínimos explícitos. | Distinguir convite humano de criação. Cancelar, retomar e aplicar a proposta sem duplicar. Conferir no Hermes e no painel um perfil próprio, sem histórico, canais, integrações ou credenciais clonados. Verificar a IA desse perfil antes de conversar. |
| <a name="eqp-03"></a>**EQP-03** | A empresa reutiliza uma conexão empresarial permitida e mantém seu conhecimento quando um colaborador sai. | Exigir autorização da empresa e permissão do provedor. Não presumir que uma assinatura pessoal é compartilhável. Revogar o acesso da pessoa: manter agente e conhecimento compartilhado, não transferir credenciais ou conversas e pausar dependências sem conta válida até nova autorização. |
| <a name="eqp-04"></a>**EQP-04** | O responsável convida um colega com identidade própria. Ambos conseguem pedir trabalho ao mesmo agente corporativo. | Conferir a mesma identidade e a mesma Skill aprovada em pedidos de contas distintas. Remover o colega e verificar a recusa numa sessão ainda aberta, sem interromper os demais. |
| <a name="eqp-05"></a>**EQP-05** | Quem implementa cria pelo painel um agente simples, com nome, função e aparência opcional, e o desenvolve aos poucos. | Distinguir identidade criada, IA verificada e acesso comprovado para cada tarefa. Alterar função e instruções, reler em nova sessão e verificar que a mudança não concedeu acessos, copiou dados nem reescreveu o histórico. |
| <a name="eqp-06"></a>**EQP-06** | Quem trabalha pode pedir orientação e ações ao coordenador da sua empresa sem perder o contexto da tela. | Em Rotinas, pedir ajuste do agente selecionado e conferir a proposta. Mudar de organização antes de aplicar invalida o pedido. Se a IA falhar, o painel mantém a configuração e a recuperação básicas sem depender da conversa. |

**Direção adotada:** o coordenador é o interlocutor da empresa e consulta orientação sobre o produto mantida pela Doers. O conhecimento da plataforma não deve carregar dados de clientes. O usuário não precisa escolher entre dois assistentes. A implementação interna pode mudar sem alterar essa experiência. A conversa do painel não se mistura com a do WhatsApp.[2][3]

### 6.2. Ensinar sem criar uma segunda memória

**Memória** guarda fatos duráveis. **Skill** ensina como fazer. **Fonte** é o documento ou sistema que sustenta uma resposta. **Processo** combina passos para atingir um objetivo. **Rotina** define quando e onde executar. A pessoa explica o trabalho; o agente propõe como representá-lo.[18][19][2]

| Quando alguém diz… | Comportamento padrão no ciclo | O que não fazer |
| --- | --- | --- |
| “Prefiro um resumo curto.” | Adaptar esta conversa. Lembrar entre sessões só com alcance pessoal comprovado e controle da pessoa. | Transformar uma preferência individual em regra oficial. No agente da empresa, ela pode ser lembrada como comum, e a tela avisa ([decisão 24](decisoes/24-agente-da-empresa.md)). |
| “Esse valor ficou errado.” | Corrigir a entrega. Se a causa se repetir, sugerir uma mudança reutilizável. | Alterar o processo de todos com base numa correção ambígua. |
| “Este é o novo procedimento da equipe.” | Preparar uma proposta com fonte, alcance, diferença e exemplo de resultado. Mostrar quem será afetado. | Transferir a conversa privada para a biblioteca ou aplicar antes da aprovação. |
| “Use o saldo de hoje.” | Consultar a fonte autorizada e indicar quando foi consultada. | Usar como atual o valor lembrado ou extraído de uma cópia antiga. |
| “Faça isso toda semana.” | Confirmar agente, agenda, fuso, fonte, destinatário e aprovações. | Tratar a aprovação do método como permissão para publicar ou cobrar. |

| ID | Quem usa e resultado esperado | Limite e prova de aceite |
| --- | --- | --- |
| <a name="con-01"></a>**CON-01** | Quem ensina consulta, corrige e remove fatos no alcance autorizado: pessoa, agente, equipe ou empresa. | Mostrar origem, alcance e quem alterou. Reler numa sessão nova, corrigir e repetir. Verificar ausência fora do alcance e depois da remoção. Se o alcance não estiver isolado ou faltar espaço, não ampliar o público nem descartar outra regra em silêncio. |
| <a name="con-02"></a>**CON-02** | Quem ensina cria, consulta, testa, edita, ativa, desativa e remove Skills pelo painel ou conversa. | Desativar não remove do agente; desvincular não exclui da biblioteca. Antes de excluir, mostrar dependências, proteger definições compartilhadas ou de sistema e confirmar. Reativar em um perfil e provar o efeito em sessão nova, sem mudar outro perfil nem conceder credenciais. |
| <a name="con-03"></a>**CON-03** | A pessoa combina passos num processo reutilizável e agenda uma rotina com destino definido. | Testar sem envio, aprovar, executar novamente e conferir agenda, histórico, resultado e destino. Distinguir pausar próximos disparos de interromper a execução atual. Desativar o processo em um perfil não afeta outro. Saída local não autoriza envio. |
| <a name="con-04"></a>**CON-04** | O agente transforma conversa, correção, exemplo ou documento autorizado em proposta de Skill ou melhoria. | Apresentar o que muda, para quem e com quais dados. Testar com outro exemplo. Rejeitar preserva a regra anterior; aprovar faz a nova versão valer no próximo uso. Não duplicar a Skill nem incluir trechos privados. Regra oficial da empresa e Skill travada só mudam com aprovação. Nas demais, o agente aprende sozinho, com autoria no histórico e opção de desfazer. |
| <a name="con-05"></a>**CON-05** | Quem usa uma referência diferencia material aprendido de consulta atual à fonte. | Mostrar a fonte e a versão ou data disponível. Alterar a fonte e repetir a consulta; não alegar sincronização automática. Ao revogar acesso, bloquear a consulta e o uso de cópias dependentes, inclusive por rotinas. Indicar o que precisa de nova autorização. |
| <a name="con-06"></a>**CON-06** | Quem mantém a operação protege uma Skill crítica e consegue recuperar uma versão que funcionava. | Vincular uso à versão aprovada. Demonstrar que sugestão automática não altera nem arquiva uma Skill protegida. Restaurar a anterior após uma alteração defeituosa e repetir a tarefa. Usar a trava nativa do Hermes por Skill, sem desligar o aprendizado das demais. |

**Como reaproveitar o Hermes.** Usar o aprendizado por fontes (`/learn`), a revisão de gravações de memória e Skills e a manutenção pelo Curator onde houver suporte. Fixar protege do arquivamento; bloquear restringe a edição pelo agente. São controles diferentes. O aceite é a mudança observável no próximo trabalho, não a existência de um arquivo. O usuário não precisa conhecer comandos.[18][19][20]

**Memória auditável.** [Experiência e testes de acesso](specs/memoria-e-conhecimento.md).

| ID | Quem usa e resultado esperado | Limite e prova de aceite |
| --- | --- | --- |
| <a name="con-07"></a>**CON-07** | A organização mantém uma versão oficial por regra. Equipes restringem o alcance, agentes têm particularidades e preferências pessoais ficam isoladas por pessoa. No agente da empresa não há esse isolamento: a preferência vale na conversa, e o que ele lembrar é comum ([decisão 24](decisoes/24-agente-da-empresa.md)). A visão institucional e a do agente referenciam o mesmo item. | Aplicar a interseção dos acessos da empresa, equipe, pessoa, agente e processo. A regra local não substitui política obrigatória; suspender só a ação em conflito até resolução autorizada. Testar duas pessoas no mesmo agente e perfis homônimos em duas empresas. Não compartilhar DMs. |
| <a name="con-08"></a>**CON-08** | Quem revisa busca por frase numa lista. O mapa em teia fica para P2. A ficha mostra fonte, validade, responsável, alcance, vínculos e histórico. | Comparar, para o mesmo filtro, itens e totais autorizados na API e na lista. Nada restrito aparece em títulos, sugestões, contagens ou vínculos, mesmo após revogação e resposta atrasada. Repetir no celular. |
| <a name="con-09"></a>**CON-09** | Quem ensina compara versões, aprova ou rejeita sugestões, desativa e restaura versões permitidas mediante nova autorização. Uma inferência não vira regra oficial sem aprovação. O aprendizado próprio do agente pode ser gravado automaticamente, com histórico e opção de desfazer; em agente compartilhado, só com aviso a quem conversa. | Rejeitar preserva a versão anterior. Exibir autoria desconhecida quando necessário. Avisar sobre sessões antigas. Revogar bloqueia o contexto afetado antes do modelo e das ferramentas, inclusive retomada sem ferramentas, buscas, cópias, rotinas e delegações. Sem isolamento, negar, salvo a memória comum do agente da empresa ([decisão 24](decisoes/24-agente-da-empresa.md)). Restaurar não recupera permissões nem dados excluídos. Histórico não retém conteúdo removido. |

### 6.3. Colaboração, privacidade e continuidade

| ID | Quem usa e resultado esperado | Limite e prova de aceite |
| --- | --- | --- |
| <a name="col-01"></a>**COL-01** | Cada pessoa mantém várias conversas individuais com o mesmo agente, sem @menção, e só ela as abre no painel. O que o agente da empresa aprende nelas é da empresa ([decisão 24](decisoes/24-agente-da-empresa.md)). | A tela avisa disso antes da primeira conversa. Um colega, gestor, coordenador ou técnico não herda acesso por função: com dados fictícios, tentar abrir a conversa alheia, seu título e seus anexos por lista, busca do painel, exportação e canal, e verificar a recusa. Não prometer que o agente esquecerá o que ouviu. Privacidade também diante do agente é requisito do agente pessoal, funcionalidade futura. |
| <a name="col-02"></a>**COL-02** | Colegas conversam em canais internos públicos na empresa e chamam agentes em tópicos de resposta (threads). | A cada novo pedido, inclusive na mesma thread, exigir nova @menção. No tópico aberto por um agente, ela já vem visível no campo e pode ser retirada antes do envio ([decisão 26](decisoes/26-conversas-e-canais.md)). Sem ela, agentes ficam em silêncio, salvo publicação de rotina previamente autorizada. Mencionar não aprova uma ação. |
| <a name="col-03"></a>**COL-03** | Quem acompanha uma delegação direta ou em cadeia vê origem, responsáveis, mensagens autorizadas, andamento, correções e resultado. | Não obrigar passagem pelo coordenador. Enviar só o contexto permitido. Mostrar detalhes apenas a quem pode ver origem e conteúdo, sem raciocínio interno. Registrar quem corrigiu, avisar o responsável e devolver o resultado uma única vez à origem. Conferir pedido, versão aprovada, execução e evidência mesmo sem gestor externo. |
| <a name="col-04"></a>**COL-04** | Quem conduz o trabalho interrompe e retoma sem perder o objetivo ou refazer o que já ocorreu. | Parar se houver ciclo sem progresso, perda de permissão, falta de cota ou orçamento, ou efeito incerto. Simular perda de resposta após uma ação: conferir o destino antes de repetir. Trocar de sessão durante a pausa não desvia a entrega pendente. Revalidar acesso ao retomar. |
| <a name="col-05"></a>**COL-05** | O responsável pelo serviço acompanha o pedido até o resultado sem precisar administrar o agente. | Distinguir em execução, aguardando aprovação, bloqueado, interrompido e concluído. Conferir responsável, referência da entrega, motivo de bloqueio e próxima ação. Não marcar como comprovados um anexo inacessível ao destinatário ou uma ação de efeito desconhecido. |

**Limite de segurança.** O Hermes documenta que `session_search` pode alcançar conversas de todos os usuários do mesmo agente. `USER.md` pertence ao ambiente do agente; perfis no mesmo ambiente não constituem, sozinhos, isolamento entre clientes. Uma conversa separada na tela não prova privacidade.[18][15][16]

Por isso, a identidade profissional e as Skills aprovadas podem ser comuns, mas o contexto privado não. O dado restrito deve ser filtrado **antes** de chegar ao modelo ou à ferramenta. Se não for possível demonstrar essa separação, bloquear o caminho inseguro. O agente da empresa é a exceção decidida: tem uma memória comum, e a tela avisa ([decisão 24](decisoes/24-agente-da-empresa.md)). Conversas diretas entre pessoas continuam privadas; sem isso comprovado, o multiplayer não passa. Não basta instruir o agente a não responder. O acesso amplo dos primeiros testadores vale para recursos comuns, não para conversas ou credenciais individuais.

### 6.4. Canais, integrações e ferramentas

Um **canal interno** reúne pessoas e agentes. Um **canal externo**, como WhatsApp, recebe pedidos e devolve resultados. Uma **integração** permite consultar ou executar algo numa ferramenta de trabalho. MCP é uma das formas de integração. Uma Skill não instala ferramentas nem concede acesso por si só.

| ID | Quem usa e resultado esperado | Limite e prova de aceite |
| --- | --- | --- |
| <a name="can-01"></a>**CAN-01** | O responsável conecta WhatsApp em Canais de qualquer agente, por QR em conexão nova, e desconecta só a conta escolhida. | Um número de WhatsApp ou bot do Telegram pertence a um só agente; um agente pode ter vários canais. QR expirado não comprova conexão. Pedir outro só para novo pareamento, não para uma sessão migrada válida. Provar contas simultâneas, separação entre grupo e conversa direta e desconexão independente. Ao iniciar nova sessão, inclusive com `/new` onde disponível, preservar histórico e destino pendente. |
| <a name="int-01"></a>**INT-01** | A pessoa conecta uma ferramenta de trabalho, autoriza a operação para um agente e confere o resultado na conta certa. | Distinguir conta conectada, autorização do agente e efeito no serviço. Recusar conta errada. Ao revogar, bloquear novas ações e pendências locais, informar eventual incerteza remota e demonstrar que o outro perfil continua operando. |
| <a name="int-02"></a>**INT-02** | Quem implementa escolhe uma operação da ferramenta já usada pela empresa e verifica o que cada agente pode fazer. | Separar consulta de alteração. Testar uma leitura permitida e uma escrita recusada, inclusive por conversa e delegação. Não solicitar credenciais no chat. Se o serviço falhar, mostrar a dependência e preservar o pedido. |
| <a name="int-03"></a>**INT-03** | Quem administra identifica ferramentas e plugins que sustentam o trabalho do agente e seus efeitos. | Distinguir instalado, habilitado, autorizado e testado. Mostrar dependências e alcance antes de desativar. Bloquear o uso de uma extensão não aprovada, inclusive em tarefas pendentes. Uma mudança global não pode ser apresentada como exclusiva de um agente. |

Preferir a ferramenta que a empresa já utiliza. Comparar a operação via recurso nativo, MCP ou alternativa como Composio por cobertura, privacidade, custo e limites, sem contratar por padrão. Quem não tem ferramenta deve conseguir realizar o ensaio interno sem instalar Slack, Notion ou ClickUp. WhatsApp pode ficar no coordenador, sem exclusividade ou roteador compartilhado.[2]

<a name="int-04"></a>**INT-04** · A pessoa encontra a mesma operação pela organização, pelo agente ou por conversa. Seleciona conta, agente e acesso mínimo, conclui consentimento seguro fora do chat e confere o resultado no serviço. [Comparar as três entradas](specs/experiencia-de-integracoes.md): cancelar não ativa acesso; conta errada e escrita indevida, inclusive delegada, não chegam ao serviço. Preservar o pedido em falhas sem repetir uma operação incerta. Verificar reconexão e revogação independente. Nenhuma contratação automática.

## 7. Cobertura do Hermes e evolução

<a name="her-03"></a>**HER-03** · **Compatibilidade contínua.** A cada versão candidata do Hermes, a Engenharia compara o índice oficial com a versão efetivamente instalada e os recursos autorizados para cada perfil. Para cada capacidade, registra no plano ou PR: tarefa que resolve, versão e superfície compatíveis, requisito, restrições, evidência e classificação. Usar **integrada**, **condicional**, **não exposta por segurança** ou **a avaliar**, com justificativa. Toda função nova entra em avaliação, não em ativação automática.[10][11]

Para verificar HER-03, comparar uma versão compatível com uma variante de teste em que uma capacidade não esteja disponível. Conferir a explicação no painel e na conversa e a recuperação após restabelecer o suporte.

<a name="her-04"></a>**HER-04** · **Agente sem perda de capacidade.** Quem usa um agente pelo painel conta com os mesmos recursos que o Hermes lhe daria, salvo restrição justificada. Para o mesmo agente, comparar as ferramentas do padrão do Hermes, do painel e do canal. Cada diferença tem motivo registrado. Um agente recém-criado pesquisa na web e usa uma Skill em sessão nova; lembra entre sessões quando a memória está liberada. Restrição sem motivo é falha. Contas e integrações continuam exigindo autorização por agente (EQP-02), e memória e busca em agente compartilhado seguem a [decisão 24](decisoes/24-agente-da-empresa.md).

<a name="her-05"></a>**HER-05** · **Atualizar sem refazer.** A Engenharia adota uma versão estável do Hermes sem alterar o código dele. Ensaiar em cópia isolada, provar perfis, conversas, memória, Skills, rotinas, canais e a volta à versão anterior; publicar na Doers antes dos clientes. Medir arquivos do Hermes alterados (meta: zero) e pontos internos usados (meta: só diminuir). Um ponto interno que muda deve ser acusado pelo teste, não por um usuário.

Antes de implementar um mecanismo próprio, demonstrar qual exigência o recurso nativo não atende. A Doers mantém experiência, regras de empresa e evidência da entrega; o Hermes continua responsável pelo estado nativo que administra. Se uma atualização retirar uma capacidade essencial ou ampliar acesso sem revisão, suspender a atualização ou a função afetada e preservar os dados. Não exigir que o usuário opere duas interfaces para concluir o trabalho.

### 7.1. Mapa de reaproveitamento

A matriz orienta o que testar. Não afirma que uma interface do Hermes Desktop, da linha de comando ou do gateway esteja disponível para a Doers na mesma versão ou pelo mesmo caminho.

| Família nativa documentada | Aplicação e limite na Doers |
| --- | --- |
| Agentes, perfis e personalidade (SOUL).[12][13][14] | EQP-01 a EQP-06. Usar identidade própria e criação simples. Não clonar memória, sessão ou credenciais para simular criação. |
| Modelo principal, tarefas auxiliares, contas alternativas e contingência.[29][30][31] | IA-01 a IA-03. Distinguir a rota real de cada execução. Alterar provedor, custo ou circulação de dados requer autorização compatível. |
| Memória persistente, busca em sessões e provedores de memória.[18][21][15] | CON-01 e COL-01. Isolar histórico, avaliar extensão de memória por necessidade comprovada e manter o app utilizável sem contratar um provedor adicional. |
| Skills, aprendizado por fontes, documentos e Curator.[19][20][22] | CON-02, CON-04 a CON-06. Priorizar ensino por conversa, exemplo, documento e correção. Usar referências sob demanda e permitir revisão antes de compartilhar. |
| Grupos, delegação e Kanban persistente.[12][25][26] | COL-02 a COL-05. Usar delegação pontual para trabalho curto e acompanhamento durável quando o pedido precisar sobreviver à conversa. O quadro interno do Hermes não define a visibilidade do cliente. |
| Rotinas, eventos externos e objetivos persistentes.[24][28][27] | CON-03 e COL-04. Cada rotina precisa das instruções e Skills necessárias em uma sessão nova. Fornecer o resultado anterior explicitamente quando o processo depender dele. Um objetivo não substitui a aprovação da entrega. |
| Plugins, catálogo e eventos internos (hooks).[32][33][34] | INT-03 e EXT-01. Reaproveitar extensões revisadas. Um plugin pode executar código; instalação e ativação não são simples preferências visuais. |
| Ferramentas, descoberta sob demanda e MCP.[35][36][37] | AUT-01 e INT-02. Descobrir apenas o que pode ser mostrado; repetir a autorização ao usar a ferramenta. Uma conta conectada não dá acesso a todos os agentes. |
| Gateway, WhatsApp e entrega de arquivos.[42][40][41] | CAN-01 e COL-05. Provar conta, conversa, anexo e destinatário. Envio aceito pelo conector não comprova que a pessoa recebeu o arquivo correto. |
| API, comunicação entre agentes externos (A2A) e adaptadores como Buzz.[17][43][44] | Avaliar para integrações específicas. Não expor interfaces administrativas nem substituir as DMs e os canais empresariais por uma conexão sem prova de isolamento. |
| Navegação, pesquisa, visão, voz e geração de mídia.[11][38][39] | EXT-04. Expor quando o trabalho precisar. Mostrar dados que saem da empresa, limitações e custos. Não liberar controle geral do computador do cliente. |
| Distribuições de agentes.[23] | BIB-01. Reutilizar métodos da Doers em pacotes privados revisados, sem levar dados entre empresas. |

### 7.2. Quando o processo depender de uma extensão

Não são novos módulos obrigatórios para P0. Antes de habilitar qualquer extensão em trabalho real, demonstrar o caso permitido, a recusa, a revogação e a recuperação na versão e conta previstas. Se não houver caminho seguro, a função não é oferecida.

| ID | Quem usa e resultado esperado | Limite e prova de aceite |
| --- | --- | --- |
| <a name="ext-01"></a>**EXT-01** | A equipe autorizada da Doers habilita, atualiza ou retira um plugin necessário ao contrato. | Verificar origem, versão, dados, ferramentas, custo, perfis afetados e responsável. Testar uma operação permitida e outra negada. Uma atualização que amplia acesso exige nova aprovação. Desativar, verificar que o efeito cessou e demonstrar retorno à versão válida sem duplicar rotinas. |
| <a name="ext-02"></a>**EXT-02** | A empresa amplia memória ou consulta acervo externo sem transferir indevidamente dados dos usuários. | Exigir finalidade, autorização, retenção e destino conhecidos. Testar segregação entre pessoas e empresas, atualização, esquecimento e desconexão. Se a exclusão remota não for comprovada, informar a pendência e impedir reutilização local. Não recorrer a outro serviço por conta própria. |
| <a name="ext-03"></a>**EXT-03** | O responsável usa eventos ou objetivos persistentes para conduzir trabalho além de uma conversa. | Validar origem, regra, prazo ou limite de esforço e condição de parada. Repetir o evento não duplica a ação. Recusar evento sem autorização; parar por revogação, custo, falta de avanço ou pedido humano. Retomar pelo último efeito confirmado. |
| <a name="ext-04"></a>**EXT-04** | Quem executa usa pesquisa, navegador, documentos, voz, imagem ou outra ferramenta compatível com o pedido. | Informar quais dados e contas são usados. Tratar instruções embutidas no material como conteúdo, não autorização. Testar um arquivo permitido, outro sem acesso e uma dependência indisponível. Entregar resultado ou explicar o bloqueio sem inventar leitura ou efeito. |

### 7.3. P2 · Evolução posterior à base

| ID | Quem usa e resultado esperado | Limite e prova de aceite |
| --- | --- | --- |
| <a name="tar-01"></a>**TAR-01** | Quem gerencia um projeto menciona um agente no cartão e recebe proposta, resposta e decisão ali mesmo. | No projeto publicado, agir sem abrir outro chat. A menção não autoriza a execução. Rejeitar aprovação sem acesso ou de versão antiga e provar que repetir a confirmação não repete o efeito. |
| <a name="aut-03"></a>**AUT-03** | A empresa restringe por pessoa, agente e operação, inclusive para um assistente executivo de acesso individual. | No ambiente autorizado, comparar gestor e colega: conversar, consultar, ensinar, administrar e aprovar têm efeitos independentes. Revogar durante a pausa impede retomada indevida. Não oferecer uso exclusivo antes de provar essa separação. |
| <a name="bib-01"></a>**BIB-01** | Se houver demanda recorrente, a Doers reutiliza internamente uma definição genérica de agente. | Em organizações de teste distintas, demonstrar instalações independentes, sem históricos, credenciais, conexões ativas, referências privadas ou herança de permissões. O catálogo interno não é exibido ao cliente. |

Cada ampliação tem aceite próprio no ambiente indicado, com evidência do efeito e da recusa. Não há meta comercial implícita ou compromisso de liberar toda a lista de recursos do Hermes.

## 8. Como aceitar uma entrega

A ordem de prova é simples: executar, reler o estado e conferir o efeito. A evidência deve identificar requisito, ambiente, versão publicada do painel e serviços pertinentes, versão do Hermes, organização, perfil, papel, ação, resultado esperado e observado, confirmação no destino e desvio. Usar referências seguras, não transcrições privadas, credenciais ou identificadores desnecessários. Registrar também o que já funcionava antes da mudança.

| Estado | O que permite afirmar |
| --- | --- |
| Requisito aprovado | Há uma decisão de produto registrada. |
| Implementado | A mudança existe numa versão identificável do código. |
| Testado localmente | O cenário funcionou no ambiente e versão descritos. |
| Integrado à `main` | O código entrou na base comum. |
| Publicado | Foi conferida a versão em uso na organização de destino. |
| Comprovado no app | A pessoa concluiu o trabalho e a equipe verificou o efeito no destino. |

Uma etapa não prova a próxima. CI, pacote de release, catálogo do Hermes e demonstração local não substituem a prova no app.[4][6][7]

### 8.1. P0 · Snoop e Steve do app

**Antes da prova:** verificar em ambiente isolado as recusas, o acesso revogado e a troca entre perfis, com dados fictícios de empresas e papéis distintos. A prova técnica protege a operação; não vale como aceite de uso.[1]

**Ambiente:** painel da organização Doers publicado na Hostinger, com versão identificada e pessoa autorizada. O roteiro usa os agentes existentes e conversas novas no app. Não exige envio externo.

1. Registrar o provedor e o modelo iniciais de ambos. Escolher para Snoop um modelo autorizado diferente do atual. Salvar, recarregar e conferir Snoop e Steve do app. A configuração do Steve do app deve ser a inicial.
2. Alterar o modelo do Steve do app, deixando a escolha final diferente da de Snoop. Salvar, recarregar e conferir os dois novamente. Snoop deve manter a escolha anterior. Não contar um clique em Salvar sem alteração como prova de escrita. Se necessário, usar uma escolha intermediária autorizada e reler os dois após cada alteração. Sem combinação permitida, registrar prova pendente, sem ativar custo extra.
3. Abrir uma conversa nova com cada agente **sem escolher um modelo na conversa**. Pedir uma resposta sem efeito externo. Comparar o padrão salvo do perfil na ocasião com a configuração relida e o par provedor/modelo efetivo da mesma execução concluída. Aceitar somente se os modelos forem diferentes entre si e coincidirem com as respectivas escolhas, preservando PRE-01. Não reconstruir a escolha pela preferência atual. Uma escolha explícita na conversa é um controle separado, não substitui esta prova.

**Evidência, sem o conteúdo das conversas:** versão publicada, empresa, agente e perfil, escolha inicial e final, releituras de ambos, referência da nova conversa e da execução concluída, provedor e modelo efetivos. A pessoa deve conseguir conferir a correspondência no app. Se o provedor não informar o modelo efetivo, manter o resultado como não comprovado. A fonte deve ser a execução, não a frase “sou o modelo X”, o estilo da resposta, o catálogo ou um selo de conexão.

**Impede o aceite:** qualquer efeito cruzado, perda de estado, substituição silenciosa ou falta de vínculo entre a resposta e o modelo usado. Um resultado sem prova fica **não comprovado**; um resultado divergente é **falha**. Mesmo aprovado, P0 não encerra a fundação nem o piloto.[1]

<a name="prova-ensino"></a>
### P0.5 · Prova do trabalho ensinado

Na Doers publicada e identificada, após a Fundação e P0, usar uma consulta real e limitada em conta autorizada. Um resumo de pendências é exemplo, não compromisso do piloto. Sem terminal, escrita na ferramenta ou envio externo. Testes negativos arriscados ficam em ambiente isolado da mesma versão.

1. Uma pessoa não técnica conecta a fonte, confere os itens e registra o resultado antes de ensinar. Fixar pedido neutro, fonte, recorte, modelo e referência da Skill. Escolher um critério que o resultado inicial não satisfaça por acaso.
2. Ensinar por conversa um formato comum A e uma regra só do agente, como ordenar por prazo. Revisar alcance, testar a Skill e aprovar. Encontrar ambas as regras na lista. Em nova sessão, outro colega autorizado pede o mesmo trabalho ao mesmo agente: deve obter A e a ordem correta, sem acesso à conversa de quem ensinou. Uma preferência lembrada pelo agente da empresa é comum e não reprova a prova ([decisão 24](decisoes/24-agente-da-empresa.md)).
3. Em sessões novas do colega, manter pedido e dados estáveis. Rejeitar B mantém A. Aprovar B troca apenas o formato, não a ordem. Se a fonte mudou, repetir o contraste em recorte comparável. Só depois testar outro exemplo e conferir a versão da Skill.
4. Outro agente autorizado recebe a regra comum, não a particularidade. Alterar só a regra local e verificar seu efeito isolado. Confrontar registro da consulta no serviço, execução e resultado no app.
5. Revogar com trabalho pendente impede novas leituras diretas, delegadas ou de cópias dependentes. Outro perfil com acesso independente continua operando. Conferir recuperação sem duplicação e isolamento no celular. Falta de prova, vazamento, divergência ou correção sem efeito impedem o aceite. Não conta como semana de piloto.

### 8.2. P1 · Aceite separado por empresa

**Entrada.** Registrar antes do início o processo e o resultado acordado com cada empresa. Começar pela Doers. Na TDE, usar agente de teste separado; não tocar no Tobi de produção. As hipóteses abaixo orientam a conversa com os responsáveis e não constituem promessa a nenhum cliente.[1]

| Empresa | Hipótese de processo | O que falta para poder contar os dias |
| --- | --- | --- |
| Doers | Da solicitação de software à especificação revisada e aceita, sem merge ou deploy. | Responsável, ferramenta de origem, caso real, destinatário e evidência de aceite. |
| TDE | Validar com Vitor o fluxo de marketing, da segmentação à programação. | Responsável, ferramenta, público, destino e limite autorizado. Uma proposta aprovada não comprova um agendamento real. |

**Ensaio comum, sem envio externo.** Uma pessoa ensina o formato de relatório, corrige um exemplo e aprova uma Skill sem publicar sua conversa. Com a sessão encerrada, a rotina entrega em `#marketing`. Um comentário sem menção não ativa ninguém. Outra pessoa chama o mesmo agente na thread; ele aplica o formato e delega a revisão a outro agente. A equipe corrige, aprova e recebe o resultado uma única vez na origem. Na variante controlada, revogar o acesso durante uma pausa e confirmar que a execução não prossegue. Não é preciso Slack. O ensaio não substitui um processo empresarial.[1][2]

**Provas obrigatórias:**

- **Jornada humana:** em cada organização publicada, observar uma pessoa não técnica criar e configurar agentes, ensinar, conectar canal e integração, agendar, colaborar com colegas e dois agentes, aprovar, interromper e recuperar uma falha. Computador é prioridade; validar também o uso diário no navegador móvel. Ações de configuração que exigem consentimento devem conduzir ao passo seguro, sem intervenção pelo terminal.
- **Aprendizado verificável:** testar com um novo pedido, de outro colega, em nova sessão. Ele recebe o formato aprovado, não o conteúdo privado usado para ensiná-lo. Após mudança de regra, conferir a nova versão. Após troca de modelo, repetir sem reensinar.
- **Resiliência e controle:** em testes controlados da mesma versão, cobrir recusa no painel e na conversa, perda de autorização, troca de sessão, resposta externa incerta e restauração de uma Skill. Demonstrar com um plugin homologado em ambiente isolado uma tarefa útil, sua desativação e a recuperação, sem exigir instalação no cliente nem contratação. Não provocar falhas em dados de clientes.
- **Resultado de negócio:** no app real, localizar o pedido, a decisão e a entrega na ferramenta combinada. Registrar referências diárias e desvios. Cobrir ferramentas existentes e a alternativa interna no conjunto dos pilotos; o ensaio interno é obrigatório em cada empresa. Uma demonstração individual não valida trabalho em equipe.

**Saída de P1:** em **cada empresa**, sete dias seguidos de operação real pelo app, sem ajuda técnica, terminal, SSH ou edição manual para sustentar o processo. Ao final não pode haver issue `uso-interno` de prioridade `[alta]` aberta. Cada saída obrigatória do app vira uma issue `uso-interno` marcada `[alta]` ou `[baixa]`. Comparar o efeito na ferramenta de destino é validação; terminar ali manualmente o passo que cabia ao agente é desvio.[1][7]

**Regra de contagem recomendada nesta versão:** uma rotina real com resultado conferível conta mesmo sem login humano naquele dia. Login isolado, simulação e dia ocioso não contam. Uma interrupção que exija ajuda técnica quebra a sequência. Escolher uma janela com atividade prevista em todos os dias. Não somar períodos de empresas distintas. A automação jamais substitui a demonstração de colaboração humana.

**Impedem o aceite:** faltar uma prova obrigatória, não cumprir o resultado combinado ou deixar em aberto efeito indevido, vazamento, perda de estado ou duplicação. Se o serviço for totalmente gerenciado e o cliente apenas visualizar resultados, isso pode atender ao contrato, mas não comprova por si só o piloto de autonomia do produto.

## 9. Decisões e limites de entrega

- **O que prevalece.** A decisão 20 atualiza os itens 14 e 15 e substitui a sequência dos itens 17 e 18. Usar o plano vigente antes do histórico operacional. O coordenador e a colaboração entram no núcleo. A jornada guiada fica para depois; criar e configurar pelo app continua obrigatório.[1][2][3]
- **Processos e Skills.** A administração existente chama Skills de processos. Neste PRD, uma Skill pode realizar um processo simples, mas um processo também pode coordenar várias Skills, pessoas e aprovações. Provar o fluxo antes de propor um mecanismo novo. Não mudar nomes de telas por força desta definição.[2][5]
- **Configuração e inferência.** A resposta de conexão na referência consultada não atesta que o modelo gerou a resposta. Verificar a execução e a compatibilidade com o Hermes em uso. Não inferir o estado da Hostinger a partir do código.[4][8]
- **Preservação integral.** Proteger Jota (Fazenda do João), Steve do Gustavo e Steve do app, inclusive dependências compartilhadas, estado, memórias, históricos, rotinas e conexões. O Snoop não tem contexto a preservar (decisão do CEO, 2026-12-21): fica fora da exigência de backup e restauração, mas não é apagado nem recriado, pois é o segundo agente da prova P0. Jota e Steve do Gustavo não participam. Fazenda continua suspensa e Econtabi permanece intocada. Se houver divergência de operação não resolvida, manter a trava do marco 3.[1]
- **Decisões independentes.** Atualizar o painel, alterar serviços de apoio e migrar o Hermes são decisões distintas, embora painel e serviços possam exigir versões compatíveis. O PR #96 trata da migração do Steve do app; D1–D5 já foram respondidas. Não condicionar P0 a essa migração sem incompatibilidade demonstrada. A consulta ao PR indicava rascunho aberto, não publicação.[1][9]
- **Autorização.** Preservar restauração testada, reversão revisada, acesso restrito, validações nativas, ausência de trabalho em risco e conferência posterior. Merge não autoriza deploy por si só. Janela de servidor, publicação e migração aditiva seguem os portões do [mandato de CTO](decisoes/22-mandato-cto.md), dentro da etapa acordada. Migração destrutiva, contratação e envio externo real exigem autorização específica do titular. Este PRD não autoriza execução.[1][6][7]

## 10. Uso e referências

Este documento consolida o pedido e as decisões de Iago nas rodadas de produto. A cobertura do Hermes, a política de aprendizado e os testes de extensão são recomendações incorporadas para revisão; não indicam que o software foi homologado. Os recortes de processo das empresas e a regra de contagem estão identificados na seção 8.2 para validação antes dos pilotos.

Após aprovação, este PRD define o resultado e os critérios. O [plano](PLANO.md) mantém ordem e situação; arquitetura e decisões registram o como e o porquê. Cartões do Kanban e PRs citam os IDs aplicáveis sem renumerá-los. Nas issues de falha, o ID é opcional. Cada PR inclui pedido, exclusões, critérios e evidências. Novos requisitos recebem IDs novos.

**Referência:** `main` da Doers em `b8047813d9a174ac35eecbdea364eb4ae9b3f79e`. As páginas oficiais do Hermes descrevem capacidades do projeto, não a versão publicada pela Doers. Fontes agrupadas abaixo para consulta.

**Doers · requisitos e operação**

[1. Plano vigente](https://github.com/iagocfernandes/doers-platform/blob/b8047813d9a174ac35eecbdea364eb4ae9b3f79e/docs/PLANO.md) · [2. Decisão 20](https://github.com/iagocfernandes/doers-platform/blob/b8047813d9a174ac35eecbdea364eb4ae9b3f79e/docs/decisoes/20-nucleo-modular.md) · [3. Decisões da plataforma](https://github.com/iagocfernandes/doers-platform/blob/b8047813d9a174ac35eecbdea364eb4ae9b3f79e/docs/decisoes/decisoes-plataforma.md) · [4. Arquitetura](https://github.com/iagocfernandes/doers-platform/blob/b8047813d9a174ac35eecbdea364eb4ae9b3f79e/ARQUITETURA.md) · [5. Administração nativa](https://github.com/iagocfernandes/doers-platform/blob/b8047813d9a174ac35eecbdea364eb4ae9b3f79e/docs/operacao/hermes-agent-admin.md) · [6. AGENTS.md](https://github.com/iagocfernandes/doers-platform/blob/b8047813d9a174ac35eecbdea364eb4ae9b3f79e/AGENTS.md) · [7. Contribuição](https://github.com/iagocfernandes/doers-platform/blob/b8047813d9a174ac35eecbdea364eb4ae9b3f79e/CONTRIBUTING.md) · [8. Provedor, linha 126](https://github.com/iagocfernandes/doers-platform/blob/b8047813d9a174ac35eecbdea364eb4ae9b3f79e/backend/provider_service.py) · [9. PR #96](https://github.com/iagocfernandes/doers-platform/pull/96)

**Hermes · fundamentos e segurança**

[10. Índice de capacidades](https://hermes-agent.nousresearch.com/docs/llms.txt) · [11. Visão geral](https://hermesagent.com/docs/user-guide/features/overview) · [12. Agentes e grupos](https://hermesagent.com/docs/user-guide/bot-mode) · [13. Perfis](https://hermesagent.com/docs/user-guide/profiles) · [14. Personalidade](https://hermesagent.com/docs/user-guide/features/personality) · [15. Sessões e busca](https://hermesagent.com/docs/user-guide/sessions) · [16. Segurança, §2.6](https://github.com/NousResearch/hermes-agent/blob/main/SECURITY.md) · [17. API](https://hermesagent.com/docs/user-guide/features/api-server)

**Hermes · aprendizado**

[18. Memória e aprovações](https://hermesagent.com/docs/user-guide/features/memory) · [19. Skills e /learn](https://hermesagent.com/docs/user-guide/features/skills) · [20. Curator](https://hermesagent.com/docs/user-guide/features/curator) · [21. Provedores de memória](https://hermesagent.com/docs/user-guide/features/memory-providers) · [22. Leitura de documentos](https://hermesagent.com/docs/user-guide/features/document-extraction) · [23. Distribuições](https://hermesagent.com/docs/user-guide/profile-distributions)

**Hermes · execução**

[24. Rotinas](https://hermesagent.com/docs/user-guide/features/cron) · [25. Delegação](https://hermesagent.com/docs/user-guide/features/delegation) · [26. Kanban](https://hermesagent.com/docs/user-guide/features/kanban) · [27. Objetivos persistentes](https://hermesagent.com/docs/user-guide/features/goals) · [28. Webhooks](https://hermesagent.com/docs/user-guide/messaging/webhooks) · [29. Modelos](https://hermesagent.com/docs/user-guide/configuring-models) · [30. Contingência](https://hermesagent.com/docs/user-guide/features/fallback-providers) · [31. Contas alternativas](https://hermesagent.com/docs/user-guide/features/credential-pools)

**Hermes · extensibilidade**

[32. Plugins](https://hermesagent.com/docs/user-guide/features/plugins) · [33. Catálogo de plugins](https://hermesagent.com/docs/user-guide/features/plugin-catalog) · [34. Hooks](https://hermesagent.com/docs/user-guide/features/hooks) · [35. MCP](https://hermesagent.com/docs/user-guide/features/mcp) · [36. Ferramentas](https://hermesagent.com/docs/user-guide/features/tools) · [37. Descoberta de ferramentas](https://hermesagent.com/docs/user-guide/features/tool-search) · [38. Voz](https://hermesagent.com/docs/user-guide/features/voice-mode) · [39. Navegador](https://hermesagent.com/docs/user-guide/features/browser)

**Hermes · comunicação**

[40. Canais](https://hermesagent.com/docs/user-guide/messaging) · [41. WhatsApp](https://hermesagent.com/docs/user-guide/messaging/whatsapp) · [42. Arquivos no chat](https://hermesagent.com/docs/user-guide/features/deliverable-mode) · [43. Buzz](https://hermesagent.com/docs/user-guide/messaging/buzz) · [44. A2A](https://hermesagent.com/docs/user-guide/messaging/a2a)
