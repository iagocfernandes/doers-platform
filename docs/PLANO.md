# Plano de desenvolvimento da plataforma Doers

Fonte da ordem de execução e do estado das etapas. A [decisão 20](decisoes/20-nucleo-modular.md) atualiza
os itens 14, 15, 17 e 18 do [registro](decisoes/decisoes-plataforma.md).
Atualize este arquivo no PR que mudar o estado de uma etapa.

## Meta do ciclo

Uma pessoa não técnica cria uma equipe, ensina o trabalho, conecta ferramentas
e acompanha uma entrega com colegas e dois agentes. Trocar de modelo não deve
obrigar a empresa a reconstruir a operação. O agente principal do item 15 entra
na base agora, não após o teste de quatro organizações.

## Estrutura do produto

Os agentes são Hermes; a Doers constrói o painel multiplayer e a hospedagem. Toda etapa
abaixo segue a [decisão 23](decisoes/23-aproveitar-o-hermes.md): usar o nativo, não alterar o
código do Hermes e não tirar capacidade do agente sem motivo.

## Etapas e critérios de saída

A [decisão 21](decisoes/21-governanca-conhecimento.md) antecipa ensino e uma integração de leitura. A ordem sozinha não autoriza mudanças no servidor: a etapa precisa estar acordada com o titular, e a execução segue o [mandato de CTO](decisoes/22-mandato-cto.md). Os números não são os marcos operacionais antigos.

**Ponto de partida (21/12/2026):** 1A–1C e as correções de backup até #109 estão na `main`.
O ensaio local conferiu 127.463 entradas sintéticas. Não comprova recuperação real,
publicação nem P0. A análise 2A continua separada; não antecipa 2B.

