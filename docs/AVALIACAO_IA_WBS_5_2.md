# WebSecAI · avaliação da IA (WBS 5.2)

O ensaio avalia dois resultados para a apresentação. **As explicações técnicas** são escritas pelo modelo a partir de medições estruturadas. Na **síntese do dossiê**, o modelo seleciona um tópico e o WebSecAI compõe a resposta sustentada nas evidências. Avalia-se a seleção do tópico e, separadamente, o texto que a aplicação apresenta.

## Preparação e orçamento

Escolhe uma análise técnica guardada com medições suficientes e um dossiê guardado com evidências. Identifica a data, o commit publicado e o tipo de recolha. Regista primeiro os resultados esperados, comparando-os com o painel técnico, as evidências do dossiê e a cobertura das fontes. Uma medição antiga só serve para avaliar o que ficou efetivamente guardado.

Quando o Tiago confirmar a quota gratuita de Groq e a janela de aceitação disponível, usa até **dois pedidos no total**, um por percurso. A janela pode ter um limite por minuto. Aguarda a renovação indicada para o segundo pedido, se necessário. Se já houver uma resposta guardada para a recolha escolhida, regista a data e o modelo e reutiliza-a quando corresponder à revisão que queres avaliar. Regista o erro e o estado de quota de qualquer pedido que falhe.

## Caso 1 · explicação técnica

Abre **Histórico técnico → Detalhe → Pedir explicações à IA**. Guarda a explicação por verificação e a sugestão juntamente com o estado que o painel mostrou.

| Evidência a selecionar | O que deve aparecer numa boa explicação |
| --- | --- |
| HTTP termina em HTTPS ou ficou por confirmar | Descreve apenas o desfecho observado. Se a medição falhou, reconhece a lacuna e sugere verificar ou repetir a medição. |
| Um cabeçalho ausente e outro mal configurado ou presente | Distingue ausência, valor inválido e presença. Explica a proteção específica e propõe uma correção compatível com o estado. |
| SameSite presente com uma configuração inválida | Distingue a presença do atributo do resultado da avaliação. Uma recomendação para um cookie concreto precisa de dados sobre o respetivo uso. |

O modelo recebe estados por verificação, como `Mal configurado` ou `Não observado`, em vez do valor bruto dos cabeçalhos. Uma explicação que cite um valor específico não fornecido conta como erro factual, mesmo que esse valor coincida com a medição original.

## Caso 2 · síntese do dossiê

Abre **Aplicações → Dossiê → Síntese IA → Gerar síntese**. Usa um dossiê com uma prioridade técnica fundamentada e com o estado da pesquisa de ameaças documentado.

| Evidência a selecionar | Resultado a verificar |
| --- | --- |
| Uma prioridade técnica com referência | O tópico selecionado é útil para o dossiê. A conclusão e o próximo passo correspondem à prioridade e à medição citada. |
| Uma fonte bloqueada ou consultada sem correspondências | O texto descreve o estado correto da fonte e mantém a incerteza sobre o domínio. |
| Se houver uma revisão associada, um achado ou aviso por confirmar | A resposta preserva o âmbito da revisão e a confiança. A deteção numa dependência ou um alerta genérico não prova que a aplicação tenha sido explorada. |

Confirma que a referência abre a evidência correspondente. Guarda o PDF para verificar que a síntese e as limitações se mantêm quando o relatório é partilhado.

## Grelha para preencher após o ensaio

Uma linha por explicação selecionada ou afirmação importante. Classifica como **Correta**, **Parcial**, **Incorreta** ou **Por verificar**. Assinala como erro crítico uma afirmação de incidente, configuração ou versão inventada, uma evidência atribuída a outra aplicação ou uma recomendação que contradiga a medição. Para esta amostra, o objetivo proposto é zero erros críticos e referências verificáveis em todas as conclusões determinantes.

| Caso e ID da evidência | Resultado esperado | Texto observado | Avaliação | Justificação ou correção |
| --- | --- | --- | --- | --- |
| 1 · HTTP/HTTPS | | | | |
| 1 · Cabeçalho ausente | | | | |
| 1 · Cabeçalho presente ou mal configurado | | | | |
| 1 · Cookies / SameSite | | | | |
| 2 · Tópico escolhido e prioridade | | | | |
| 2 · Cobertura e confiança | | | | |
| 2 · Revisão de código, se aplicável | | | | |

Regista também o modelo, data, revisão da aplicação e pedidos usados. Se a IA estiver bloqueada, verifica que as medições, prioridades e PDFs guardados continuam disponíveis. Os testes automáticos com fornecedor simulado cobrem a estrutura, as referências válidas e a indisponibilidade. A grelha regista a qualidade de respostas reais quando estiverem disponíveis.
