# Aprovação da atualização automática sem painel

A implementação de produto está em `07e379468f81a043bcc4d8f4cfe865878e8d2547`. O delta de runtime é somente `dist/office-time-controls.js`: deixa de criar DOM e de ler/gravar preferências; preserva a assinatura de montagem e usa sempre o relógio de Brasília.

O publicador instalado foi deliberadamente limitado ao payload anterior. Não pode ser reutilizado para autorizar bytes novos sem ação administrativa. `publish-office-auto-only.py` é essa aprovação específica, não uma liberação root geral:

- Confere o checksum do worker anterior e gera seu sucessor mudando somente nove constantes de release/payload, sem alterar a lógica de publicação já testada.
- O novo worker aceita somente um arquivo público fixo e rollback para a imagem anterior. Todos os sete assets da base e os 62 arquivos Python são fixados na verificação inicial.
- O administrador executa o script com verificação de integridade e os mesmos bytes em memória. O script obtém o lock, recusa worker ocupado/pedidos pendentes e pausa somente a unit path do publicador, nunca agentes/gateway.
- Código e backup de compose anteriores são preservados em diretório root-only. A nova autorização é root-owned; o modelo continua sem root, sudo ou Docker geral.
- Aplica a atualização usando o worker: imagem derivada local, somente COPY do arquivo aprovado, healthcheck, hash HTTPS público e controle de continuidade dos serviços protegidos.
- A saída `AUTOMATIC_PUBLISHED` requer sucesso real. Reexecução só confirma idempotentemente um estado já publicado; estado falho/ambíguo exige inspeção, não retry cego.

`install-panel-publisher.py` é também o snapshot-fonte da autorização anterior usado nos testes, não um instalador para sobrescrever a autorização existente. Ele recusa reinstalação automática.

Testes sem produção:

```
python3 -m unittest discover -s deploy/restricted-panel -p 'test_*.py' -v
```

Os testes usam filesystem temporário e comandos simulados; não são evidência de deploy real. O browser de fixture separado comprovou ausência do painel, horários manuais antigos ignorados, mudança real dos uniforms de luz por horário, desktop/mobile e UTC/Tokyo. Verificação final de publicação exige reler status, release e arquivo público depois da ação do administrador.
