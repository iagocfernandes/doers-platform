# Reação com emoji na ponte do WhatsApp do Steve

Ajuste antigo do Steve, que até 29/12/2026 só existia no servidor. Está aqui para poder ser conferido e reaplicado na troca de versão. **Só o Steve da Doers usa.** Pela [decisão 23](../../../docs/decisoes/23-aproveitar-o-hermes.md), ele não cresce: sai quando o Hermes tiver o recurso.

- `addressed_reactions.js`: arquivo novo, igual ao do servidor. Reage com 👀 quando alguém menciona ou responde ao Steve, só nos grupos listados em `whatsapp/addressed-reactions.json`, na casa do agente.
- `bridge.patch`: as mudanças em `scripts/whatsapp-bridge/bridge.js`. Liga a reação e corrige a fila de envio: sem ele, o limite de tempo de uma mensagem conta também a espera pelas anteriores.

O mesmo `bridge.patch` encaixa nas duas versões do Hermes. SHA-256 de `bridge.js` já ajustado:

| Hermes | SHA-256 |
| --- | --- |
| 0.23.1 | `9cf724d7898165d8471739b11d5ec4aee49716e459fa7c2ecf7e1be2cda7c80e` |
| 1.0.8 | `b4f0ae20b022a6a7fb563adc6a263d5be053c71cd7851237c71506661914488e` |

A prova é o `scripts/native-channels-smoke.py`, no fluxo "Hermes Compat".
