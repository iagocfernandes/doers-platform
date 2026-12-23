# Como trabalhamos

Fluxo do time para levar uma ideia do planejamento à entrega pelo GitHub. Vale para pessoas e para agentes de IA (Claude e Codex).

## A regra de base

**A `main` está sempre pronta para publicar. Nada entra nela sem revisão independente de quem não escreveu o PR**, seja pessoa ou agente. Cada tarefa é feita num branch próprio e chega à `main` por um pull request (PR) aprovado. Nunca se mescla um PR em outro branch que não seja a `main`.

## Do requisito à evidência

O [PRD](docs/PRD.md) é a fonte única dos requisitos de produto. O [plano](docs/PLANO.md) registra a ordem, a situação e os critérios para avançar de etapa. A [arquitetura](ARQUITETURA.md) explica como o sistema funciona e as [decisões](docs/decisoes/) registram os motivos.

- **Mudou o resultado esperado ou o limite de uma ação?** Proponha a alteração no PRD por PR e destaque a decisão para revisão de produto. Mantenha o ID e o link ao mudar a prioridade. Dê um ID novo a um requisito novo; não reutilize um ID retirado. Atualize o plano se a sequência ou o estado mudar.
- **Vai executar?** No Kanban do Hermes e no PR, cite os IDs e o recorte verificável. Se não houver requisito aplicável, explique por quê. Não duplique o backlog em issues. Ao relatar uma falha, cite o ID se souber; o relato não depende disso.
- **Vai revisar?** Confronte a evidência com o requisito. Exemplo: para [IA-02](docs/PRD.md#ia-02), reler a escolha salva não prova qual modelo respondeu. Registre o ambiente, o que foi observado e o que ainda falta conferir, sem incluir a conversa privada.

## O caminho de uma tarefa

```
Requisito → Plano → Tarefa → Branch → PR → Revisão → Merge na main → Release → Validação
```

1. **Planejar.** Consulte as etapas vigentes de [docs/PLANO.md](docs/PLANO.md), não os marcos históricos. Cada etapa vira um ou mais PRs. O pedido, o critério de pronto e o que fica de fora vão na descrição do PR. Uma tarefa que leva mais de 2 a 3 dias de trabalho é dividida em partes menores.
2. **Issues só para falhas.** Abra issue para um bug reportado ou, durante o uso interno, sempre que alguém precisar sair do app para fazer algo (terminal, SSH, arquivo editado à mão). Essas levam o rótulo `uso-interno` e `[alta]` ou `[baixa]` no título.
3. **Desenvolver.** Crie o branch a partir da `main` atualizada, com o nome `<pessoa>/<resumo>`, por exemplo `iago/rotina-no-canal`. Agentes usam `claude/…` ou `codex/…`. Faça commits pequenos, com mensagens que digam o que mudou.
4. **Conferir no computador e abrir o PR pronto.** Rode as verificações locais antes e junte as correções em um envio só: cada envio roda o CI de novo, por cerca de 6 minutos. Com o repositório privado, isso sai dos 2.000 minutos gratuitos do mês; público, não tem limite. Preencha o modelo: o que muda, como testar, o que foi comprovado e o que não foi. Se o PR resolve uma issue, escreva `Closes #120` para ela fechar sozinha no merge. O CI roda em todo PR que muda algo além de `docs/` e dos `.md` da raiz; PR só de documentação não espera CI.
5. **Revisar.** Alguém que não escreveu o PR revisa: comenta, pede ajustes ou aprova. Com revisão independente aprovada, CI verde (quando o PR roda CI) e escopo dentro da etapa acordada, o Steve faz o merge com **Squash and merge**, conforme o [mandato de CTO](docs/decisoes/22-mandato-cto.md).
6. **Entregar.** O merge na `main` gera uma release identificada pelo commit. A publicação, quando os portões do mandato forem cumpridos, vai primeiro para a organização Doers, que é a homologação, e só depois para os clientes. Atualize o estado da etapa no `docs/PLANO.md` conforme a evidência obtida.

## Trabalho feito por IA

- Claude e Codex trabalham sempre num branch próprio e abrem PR para a `main`, como qualquer pessoa.
- Todo trabalho de agente entra por PR, e o pedido (o brief) vai na descrição do PR. O PR é o registro de quem pediu o quê e do que mudou. Os lotes antigos do Codex estão em [docs/historico/tasks-codex/](docs/historico/tasks-codex/README.md); o script que os rodava saiu da `main` em 16/12/2026 (tag `congelado-2026-12`).
- Um PR feito por IA é revisado por outro agente ou pessoa que não o escreveu. O relatório do autor não substitui a revisão.

## Regras que valem sempre

- Credenciais, `.env`, bindings privados, bancos e mídias não entram no Git.
- CI aprovado não é publicação. O deploy segue o procedimento de [ARQUITETURA.md](ARQUITETURA.md#ci-e-publicação).
- Na descrição do PR, separe o que foi **implementado** do que foi **comprovado** (testado de verdade, em qual ambiente).
- Mudanças que tocam produção (servidor, Supabase hospedado, canais de clientes) seguem os portões do [mandato de CTO](docs/decisoes/22-mandato-cto.md). O que o mandato reserva ao titular continua exigindo aprovação explícita dele.

## Cadência e autorizações

- **Plano:** o titular e o Steve acordam cada etapa, com escopo e milestones, num PR que atualiza o `docs/PLANO.md`. O titular aprova o plano no chat com o Steve; com essa aprovação explícita, o Steve faz o merge do PR do plano e registra a aprovação no PR.
- **Cadência:** um ponto de controle por semana, registrado no `docs/PLANO.md` pelo Steve. Ao fim de cada milestone, o titular valida pelo pacote de testes que o Steve entrega.
- **Merge e publicação:** o Steve decide e executa dentro do plano, cumprindo os portões do [mandato de CTO](docs/decisoes/22-mandato-cto.md). O titular pode suspender o mandato a qualquer momento; valem então a autorização por merge e por janela.

## Ainda em aberto

1. **Divisão:** cada pessoa fica com uma área (por exemplo, painel e backend) ou é dona de funcionalidades inteiras? Decide-se quando o resto do time entrar no uso interno.
2. **Proteção da `main`:** no plano gratuito, o GitHub não permite exigir revisão e CI verde em repositório privado. Por enquanto a regra é um combinado. Para o GitHub impor a regra, é preciso o plano Team ou Pro.
