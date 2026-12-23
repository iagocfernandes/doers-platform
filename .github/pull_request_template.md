## Pedido (brief)

<!-- Qual foi o pedido, qual recorte entra e o que fica de fora? -->

## Requisitos e aceite

- IDs do PRD ou justificativa de não aplicação:
- Resultado observável e limite que deve ser preservado:

<!-- Se houver cartão no Kanban, informe a referência. Se resolver uma issue, use Closes #<número>. -->

## O que muda

<!-- Uma ou duas frases sobre o resultado para quem usa o painel ou opera a plataforma. -->

## Como testar

1.

## Comprovado

<!-- O que foi testado de verdade e onde: testes locais, CI, navegador, servidor de homologação. -->

## Não comprovado

<!-- O que ainda não foi exercitado, por exemplo: conta real, servidor, canal de cliente. -->

## Checklist

- [ ] Branch criado a partir da `main` atualizada
- [ ] `npm run check`, `npm run check:office3d`, `node scripts/check-agent-context.mjs`, Ruff, testes DOM e Python verificados; exceções registradas
- [ ] Não altera o código do Hermes; mecanismo próprio ou restrição ao agente tem motivo descrito ([decisão 23](../docs/decisoes/23-aproveitar-o-hermes.md))
- [ ] Nenhuma credencial, `.env`, banco ou mídia no diff
- [ ] PRD, plano e decisões atualizados conforme o que mudou

**Antes do merge:** revisão independente de quem não escreveu o PR, CI verde e escopo dentro da etapa acordada no plano ([mandato de CTO](../docs/decisoes/22-mandato-cto.md)). Deploy e servidor têm portões próprios no mesmo mandato.
