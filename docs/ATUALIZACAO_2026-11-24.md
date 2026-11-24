# WebSecAI — atualização de estados, interface e relatórios

Data: 24/11/2026 · Europe/Lisbon. Entrega local para integração pelo Tiago. Este documento é a entrada atual; os guias de outubro e a integração de 17/11 são contexto histórico, não patches a reaplicar.

## Objetivo, base e limites do trabalho

Melhorar o percurso investigação → evidências → interpretação → PDF para o grupo de três utilizadores. Base pública: `codex/integracao-securitylab-20261117`, commit `213a4a182ddf5057e2ff6a261b0f6bdca27457d7`. Desenvolvimento em `codex/ux-relatorios-20261124`.

O `main` observado contém documentação académica; não é a base da aplicação. O ramo `codex/recuperacao-quotas-schema05-20261119` não regista o router Lab e não equivale ao ramo completo. A revisão online confirmou funcionalidades, mas não o SHA exato dos serviços publicados.

Sem migrações novas, alterações a dependências, resets de contadores, mudanças em limites reais, chaves, contas remotas, push ou publicação. Autenticação e propriedade dos registos mantêm-se no servidor. Os testes usam bases isoladas, nunca o Neon de produção.

## O que mudou e porquê

| Área | Resultado |
| --- | --- |
| Fontes | Separa configuração presente, prontidão atual e resultado de uma consulta anterior. Corrige o contador de fontes configuradas quando a janela de aceitação está bloqueada. |
| Bloqueios | Respostas aditivas `availability_state` e `blocks` com código, mensagem e renovação quando conhecida. Distingue módulo desativado, falta de acesso, limite interno, aceitação, janela de trabalho e fornecedor. |
| Novas tentativas | Botões explicam bloqueios conhecidos; atualização de disponibilidade não contacta fornecedores. O servidor recusa retries/perguntas bloqueados antes de alterar o dossiê ou colocar trabalho em fila. As reservas atómicas existentes continuam a proteger a execução e a concorrência. |
| Limites | Uma janela com saldo deixa de ser apresentada como uma chamada utilizável quando existe outro bloqueio. Limite zero significa desativação, não uma quota que ficará ativa ao renovar. |
| PDF | Capa separa referências do dossiê de KEV global, início/fim da recolha e data de exportação. Mostra o motivo IA registado, sem presumir falta de chave. Melhora a paginação; conserva referências, anexo, cronologia e mapa vetorial. |
| Telemóvel | Menu expansível, ligações de 14 px e alvos de pelo menos 44 px; fecha na navegação e devolve o foco ao menu com Escape. Lista de evidências visível por predefinição no mapa; desenho opcional em ecrãs pequenos. |
| Área técnica | Explica que scans autónomos e verificações de dossiês têm históricos distintos. Média sem scans passa a “Sem dados”. Não funde nem reescreve históricos. |
| Lab | Aviso de desativação compreensível para utilizadores, sem instruções de infraestrutura no fluxo normal. O código/runner anterior mantém-se. |
| Demonstração | Criação de um dossiê fictício atual, sem LLM. Demos não herdam avisos de quotas reais. Preview local isolada e dois PDFs fictícios reproduzíveis. |

`provider_availability` é acrescentado ao detalhe, não é guardado no contexto da síntese e não altera o seu hash. Os motivos históricos da execução continuam em `runs`; o estado atual é apresentado como “Agora”. O PDF usa o snapshot histórico e nunca faz pesquisas ou pede IA. Uma leitura do painel não é uma reserva nem uma garantia de saldo externo futuro.

## Verificação realizada

- Suite final completa SQLite: **223 aprovados, 1 ignorado**, em 206,98 segundos. O teste ignorado exige PostgreSQL real; não equivale a validação Neon. A suite final já inclui os ajustes de paginação, demonstração, preflight de retries e perguntas IA.
- `next build` aprovado; `build:cloudflare` aprovado, incluindo nova compilação Next e geração local de `.open-next/worker.js`. É prova de build, não de publicação nem aceitação no runtime Cloudflare.
- Browser local ligado ao backend e SQLite fictícia: login, listagem, criação de demo atual, síntese por regras atual, bloqueios de três fontes, mapa/seleção, navegação móvel, Limites, histórico vazio e Lab desativado. Viewport 390×844: largura útil e scroll global 375 px, sem transbordo da página; links do menu com 45 px. Escape fecha o menu e devolve o foco ao botão. A reposição do viewport foi confirmada na primeira passagem; a tentativa final de download bloqueou na ferramenta e não confirmou a reposição final nem o evento de download. Não foi repetida. A exportação HTTP/PDF foi validada pelos testes. A revisão visual não constitui uma auditoria WCAG completa nem um teste num aparelho físico.
- PDFs fictícios finais: 9 páginas com síntese por regras e 7 sem síntese; todas renderizadas e inspecionadas. São cenários distintos do relatório online de 13 páginas, não uma comparação direta de contagem. Sem páginas quase vazias nos exemplos finais. Resultados extensos podem naturalmente ocupar mais páginas.
- Rejeição de pedidos bloqueados sem mudar fontes/estado/evidências/relatórios ou contadores; acesso de outro utilizador continua a devolver 404. Sem novas chamadas reais TI/IA, scans de alvos ou motores Semgrep/OSV nesta atualização.

Houve uma primeira execução de testes com 17 erros de preparação porque a pasta temporária não existia; foi criada uma pasta curta própria e a suite completa passou. A primeira tentativa de build OpenNext foi limitada pelo sandbox; a repetição com permissão de build local passou. Não foram alteradas dependências para contornar avisos. Permanecem avisos de depreciação Starlette/httpx e adaptador datetime SQLite.

