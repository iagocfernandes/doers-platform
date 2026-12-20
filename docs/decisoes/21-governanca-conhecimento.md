# 21 · Conhecimento empresarial e supervisão humana

19/12/2026 · Complementa a [decisão 20](20-nucleo-modular.md). Muda a sequência proposta para o núcleo, não as salvaguardas operacionais. Ver [ordem e estado](../PLANO.md) e [GOV-01](../PRD.md#gov-01).

## Por que antecipar o ensino

Um agente existente já permite testar se outra pessoa consegue repetir um trabalho aprendido. Criar muitos agentes antes desse teste mede cadastro, não transferência de conhecimento. Antecipamos uma consulta externa, não o catálogo inteiro. Antes de automatizar, uma pessoa precisa conferir o resultado e corrigir a próxima entrega. A implantação continua assistida. A escolha do processo e da ferramenta real de cada piloto permanece aberta.

## O que a Doers precisa garantir

- A organização mantém conhecimento institucional mesmo que mude o modelo, saia o colaborador ou mude o agente. Uma única regra oficial pode aparecer em várias visões. Replicá-la por agente como cópias editáveis criaria divergências e dificultaria revogação.
- Um perfil compartilhado não isola pessoas por si só. Não tratar `USER.md` como cofre individual. A restrição mais forte se aplica antes de recuperar ou enviar dados ao modelo e às ferramentas. Não basta ocultar a resposta na interface. Sem prova de isolamento, negar o caminho. Não se decide aqui uma tecnologia de armazenamento ou um contêiner por pessoa.
- Histórico de versões e recuperação operacional são coisas diferentes. Uma reversão não deve repor dados removidos, permissões antigas ou trabalhos já entregues. Reconciliar esses estados antes de reabrir uma operação restaurada. Definir retenção aplicável antes de guardar conteúdo versionado.
- Usar [memória](https://hermesagent.com/docs/user-guide/features/memory), [sessões](https://hermesagent.com/docs/user-guide/sessions), Skills e controles nativos quando comprovados. Registrar diferenças entre versão documentada, referência de teste e versão instalada. Não assumir suporte por existir uma opção no painel.

## Limites e reversão

Se a proveniência ou a autorização não forem confiáveis, retirar a operação afetada da automação. Voltar ao fluxo assistido somente após verificar acesso e reconciliar efeitos pendentes. Manter as demais operações isoladas. Não contratar provedor de memória ou de integrações nem migrar o Steve do app por causa desta decisão.
