# Integração da entrega de 24/11 — 25/11/2026

A entrega original de Gonçalo (`5901d474996a30abda8e8480715d826f8ee428a9`)
foi importada por bundle sobre `213a4a182ddf5057e2ff6a261b0f6bdca27457d7`,
sem conflitos. Os 244 ficheiros coincidiram com o manifesto de fonte. O ramo
local de integração é `codex/integracao-ux-20261125`.

A suite SQLite original passou (223 casos e uma omissão PostgreSQL), assim
como Next/OpenNext e sete verificações de interface com dados fictícios,
incluindo download PDF e isolamento entre três contas sintéticas.

Uma execução adicional em PostgreSQL local revelou esgotamento do pool no
teste de duas novas tentativas simultâneas: cada pedido mantinha a sessão
autenticada, abria outra sessão para o painel e uma terceira para observações.
Com duas ligações base e duas de overflow, os leitores podiam ficar à espera
de ligações que os próprios pedidos retinham.

A correção reutiliza a sessão do pedido na consulta de disponibilidade e
observações, incluindo o painel, fontes, detalhe, retries e perguntas. As
chamadas independentes continuam a gerir a sua própria sessão. Não aumenta o
pool, quotas ou planos; não altera autorização, reservas atómicas, migrações
ou dependências. Um teste de regressão limita o pool a uma única ligação e
verifica leituras autenticadas, rejeição de retry sem acesso e isolamento.

Os resultados finais da revisão corrigida serão registados junto do checkout
em `../wsux25-entrega/RELATORIO_INTEGRACAO_2026-11-25.md` e respetivo JSON.
Resultados do commit original e da revisão corrigida são provas distintas.

Sem publicação, Neon de produção, novas chamadas TI/IA ou execução de motores
reais nesta operação. A aceitação online e a publicação dependem de aprovação
específica, confirmação dos serviços atuais e ausência de trabalhos ativos.
