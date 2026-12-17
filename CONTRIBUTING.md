# Como trabalhamos

Fluxo do time para levar uma ideia do planejamento à entrega pelo GitHub. Vale para pessoas e para agentes de IA (Claude e Codex).

## A regra de base

**A `main` está sempre pronta para publicar. Nada entra nela sem revisão de outra pessoa.** Cada tarefa é feita num branch próprio e chega à `main` por um pull request (PR) aprovado. Nunca se mescla um PR em outro branch que não seja a `main`.

## O caminho de uma tarefa

```
Ideia → Plano → Branch → Pull Request → Revisão → Merge na main → Release → Validação
```

1. **Planejar.** O que vem a seguir está em [docs/PLANO.md](docs/PLANO.md), em marcos. Cada marco vira um PR, ou mais de um se for grande. O pedido, o critério de pronto e o que fica de fora vão na descrição do PR. Uma tarefa que leva mais de 2 a 3 dias de trabalho é dividida em partes menores.
2. **Issues só para falhas.** Abra issue para um bug reportado ou, durante o uso interno, sempre que alguém precisar sair do app para fazer algo (terminal, SSH, arquivo editado à mão). Essas levam o rótulo `uso-interno` e `[alta]` ou `[baixa]` no título.
3. **Desenvolver.** Crie o branch a partir da `main` atualizada, com o nome `<pessoa>/<resumo>`, por exemplo `iago/rotina-no-canal`. Agentes usam `claude/…` ou `codex/…`. Faça commits pequenos, com mensagens que digam o que mudou.
4. **Abrir o PR cedo.** Pode ser em rascunho. Preencha o modelo: o que muda, como testar, o que foi comprovado e o que não foi. Se o PR resolve uma issue, escreva `Closes #120` para ela fechar sozinha no merge. O CI roda em todo PR.
5. **Revisar.** Outra pessoa revisa: comenta, pede ajustes ou aprova. Com a aprovação e o CI verde, quem abriu o PR faz o merge, usando **Squash and merge**.
6. **Entregar.** O merge na `main` gera uma release identificada pelo commit. Ela vai primeiro para a organização Doers, que é a homologação, e só depois para os clientes. O marco muda de estado no `docs/PLANO.md` depois da validação.

## Trabalho feito por IA

- Claude e Codex trabalham sempre num branch próprio e abrem PR para a `main`, como qualquer pessoa.
- Todo trabalho de agente entra por PR, e o pedido (o brief) vai na descrição do PR. O PR é o registro de quem pediu o quê e do que mudou. Os lotes antigos do Codex estão em [docs/historico/tasks-codex/](docs/historico/tasks-codex/README.md); o script que os rodava saiu da `main` em 16/12/2026 (tag `congelado-2026-12`).
- Um PR feito por IA é revisado por uma pessoa do time antes do merge. O relatório do agente não substitui a revisão.

## Regras que valem sempre

- Credenciais, `.env`, bindings privados, bancos e mídias não entram no Git.
- CI aprovado não é publicação. O deploy segue o procedimento de [ARQUITETURA.md](ARQUITETURA.md#ci-e-publicação).
- Na descrição do PR, separe o que foi **implementado** do que foi **comprovado** (testado de verdade, em qual ambiente).
- Mudanças que tocam produção (servidor, Supabase hospedado, canais de clientes) precisam de aprovação explícita do responsável antes de executar.

## Decidido em 17/12/2026

- **Cadência:** um ponto de controle por semana, registrado no `docs/PLANO.md`.
- **Publicação:** o titular autoriza. Cada publicação e cada mudança no servidor precisa do OK dele, uma vez por janela. Consultas só de leitura não precisam.
- **IA:** o titular revisa os PRs feitos por Claude e Codex, ou autoriza o merge quando o CI passar.

## Ainda em aberto

1. **Divisão:** cada pessoa fica com uma área (por exemplo, painel e backend) ou é dona de funcionalidades inteiras? Decide-se quando o resto do time entrar no uso interno.
2. **Proteção da `main`:** no plano gratuito, o GitHub não permite exigir revisão e CI verde em repositório privado. Por enquanto a regra é um combinado. Para o GitHub impor a regra, é preciso o plano Team ou Pro.