**Estado em 22/12/2026:** P0 aprovada na Doers publicada, com
[evidência e limites](operacao/janelas/p0-publicacao-doers.md#prova-p0-do-titular-22122026).
Backup do Steve do app restaurado do Drive. Continuam abertas a saída integral da
Fundação e a [#107](https://github.com/iagocfernandes/doers-platform/issues/107):
as publicações foram manuais, sem deployer nem monitor automáticos.

**Experiência do painel, aberta em 26/12/2026:** frente contínua, sem esperar a etapa 5. A
[decisão 25](decisoes/25-experiencia-do-painel.md) fixa a ordem e o [guia de interface](specs/guia-de-interface.md)
diz quando uma tela está pronta. A entrega 1 (menu e Conversas) está no painel de teste e
[passou no navegador](operacao/janelas/p0-publicacao-doers.md#décima-quarta-publicação-27122026) com dados reais da Doers. O titular
já usa a tela e pediu para recolher a lista de conversas. Isso e a entrega 2 (Hoje) estão no painel de teste
desde a [décima quinta publicação](operacao/janelas/p0-publicacao-doers.md#décima-quinta-publicação-27122026). Falta o teste do titular em Hoje.
A entrega 3 (primeiro acesso) está no painel de teste desde a [décima sexta publicação](operacao/janelas/p0-publicacao-doers.md#décima-sexta-publicação-27122026). Falta a prova com um convite real.
A primeira versão da entrega 4 (conversas e canais) está no painel de teste desde a [décima sétima publicação](operacao/janelas/p0-publicacao-doers.md#décima-sétima-publicação-27122026). Falta a prova com duas pessoas.

**Fundação, levantamento de 22/12/2026** (código e testes locais, com empresas fictícias; não é prova em produção):

| Exigência da saída | Situação |
| --- | --- |
| Leituras e escritas recusadas para outra empresa, agente alheio, sessão ausente ou vencida e pessoa removida; escritas recusadas para leitor | Coberta em todas as rotas de agente e organização por `backend/test_route_authorization_matrix.py`. Rotas novas entram sozinhas. |
| Identidade e provedor por perfil, sem fallback | Coberta por testes de perfis, provedor e modelo; P0 comprovou na Doers. |
| Revogação antes da execução | **Ligada só no painel de teste da Doers, em 22/12/2026.** Pedido na fila e tarefa aprovada por quem não tem acesso não chegaram ao agente ([evidência](operacao/reconferencia-de-acesso.md#ativação-na-doers-22122026)). Um segundo membro, operador, usou tarefa imediata, agendada e conversa normalmente. Em 26/12/2026, a perda de acesso e a recusa de uma ferramenta conectada foram provadas no servidor com uma conta de teste ([registro](operacao/janelas/p0-publicacao-doers.md#décima-segunda-publicação-26122026)); a [prova](operacao/reconferencia-de-acesso.md#roteiro-da-prova-de-saída) se repete em cada cliente, antes de a equipe dele entrar. Falta a espera durante queda do Supabase. As ferramentas MCP do próprio Hermes, como o Notion do Steve, ficam fora da proteção e são alcançadas por todo operador. Clientes continuam sem a proteção: ali a credencial precisa antes ficar fora do alcance do agente. |

A última linha contraria [AUT-01 e AUT-02](PRD.md#aut-01), e a [regra de compartilhamento](specs/organization-work-sharing.md)
descreve o comportamento atual. O Office não tem hoje como consultar a associação sem a sessão da pessoa;
o caminho depende de decisão do titular.

| Etapa | Prioridade | Evidência para avançar |
| --- | --- | --- |
| 0 · Plano | Referência inicial | Plano, decisões e entradas coerentes, links e diff verificados, revisão independente e humana. |
| 1 · Fundação | Organizações, agentes, perfis, provedores e permissões | Com duas empresas e papéis distintos, verificar identidade e provedor por perfil, leituras e escritas autorizadas e recusadas, revogação antes da execução e ausência de fallback. O recorte 1A sozinho não conclui a etapa. |
| 1A · Isolamento de Skills | Primeiro recorte de 1, sem redesenho | Com dados fictícios, desativar e reativar a mesma habilidade em A. Repetir a chave sem duplicar o efeito; reler após cada ação e comparar B no mesmo vínculo, raiz e outra empresa: nada muda neles. Recusar perfil omitido, divergente, vínculo indevido e ator sem permissão antes da escrita. Separar prova da rota, persistência e efeito em sessão nova. |
| 1B e 1C · Modelo por agente | Antes de P0 | Separar configuração autorizada, valor salvo e resposta efetiva do mesmo perfil e turno. Testar sessão nova sem seleção, seleção explícita e retorno ao padrão, retomada e revogação. |
| P0 · Primeiro teste real | Doers publicada | [Provar o padrão de Snoop e Steve do app](PRD.md#81-p0--snoop-e-steve-do-app). P0 e a saída integral da Fundação são condições distintas para 2B; a dispensa está na linha de 2B. |
| 1D · Base Hermes sustentável | Após a Fundação, antes de 2B, salvo a dispensa em 2B | Agente criado pelo painel pesquisa na web e usa Skill; memória em agente compartilhado só com aviso na tela. Painel e canal com os mesmos recursos, salvo motivo registrado. Teste de compatibilidade acusa ponto interno que mudou. Versão estável atual ensaiada em cópia isolada, com volta testada ([feito em 23/12/2026 com a 1.0.8](decisoes/23-aproveitar-o-hermes.md)), e publicada na Doers. Steve e Snoop [passaram para a 1.0.8 em 29/12/2026](operacao/janelas/atualizacao-hermes-1.0.8.md#resultado-da-janela-29122026); faltam os testes do titular e atualizar a tela do WhatsApp no painel. O [plugin da Doers](decisoes/23-aproveitar-o-hermes.md#plugin-da-doers-no-lugar-dos-ajustes-23122026) substitui os ajustes de ferramentas no código do Hermes; a [instalação e a volta foram ensaiadas em cópia do Steve](decisoes/23-aproveitar-o-hermes.md#ensaio-da-instalação-do-plugin-23122026) e ele [está instalado no Steve e no Snoop](decisoes/23-aproveitar-o-hermes.md#instalação-no-steve-real-23122026); no teste do titular a leitura do Gmail funcionou no painel; no WhatsApp, o teste passou depois da atualização do serviço de integrações. A troca no Steve do app segue o PR #96, que precisa ser refeito para essa versão. Nenhum ajuste novo no código do Hermes. |
| 2A · Capacidades do Hermes | Análise em paralelo | Por operação, comparar documentação, referência, interface, restrição e evidência. Separar disponível, condicional, não exposta por segurança e a avaliar. Registrar suporte instalado desconhecido até verificação permitida. |
| 2B · Conhecimento e acesso | Liberada pelo titular em 24/12/2026, só na Doers, sem esperar o que a [decisão 24](decisoes/24-agente-da-empresa.md#o-que-o-ok-do-titular-dispensa) lista de Fundação, 1D e 2A. Nada disso é dispensado antes do primeiro cliente | Só o que o Hermes não atende: pessoas e versão da regra oficial, que vive como Skill travada. Quatro entregas, só com agente da empresa: ver e desfazer aprendizados, regra oficial, mesma regra em mais de um agente e saída de pessoa. Autorização por item e equipes ficam para quando um cliente precisar separar setores. |
| 2C · Memória auditável | Após 2B | Memória e Skills nativas do Hermes, com busca em lista, autoria, histórico, desfazer e trava; sem metadados de terceiros nem segunda memória. O mapa em teia fica para P2. |
| 2D · Uma integração | Após 2B, em paralelo com 2C | Mesma consulta nas três entradas, conferir o efeito na conta certa e revogar sem afetar outro perfil. |
| 2E e 2F · Skill e ensino | Convergência de 2C e 2D | Ensinar por conversa e fonte permitida, testar outro exemplo e comprovar aprovação, rejeição e versão sem vazamento. |
| 2G · P0.5 | Antes de automatizar | [Prova supervisionada de trabalho ensinado](PRD.md#prova-ensino) com colega e consulta verificável. |
| 3 · Processos, rotinas e autonomia | Depois de 2G | Agenda, fuso, histórico e destino comprovados. Revogar na pausa, retomar sem duplicação e exigir evidência antes de aumentar autonomia. |
| 4 · Agentes e primeiro acesso | Gestão completa | Nomear o coordenador sem IA, verificar o provedor e criar por conversa um segundo agente. Cancelar e retomar sem duplicar. Trocar o modelo preservando identidade, memória, processos, rotinas e acessos. |
| 5 · Experiência multiplayer | Sessões, canais e delegação juntos | Demonstrar o roteiro abaixo sem Slack. Testar também cancelamento, revogação durante pausa e entrega pendente após mudança de sessão. Pessoas e canais são da Doers; avaliar o recurso nativo para a conversa entre agentes. |
| 6 · Canais externos e expansão das integrações | Por agente | Provar isolamento de contas, destino correto e desconexão individual; conectar e revogar uma ferramenta sem afetar outro perfil. Verificar o resultado no serviço, não só no painel. |
| 7 · Pilotos empresariais | Doers primeiro, depois Todo Dia Energia (TDE) | Cumprir o aceite por empresa, respeitando as travas de publicação. |
| 8 · Gestor avançado | Só após validar a base | Em projeto ou Kanban, @menção leva contexto e resposta ao próprio cartão. Aprovar ali exige intenção explícita, responsável autorizado e versão exata; impedir repetição. |

**Demonstração em teste:** uma rotina autorizada publica um relatório em
`#marketing`. Sem marcação, os agentes ficam em silêncio. Com @menção na
thread, um agente prepara e delega a revisão a outro. Uma pessoa autorizada
acompanha, corrige e aprova. A resposta volta uma vez à mesma thread; outro
participante não vê as DMs. Sem envio externo.

**Aceite dos dois pilotos:** definir antes o responsável, ferramenta de origem,
processo real e resultado verificável. Na Doers, fábrica de software é hipótese;
na TDE, validar com Vitor o fluxo de marketing, da segmentação à programação.
Usar agente de teste separado, sem tocar no Tobi de produção. Cobrir ferramentas
existentes e alternativa interna. Uma conta individual não valida colaboração.

Em **cada empresa**, observar uma pessoa não técnica criar, configurar e ensinar,
conectar canal e integração, agendar, acompanhar dois agentes, aprovar,
interromper e recuperar uma falha. Registrar versão, período, resultado e desvios:
**sete dias seguidos só pelo app**, sem ajuda técnica, terminal, SSH ou edição
manual e sem `[alta]` de `uso-interno` aberta ao final. Simulação não conta.

## Requisitos por etapa

O [PRD](PRD.md) define o resultado e a prova de produto. P0, P0.5, P1 e P2 são
horizontes de aceite, não números de etapa. Este mapa orienta a leitura;
não muda a ordem, não conclui etapas nem autoriza execução ou publicação.

| Etapa ou recorte | Requisitos relacionados |
| --- | --- |
| 0 · Plano | [Escopo e horizontes do PRD](PRD.md#3-o-que-entra-no-ciclo). |
| 1 · Fundação e garantias contínuas | [CTX-01](PRD.md#ctx-01), [AUT-01](PRD.md#aut-01), [AUT-02](PRD.md#aut-02), [PRE-01](PRD.md#pre-01), [HER-01](PRD.md#her-01), [HER-02](PRD.md#her-02). [GOV-01](PRD.md#gov-01) desde a primeira operação auditável. A cada atualização do Hermes: [HER-03](PRD.md#her-03). |
| 1A · Isolamento de Skills | Recorte de [CON-02](PRD.md#con-02) com [CTX-01](PRD.md#ctx-01) e [AUT-01](PRD.md#aut-01), sem antecipar toda a gestão de Skills. |
| 1B e 1C · Primeiro teste real (P0) | [IA-01](PRD.md#ia-01), [IA-02](PRD.md#ia-02), [IA-03](PRD.md#ia-03). [Prova no painel publicado](PRD.md#81-p0--snoop-e-steve-do-app), não aceite do piloto. |
| 1D · Base Hermes | [HER-04](PRD.md#her-04), [HER-05](PRD.md#her-05), [HER-03](PRD.md#her-03). |
| 2A · Análise | [HER-01](PRD.md#her-01), [HER-03](PRD.md#her-03). |
| 2B · Garantias mínimas antes de compartilhar | [EQP-03](PRD.md#eqp-03), [EQP-04](PRD.md#eqp-04), [COL-01](PRD.md#col-01), [CON-07](PRD.md#con-07), [CON-09](PRD.md#con-09). |
| 2C · Memória | [CON-01](PRD.md#con-01), [CON-07](PRD.md#con-07), [CON-08](PRD.md#con-08), [CON-09](PRD.md#con-09). |
| 2D · Intenção, conexão e operação | [INT-01](PRD.md#int-01), [INT-02](PRD.md#int-02), [INT-03](PRD.md#int-03), [INT-04](PRD.md#int-04). |
| 2E a 2G · Ensinar e provar | [CON-02](PRD.md#con-02), [CON-04](PRD.md#con-04), [CON-05](PRD.md#con-05), [CON-06](PRD.md#con-06) e [P0.5](PRD.md#prova-ensino). |
| 3 · Processos, rotinas e autonomia | [CON-03](PRD.md#con-03), [AUT-02](PRD.md#aut-02), [GOV-01](PRD.md#gov-01). |
| 4 · Agentes e primeiro acesso assistido | [EQP-01](PRD.md#eqp-01), [EQP-02](PRD.md#eqp-02), [EQP-03](PRD.md#eqp-03), [EQP-04](PRD.md#eqp-04), [EQP-05](PRD.md#eqp-05), [EQP-06](PRD.md#eqp-06). |
| 5 · Experiência multiplayer | [COL-01](PRD.md#col-01), [COL-02](PRD.md#col-02), [COL-03](PRD.md#col-03), [COL-04](PRD.md#col-04), [COL-05](PRD.md#col-05). |
| 6 · Canais externos e integrações | [CAN-01](PRD.md#can-01), [INT-01](PRD.md#int-01), [INT-02](PRD.md#int-02), [INT-03](PRD.md#int-03), [INT-04](PRD.md#int-04). |
| 7 · Pilotos (P1) | [Aceite por empresa](PRD.md#82-p1--aceite-separado-por-empresa), reunindo as provas anteriores. |
| Conforme o processo, sem etapa própria | [EXT-01](PRD.md#ext-01), [EXT-02](PRD.md#ext-02), [EXT-03](PRD.md#ext-03), [EXT-04](PRD.md#ext-04) só quando a extensão for necessária. |
| 8 · Gestor avançado (P2) | [TAR-01](PRD.md#tar-01). Outras evoluções sem etapa definida: [AUT-03](PRD.md#aut-03) e [BIB-01](PRD.md#bib-01). |

## Etapa aprovada pelo CEO no chat · PRE-01 → P0

Iago aprova explicitamente no chat; Steve cita a mensagem no PR e, cumpridos os
portões da [decisão 22](decisoes/22-mandato-cto.md), faz o merge que inicia a etapa.
Steve da Engenharia conduz a execução **até M1**, entrega o pacote e aguarda o
resultado do teste do CEO antes de avançar. Corrige falhas no mesmo escopo e
repete a prova. A validação é do resultado, não um novo pedido de permissão.

**Recorte:** só a organização Doers na Hostinger, Snoop e Steve do app já existentes,
seus estados e os serviços necessários à prova. Inclui correções de segurança e
compatibilidade para essa rota, recuperação isolada do Steve do app (Snoop só
inventariado por leitura, sem cópia nem restauração), deployer e monitor restritos
à Doers. Sem recriar perfis, migrar Hermes (#96), alterar WhatsApp, disparar
mensagens externas, mudar o PRD, iniciar piloto ou publicar em clientes. Fazenda
suspensa; Jota, Steve do Gustavo, Econtabi e Tobi de produção da TDE intocados.
Dependência compartilhada sem isolamento comprovado bloqueia a ação.

**Estimativa em dias úteis após o merge:** M1 em 2–4 dias; M2 em mais 3–5 dias
após validar M1. Pressupõe acesso restrito existente, chave recuperável, destino
com espaço e compatibilidade demonstrável. Não inclui espera por decisão do CEO.
Se um portão atrasar, registrar causa e nova previsão no ponto semanal, sem cortar provas.

### M1 · Recuperar a cópia externa e confirmar continuidade (PRE-01, CTX-01)

1. Antes de operar, conferir release, identidade e reversão conforme os portões
   abaixo. Para a primeira captura, usar apenas leitura das origens e destinos novos
   privados. Nada de modificar dados ou serviços para conseguir o primeiro backup.
   Se isso exigir mudança em estado existente sem cobertura já testada, parar.
   **Escopo de recuperação (decisão do CEO, 2026-12-21):** a garantia de recuperação
   do M1 cobre o Steve do app e os dados Doers de controle, Office e provedor. O
   Snoop não tem contexto a preservar e sai da exigência de backup e restauração.
   Ele continua existindo, sem exclusão nem recriação, porque é o segundo agente
   da prova P0 do M2; nenhuma operação pode apagá-lo ou alterá-lo como efeito colateral.
2. Fixar empresa, vínculo e perfil no catálogo. Inventariar raiz sem outros perfis
   e apenas dados Doers de controle, Office e provedor. Registrar do Snoop, só por
   leitura e antes e depois de cada janela, perfil, vínculo, modelo, contagem de
   arquivos e data da última alteração, para comprovar
   que segue separado da raiz e intacto, sem copiá-lo. Confirmar
   cobertura e recuperação do Supabase separadamente; não copiar bases de clientes.
   Conferir escritores, estabilidade e consistência entre bancos; se não houver
   ponto comum verificável, não aceitar capturas individuais. Classificar links
   externos um a um. Medir entradas, nomes, metadados, maior arquivo, espaço de
   extração integral e reserva. Não ignorar dados nem remover limites para caber.
3. Repetir na release o ciclo cifrado fictício com `age` e `rclone`, dois perfis e
   um excluído. Exigir falha de envio sem recibo de sucesso e recuperação sem as
   origens. Confirmar proprietário e pasta exata no Drive pessoal já acordado,
   escopo por arquivo, espaço e download da sonda. Não confundir pasta de teste
   com destino definitivo. Provar a segunda cópia protegida da chave fora do Mac,
   Drive e VPS com uma sonda, sem expor a chave nem usar a original.
4. Verificar a cópia local, fixar manifesto e hashes e reconferir os mesmos bytes
   na transferência. Usar SSH restrito e cifra em fluxo antes do Drive, sem OAuth
   pessoal na VPS nem arquivo aberto no trânsito. Conferir recibo, tamanho e hash
   do objeto baixado de novo, sem depender da cópia local. Recusar mudança da origem.
5. Verificar o fluxo até o fim com política independente de bancos. **Restaurar
   integralmente** do objeto externo em volume privado cifrado, fora da sincronização
   e da produção, sem ativar agentes, canais ou rotinas. Comparar inventário, links,
   permissões necessárias, integridade e registros de referência por perfil com a
   captura; conferir ausência de terceiros. Só registrar agregados. Verificação
   progressiva, arquivo no Drive ou banco íntegro sozinho não encerram M1.

**Teste de Iago no app atual:** abrir a Doers, localizar o Steve do app e o Snoop no
escritório, abrir uma conversa anterior do Steve do app e conferir aparência,
histórico, rotinas e conexões conhecidas, sem salvar nem enviar. Esperado: mesmo
agente e estado, sem perda ou troca de perfil; Snoop ainda presente. A Engenharia
compara antes/depois também memória, Skills, processos, permissões e atividade 3D.
Esse teste confirma continuidade; a prova de recuperação é o relatório da
restauração isolada, não uma restauração sobre o app.

### M2 · Publicar na Doers e provar modelos distintos (IA-01–03, AUT-01, HER-02)

**Primeira entrega de infraestrutura:** instalar e testar deployer e monitor só
para a Doers, após M1. Validar identidade, alerta interno, falha de saúde e retorno
com versão comprovada. Se o legado sem protocolo impedir a primeira troca automática,
manter automação desativada, ensaiar a transição manual da [#107](https://github.com/iagocfernandes/doers-platform/issues/107)
e validar a automação na base compatível antes de declarar a infraestrutura pronta.
Não simular protocolo nem habilitar atualização de clientes. Antes da publicação,
provar com perfis fictícios isolamento, recusa após revogação e retomada sem duplicação.

**Teste de Iago no painel publicado:** seguir o [roteiro P0](PRD.md#81-p0--snoop-e-steve-do-app).
Antes de alterar, registrar em local privado o provedor, modelo padrão e revisão de
cada perfil. Mudar Snoop, salvar, recarregar e reler ambos. Repetir com
Steve do app, terminando com modelos distintos já permitidos. A cada vez, só o alvo
muda. Abrir conversa nova com cada um, sem selecionar modelo na conversa, e pedir uma
resposta interna simples. Conferir no app o provedor e modelo efetivos da execução
concluída daquele perfil e turno contra o padrão salvo na ocasião. Sem prova, resultado
pendente; divergência, substituição silenciosa, efeito cruzado ou perda de estado
reprovam. Não vale autodeclaração do agente. P0 não encerra Fundação nem piloto.

Após a prova ou interrupção, preservar a evidência por turno e restaurar os padrões
iniciais pelo app, um perfil por vez. Conferir a última revisão gravada pelo teste
antes de cada escrita e reler ambos após cada retorno. Em conflito, não sobrescrever
mudanças concorrentes: suspender, reconciliar e comprovar a volta antes de encerrar.

### Portões e resposta a falhas

- **Cada PR de execução:** pedido, IDs do PRD, escopo acordado, implementado versus
  comprovado, aprovação independente por agente não autor e CI verde no SHA exato.
  Steve não revisa código próprio. Revalidar se mudar base ou conteúdo. Para servidor,
  exigir release da `main` com CI verde, SHA e digest conferidos, identidade restrita
  existente, nunca conta pessoal. Sem credencial adequada, não operar.
- **Antes de cada mudança**, exigir backup recente com restauração testada de todo
  estado afetado. Confrontar com o estado atual; renovar e testar se houver lacuna.
  Registrar versões reais, imagem, serviços, configuração e caminho de retorno.
  Escrever, revisar e, se novo, ensaiar o procedimento com falha injetada e volta
  antes da troca. Resolver divergências do marco 3; o ensaio local não identifica a VPS.
  Antes da primeira troca, provar a volta manual em cópia isolada na VPS, com as
  versões efetivamente instaladas e a candidata, sem tráfego ou dados de clientes.
  Conferir identidade, saúde e atendimento após a volta. Sem prova, não publicar.
- **Troca e volta:** bloquear novas admissões no recorte, drenar e reconferir runs,
  agendamentos e entregas. Uma consulta de fila vazia não basta. Sem barreira ou com
  risco, adiar. Trocar painel, brokers e ponte Office como conjunto coerente, sem
  reiniciar o gateway. Conferir identidade, saúde, protocolo, perfis, filas e uma
  resposta interna sem duplicação em acesso controlado antes de reabrir.
- **Falhou:** Steve mantém o isolamento, preserva trabalho admitido e, assim que
  seguro, repõe manualmente a imagem, caminhos e configuração anteriores do conjunto
  enquanto não houver retorno automático testado. Conferir saúde, estado e atendimento
  na versão anterior antes de reabrir. Nunca sobrescrever dados ou reenviar pedidos
  de resultado incerto. Se a volta falhar, manter isolado e tratar como incidente.
  Registrar cada publicação e reversão no plano ou documento operacional: SHA, hora,
  resultado e verificações pós-troca. Nenhum cliente entra nesta etapa.

**Prestação de contas:** pacote por marco com versão, ambiente, passos, esperado,
provas e lacunas sem conteúdo privado. Semanalmente em Pontos de controle: `main`,
publicações, incidentes, reversões e próximos passos. Steve resolve impedimentos
técnicos sem dispensar portões. Ao CEO cabem mudanças de plano, ordem, escopo, PRD
ou prioridade, ações destrutivas, cliente fora do plano, mensagens externas, novos
gastos ou compromissos e criação ou ampliação de credenciais e permissões. Exemplos:
falta de identidade restrita ou de volume isolado que exija contratação. Em suspeita
de vazamento, conter e avisar imediatamente. Aviso imediato também em incidente,
reversão em cliente ou bloqueio que exija decisão reservada. “Pausa o mandato”
restabelece autorização por merge e por janela.

## Publicação e limites

- O PR #96 (8b, Steve do app) segue separado. **D1–D5 já foram respondidas**
  no #96; menções a decisões pendentes no [histórico](historico/plano-operacional-20261217.md) são históricas. O item 19 é dele.
- **Dois clientes já usam a plataforma (26/12/2026).** Cada organização tem o próprio contêiner e os próprios dados: nenhuma
  publicação da Doers os para, recria ou atualiza. O Supabase e o servidor são os mesmos para todos, então toda mudança neles diz
  antes qual é o efeito nas outras organizações.
- Gustavo não é piloto empresarial. Fazenda permanece suspensa: não pedir coleta,
  executar comandos antigos ou retomar a frente. Econtabi permanece intocada.
  Adiar módulos setoriais não libera publicação: manter o bloqueio do marco 3
  enquanto houver divergência não resolvida com o que está em uso. Se não for
  possível preservar os serviços existentes, não publicar.
- Exigir backup com restauração testada, reversão revisada, identidade restrita,
  painel e serviços compatíveis, verificações nativas aplicáveis, ausência de
  execuções ou entregas em risco e validação pós-troca. CI e release não são deploy.
  [Procedimento e limites](../ARQUITETURA.md#ci-e-publicação).
- PR para `main` com pedido, critérios, exclusões e evidências. Revisão
  independente e CI verde. Merge, janela de servidor, migração aditiva e
  publicação seguem o [mandato de CTO](decisoes/22-mandato-cto.md): o Steve
  executa dentro da etapa acordada, cumprindo os portões. Migração destrutiva,
  contratação e envio real continuam com o titular.
- Registrar semanalmente o avanço. Cada saída obrigatória do app vira issue
  `uso-interno` com `[alta]` ou `[baixa]`, conforme [fluxo](../CONTRIBUTING.md).

## Histórico

O plano anterior de 17/12/2026 (organizações, marcos, pendências e pontos de
controle daquela data) está em
[historico/plano-operacional-20261217.md](historico/plano-operacional-20261217.md).
É registro, não fila de execução. Onde este plano cita o marco 3, a definição
está lá.

## Pontos de controle

Um por semana, registrado aqui. Os anteriores estão no
[histórico](historico/plano-operacional-20261217.md#pontos-de-controle).