## Como reproduzir localmente

No backend, criar um ambiente Python com as dependências fixadas e as dependências de testes existentes. Em Windows, usar um caminho temporário curto cujo pai já exista:

```powershell
New-Item -ItemType Directory -Path .cache -Force | Out-Null
python -m pytest -q --tb=short --basetemp .cache/pytest-ux-novo
python evaluations/export_pdf_fixtures.py --output .cache/pdf-preview
python scripts/preview_offline.py --port 8003 --frontend-port 3003
```

Escolher uma pasta `--basetemp` nova; pytest gere esse diretório. Se o caminho do checkout for muito longo no Windows, escolher uma pasta curta no workspace. Não usar dados reais. `TEST_DATABASE_URL` só aceita PostgreSQL de teste local com nome `websecai_test_*`.

O preview liga apenas a `127.0.0.1`, cria `.cache/preview-ux/fictional.db` e uma conta fictícia `demo_local`; o login gerado fica em `.cache/preview-ux/login.json`, privado e excluído da entrega. Não lê a base de produção. Bloqueia os clientes HTTP externos e ações de consulta reais. Tem um dossiê demo e um teste fictício com bloqueios. O acesso é regenerado ao reiniciar. Não executar este script em produção.

No frontend:

```powershell
npm ci --ignore-scripts --no-audit --no-fund
$env:NEXT_PUBLIC_API_BASE_URL='http://127.0.0.1:8003'
$env:NEXT_TELEMETRY_DISABLED='1'
npm run build
node node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 3003
```

Build local do adaptador: definir também `WEBSECAI_LOCAL_PREVIEW=1` e executar `npm run build:cloudflare`. Para publicar, o Tiago tem de reconstruir com a URL HTTPS pública da API e sem esta opção de preview. Não distribuir nem publicar o bundle local, que aponta para localhost.

## O que falta com o Tiago

1. Confirmar SHAs e serviços exatos: frontend Cloudflare, backend Render e base/branch Neon. Integrar apenas a diferença desta entrega sobre a base atual, preservando alterações posteriores do grupo.
2. Confirmar privadamente a substituição da credencial Neon anteriormente sinalizada e as ligações nos serviços, sem copiar credenciais para chats/documentos. O estado dessa substituição não foi confirmado aqui.
3. Rever plano gratuito/PAYG e definir uma **nova fase limitada de aceitação**. A janela `20261024` estava 2/2 para URLhaus, Tavily e Groq na revisão de 24/11. Não renova automaticamente. Aumentar `AI_DAILY_LIMIT` ou conceder +1 não a desbloqueia; não apagar os contadores históricos.
4. Definir os IDs imutáveis de administradores em `QUOTA_ADMIN_USER_IDS`, verificar permissões e decidir sobre `PROVIDER_USAGE_SYNC_ENABLED`. Metadados Tavily fazem pedidos próprios e requerem âmbito/orçamento separado. Não ativar integrações opcionais em lote; validar condições e acesso gratuito de cada uma.
5. Confirmar schema 05 e router Lab no backend completo. Não é necessária migração nova desta atualização. Rever ficheiros/limites/consentimentos e só depois ativar `SECURITY_LAB_ENABLED` no ambiente certo.
6. Preparar runner/CI para Semgrep, OSV e Gitleaks quando aplicável: usar fixtures vulnerável/corrigida, sem executar o código analisado. Importações de resultados de teste e a execução de um motor real são provas diferentes. Ver `tools/security_lab/README.md` e o guia de integração de 17/11.
7. Confirmar três contas, isolamento de dossiês/Lab/PDF e recuperação de acesso; publicar versões compatíveis e aceitar o percurso online em desktop/telemóvel. Antes de IA/TI/scans reais acordar alvo/ficheiros autorizados, operações, chamadas/tokens máximos, custo zero e paragem em bloqueios. A aprovação antiga já foi consumida.

As quotas externas mostradas são observações com data, não contabilidade garantida; outras aplicações podem gastar a mesma conta. Render/Neon/Cloudflare ainda não têm métricas de consumo ligadas ao site. O responsável deve acompanhar os respetivos painéis e planos. O site não consegue impor todas as quotas de infraestrutura.

## Ideias conservadas para depois

- Revisão do design mais ampla e visualizações mais ricas, depois de aceitar os fluxos integrados.
- Verificação de passwords próprias/exposição com privacidade e condições do fornecedor avaliadas; não recolher passwords de terceiros nem texto de leaks.
- Pentest ativo/DAST apenas numa fase separada, com prova de controlo do alvo, âmbito autorizado e execução isolada. A checkbox de autorização por si só não prova propriedade. O Security Lab atual analisa código e resultados estáticos; não é um agente autónomo que explora websites.
- Monitorização periódica, comparação de investigações e alertas só depois de definir orçamento partilhado, periodicidade e retenção.

## Critérios de entrega online

- [ ] Revisões e base confirmadas; dados/contadores preservados; recuperação preparada.
- [ ] UI distingue configuração, bloqueio e resultado observado.
- [ ] Plano gratuito e nova fase de testes aprovada, sem ultrapassar os bloqueios.
- [ ] Um percurso real autorizado TI → síntese com referências → PDF aceite e claramente distinguido da demo.
- [ ] Lab: revisão de código → motor/importação → histórico → revisão humana → PDF; modelo real aceite separadamente, se autorizado.
- [ ] Três contas isoladas e desktop/mobile verificados depois da publicação.

Assinalar estes itens apenas com evidência do ambiente online. A presente entrega conclui o trabalho local, não estes passos operacionais.
