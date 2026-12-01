# Auditoria do INFinance

## Backup, planejamento e recorrências

- Backup completo criptografado com AES-256-GCM e scrypt, com teste de restauração, rejeição de senha errada e rejeição de arquivo modificado. A cópia de dados em uso continua no SQLite original. [Documentação da biblioteca de criptografia](https://cryptography.io/en/stable/hazmat/primitives/symmetric-encryption/)
- Notificações opcionais no aplicativo aberto. O Qt consultou a agenda autenticada e acionou uma chamada de aviso em duas consultas no mesmo dia. O conteúdo é genérico e o recurso depende da bandeja do sistema. [Documentação do Qt sobre a bandeja](https://doc.qt.io/qt-6/qsystemtrayicon.html)
- Migração v8 com tema por conta, recorrências e vínculos de contratos. O cronograma materializa vencimentos na consulta do espaço, com idempotência e preservação de baixas ao encerrar.
- Planejamento com dois métodos de redistribuir o mesmo orçamento de dívidas. A simulação de DAS agrupa receitas por anexo e aplica a base proporcional e o Fator R no início de atividade para cenários ordinários de competência de 2026. A apuração oficial e as exceções de regime continuam no PGDAS-D. [Manual do PGDAS-D](https://www8.receita.fazenda.gov.br/SimplesNacional/Arquivos/manual/MANUAL_PGDAS-D_2018_V4.pdf)

Os 91 testes automatizados passaram. No Chromium, oito telas em 320, 768 e 1440 px com ambos os temas passaram em 48 verificações sem rolagem horizontal ou erros JavaScript. Foram conferidos o cálculo por anexo, a comparação de dívidas, a geração de vencimentos recorrentes e o vínculo de proposta com cliente.

## Preparação de distribuição e revisão do roadmap

Revisão a partir do commit `c99bea5`. O Controle de DAS mantém histórico de previsão, valor apurado e retificações. Uma competência tem até um compromisso associado. O valor liquidado vem das baixas desse compromisso e uma revisão abaixo das baixas ativas é recusada. O controle registra dados informados pelo usuário. Emissão e declaração continuam no portal oficial. A simulação estima um anexo por vez e não aplica a transição do PGDAS-D de novembro de 2026. [Portal do Simples Nacional](https://www8.receita.fazenda.gov.br/SimplesNacional/aplicacoes.aspx?id=13) · [Comunicado da Receita Federal sobre a atualização do PGDAS-D](https://www.gov.br/receitafederal/pt-br/assuntos/noticias/2026/novembro/pgdas-d-e-atualizado-para-atender-a-reforma-tributaria-a-partir-de-novembro-de-2026/)

A migração v7 adiciona tabelas de DAS e renegociação com backup verificado. A renegociação substitui itens selecionados sem histórico de baixa e preserva principal, encargos e referências em separado. O backup completo foi restaurado em uma pasta fictícia e testado com login, permissões e registros de um espaço privado.

Os 85 testes automatizados passaram. No Chromium, registrei previsão e apuração de DAS, confirmei um acordo de dívida e encontrei o cadastro na busca sem usar acentos. Quinze rotas autenticadas responderam corretamente em 320, 390, 768 e 1440 px, com 60 verificações sem rolagem horizontal ou erros JavaScript nas páginas verificadas.

No Windows x64, usei Python 3.13, PyInstaller e Inno Setup para testar um pacote local em diretórios temporários com base fictícia. A janela de login, o atalho da área de trabalho, minimizar, maximizar e fechar funcionaram. A desinstalação removeu o atalho e preservou a base. O pacote de teste ficou local.

A matriz validou Windows x64, Ubuntu 24.04 AMD64 e macOS 15 em Intel e Apple Silicon. O Windows executou o aplicativo instalado e conferiu a preservação da base após desinstalar. O Ubuntu instalou o `.deb` e abriu a tela de login. Nos dois macOS, a imagem `.dmg` foi montada, o aplicativo foi copiado e a tela de login abriu. As quatro plataformas geraram SHA-256 nos executores. [Matriz desktop](https://github.com/informigados/infinance/actions/runs/46516060626)

### Requisitos ainda abertos

| Área | Entrega atual | Pendente para concluir o roadmap |
| --- | --- | --- |
| Modelo financeiro | Espaços isolados, centavos, transferências e estornos, baixas, cartões e projeção. Painel de caixa livre com reserva e vencimentos próximos. | Centros de custo, projetos, fornecedores, regime de competência ampliado e trilha geral de alterações. |
| Operação e recuperação | Conciliação CSV/OFX, busca por espaço, orçamento, recorrências contínuas, renegociação e simulação de antecipação, avalanche e bola de neve. | Correção de extrato, conciliação flexível, comprovantes em arquivo e planos de crise persistidos. |
| Comercial | Propostas, contratos vinculados ao cadastro de clientes, reajuste, renovação, comparação mensal, conversão histórica e alerta de concentração. | Custos diretos e horas por contrato e margem por cliente. |
| Fiscal | Estimativas de 2026 por anexo, início de atividade em cenários ordinários e controle local de DAS apurado com histórico e baixa. | Retenções, pró-labore, lucros e demais regras por vigência. A emissão de nota fiscal está fora do escopo atual. |
| Patrimônio | Avaliações datadas e metas ligadas às reservas. | Carteiras, custos e rendimentos, alocação por finalidade e metas encadeadas. |
| UX e distribuição | Agenda ICS, lembretes nativos enquanto o desktop está aberto, tema claro, busca, backup criptografado e matriz de teste de instaladores. | Auditoria WCAG completa, assinatura e publicação da release após o fechamento do roadmap. |

## Reajustes, renovações e versão

A migração v6 adiciona tabelas de reajustes e renovações. O reajuste vigora a partir da data escolhida e preserva recebíveis cancelados ou com histórico de pagamento, inclusive estornos. A renovação tem vínculo com o contrato anterior e gera recebíveis somente após ativação. As alterações são feitas em transações SQLite com chaves de idempotência.

A versão exibida em Sobre vem de `package.json`, incluído no executável pelo spec. A suíte verifica a consistência com o changelog, o lockfile e a configuração do Inno Setup. Os instaladores serão gerados na preparação da release final.

No Chromium, criei uma proposta, ativei o contrato, reajustei um recebível e ativei sua renovação. A listagem, os dois contratos e a página Sobre responderam corretamente em 320, 760 e 1440 px sem rolagem horizontal.

## Alertas e agenda

Os alertas usam compromissos em aberto, limites por categoria e o saldo projetado já calculado pelo INFinance. Cada regra mostra período, valor, severidade e cálculo. O histórico guarda as ações, sua evidência e o identificador da conta que registrou a mudança.

A agenda mensal mantém a separação por espaço e exporta compromissos em aberto no formato iCalendar, com identificadores persistentes e lembrete um dia antes. O arquivo precisa ser importado em um calendário compatível. [RFC 5545](https://www.rfc-editor.org/rfc/rfc5545.html)

Os 77 testes passaram. Os casos novos usam bases fictícias para verificar isolamento, migração v4→v5, deduplicação do histórico, conclusão de plano depois da liquidação, seleção de mês e integridade do arquivo ICS. No Chromium, registrei um acompanhamento e baixei a agenda. As duas telas renderizaram em 320, 760 e 1440 px sem rolagem horizontal.

## Registro histórico da evolução financeira de 30/11/2026

Comparação com a revisão `933130e`, que já incluía contas com aprovação, recuperação local e permissões globais. As contas e os lançamentos antigos ficam na área compartilhada. Os novos espaços têm arquivos SQLite independentes e a base principal registra a titularidade, os acessos e as transferências entre espaços.

| Roadmap | Entregue nesta revisão | Cobertura pendente |
| --- | --- | --- |
| §3 e §4 · Integridade e isolamento | Migrações versionadas com backup verificado e rollback em caso de erro, autorização por espaço na URL, centavos para entradas e despesas, alíquota estimada por lançamento | Trilha completa de alterações, centros de custo, projetos, fornecedores e importação assistida de registros antigos para espaços |
| §4 e §5 · Contas, cartões e caixa | Saldos BRL, transferências documentadas e estornáveis, cartão com fechamento, parcelas e baixa, contas a pagar e receber, liquidações parciais, projeção em 13 semanas e 12 meses, agenda mensal exportável | Automação contínua de recorrências, conciliação entre espaços e indicadores de caixa livre e comprometido |
| §5 · Orçamento e conciliação | Limites por categoria, pagamentos operacionais e extratos CSV e OFX bancário em BRL com prévia, deduplicação e retirada de lote. A associação usa conta, data e valor sem alterar o saldo | Correções OFX feitas pelo banco, reconciliação por múltiplas datas ou valores parciais e análise de sazonalidade |
| §6 · Recuperação e dívidas | Registro de credor, principal, CET informado, garantias em texto e cotação de quitação separada do cronograma. Compromissos discriminam amortização e encargos. Simulador de antecipação com impacto na reserva | Comprovantes, importação de cronogramas, renegociação, avalanche, bola de neve e planos de crise persistidos |
| §7 · Gestão comercial | Propostas avulsas ou mensais, recebíveis na ativação, cancelamento de vencimentos futuros sem baixa ativa no encerramento, comparação mensal de contratado e recebido, reajustes por vigência e renovações vinculadas | Vínculo com cadastro de clientes, conversão, concentração e rentabilidade por cliente |
| §8 · Fiscal | Estimativa decimal para o recorte de 2026, com referências no formulário. Bloqueio fora da competência e do limite do modelo. Testes do limiar do Fator R | Regras por vigência além do recorte, dados de início de atividade, segregação, retenções, controle de DAS, pró-labore, distribuição de lucros e integração oficial de NFS-e |
| §9 · Patrimônio e metas | Metas vinculadas a reservas, avaliações datadas de ativos e passivos e simulação com aportes, inflação e retorno negativo | Carteiras com aportes e resgates reais, custos, liquidez, tributos e metas encadeadas |
| §10 e §11 · Alertas, UX e relatórios | Alertas de orçamento excedido, vencimentos e projeção negativa com histórico, acompanhamento e agenda ICS. Relatórios e exportações respeitam o espaço. Telas testadas entre 320 e 1440 px | Ampliação das regras, notificações nativas, busca global, temas e auditoria WCAG completa |
| §12 · Distribuição, backup e segurança | Proteção pelo lado servidor e backup antes da migração. A documentação orienta copiar e restaurar o conjunto de bases | Backup criptografado, auditoria ampliada e execução dos instaladores nativos Linux e macOS |

O resultado operacional das exportações anteriores continua baseado nas entradas e despesas originais. O relatório mensal e suas exportações também trazem um quadro do caixa vinculado a contas, com liquidações de compromissos, faturas e principal separado. A compra do cartão gera compromissos e só movimenta a conta ao pagar a fatura. Os extratos ficam como evidência de conciliação. O relatório consolidado soma os saldos dos espaços do mesmo titular. Uma transferência troca o saldo entre duas contas ou espaços e não entra na receita.

Fontes da simulação gerencial de 2026. [Lei Complementar nº 123/2006](https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp123.htm), [Resolução CGSN nº 140/2018](https://normas.receita.fazenda.gov.br/sijut2consulta/link.action?idAto=92278) e [Portaria CGSN nº 54/2025](https://pesquisa.in.gov.br/imprensa/servlet/INPDFViewer?captchafield=firstAccess&data=19%2F11%2F2025&jornal=515&pagina=81).

Os 74 testes passaram. A suíte cobre isolamento, revogação de acesso, arredondamento e rollback da migração, alíquota histórica, parcelas de cartão, idempotência, extratos, recuperação de dívida, patrimônio e ciclo de contratos. No Chromium, criei espaços, conta, meta, proposta e dívida em bases fictícias. Conferi as telas novas em 320, 760 e 1440 px, sem rolagem horizontal. O modo desktop abriu pela fonte em base temporária no Windows.

## Histórico da auditoria anterior

Revisão de 30/11/2026, baseada no commit `c19deb2` de `origin/main`. O checkout partiu de `8076133` e recebeu `3133530` e `c19deb2` por fast-forward. As correções estão na branch `atualizacao/auditoria-desktop`.

### Ambiente e arquitetura na auditoria inicial

Windows 11 x64, Python 3.14 na auditoria inicial e Python 3.13 no ambiente limpo de build. Flask e Waitress, templates Jinja2, JavaScript e Tailwind compilado. O desktop usa PySide6/Qt WebEngine com um servidor HTTP local em porta dinâmica, origem restrita e perfil do navegador na memória. O SQLite tem usuários, clientes, serviços, entradas, despesas e configurações da empresa. Há FKs para cliente e serviço em entradas, índices para datas e referências, e WAL. O aplicativo usa HTML gerado no servidor e exportações em CSV, XLSX, TXT e PDF.

### Requisitos e evidências da auditoria inicial

| Roadmap | Estado | Código e evidência |
| --- | --- | --- |
| §3 Auditoria, isolamento e migração | Parcial | Baseline de 51 testes. Suíte atual de 56 testes em diretórios temporários. Migração v1 e restauração validadas com uma base fictícia legada. |
| §3 e §12 Credenciais, RBAC, segredo e sessão | Parcial | `app.py` e `tests/test_update_regressions.py`. Senha de bootstrap aleatória quando não configurada, rotação obrigatória, invalidação de sessões, CSRF e limitação por IP em memória. Admin, operador e leitor têm permissões globais. O perfil leitor pode simular e exportar dados que consegue ler. |
| §4 PF/PJ, contas, partidas, transferências e cartão | Ausente para isolamento e razão contábil | O canal PF/PJ indica por onde a entrada foi recebida. O esquema atual ainda não atribui dados a espaços ou titulares independentes. Contas, partidas, transferências, cartões, vencimentos e conciliação ainda precisam de modelagem. |
| §4 Precisão, datas e auditoria | Parcial | Valores novos são validados e limitados a duas casas. Relatório agrega tributos depois do arredondamento por entrada. Lançamentos persistidos ainda usam SQLite `REAL`; falta migrar para centavos inteiros e preservar alíquotas históricas por lançamento. Também faltam trilha de alterações e idempotência de lançamentos. |
| §5 Caixa, orçamento e indicadores | Parcial | Painel e relatório mensal excluem entradas pendentes e parciais do realizado e mantêm esses registros na listagem. O sistema ainda não tem valor liquidado parcial, orçamento, recorrência automática, previsão, contas e importação de extratos. |
| §6 Recuperação financeira | Parcial | `/planning` compara orçamento mensal com e sem parcelas. O teste usa entradas fictícias e confere os dois resultados. Cadastro, calendário, amortização e renegociação ainda estão pendentes. |
| §7 Gestão comercial | Parcial | Clientes, serviços e preço estimado por custo/hora, tributos e margem. Teste valida preço de R$ 1.000,00 e rejeita soma de tributos e margem de 100%. Contratos, propostas, reajustes e indicadores de margem por cliente estão ausentes. |
| §8 Fiscal brasileiro | Parcial | Simulador sem apuração oficial. A fórmula de alíquota efetiva e o limiar de 28% para atividades elegíveis foram comparados com os arts. 21 e 26 da [Resolução CGSN 140/2018](https://normas.receita.fazenda.gov.br/sijut2consulta/link.action?idAto=92278). Zero de folha é respeitado. Faltam regras com vigência, segregação, sublimites, início de atividade, retenções, apuração de pró-labore, distribuição de lucros e integrações oficiais. |
| §9 Patrimônio, reservas e investimentos | Ausente | Sem contas patrimoniais, metas de reserva, carteira ou simulador de investimentos. |
| §10 Inteligência explicável | Parcial | Relatório tem margem, categoria de despesa e pressão tributária com dados do mês. Alertas por espaço, severidade, histórico, ações e IA opcional ainda estão pendentes. |
| §11 UX, acessibilidade e relatórios | Parcial | Menu móvel com foco, teclado e Escape, controle de rolagem dentro das tabelas, quatro formatos de exportação e proteção de campos de texto em planilhas. Temas, busca global, calendário, relatórios por espaço e avaliação completa WCAG permanecem pendentes. |
| §12 Backup, distribuição e CI | Parcial | `core/database_backup.py`, `infinance.spec`, Inno Setup e matriz desktop. Restauração testada em SQLite fictício. Falta verificar interrupção durante a migração, criptografia opcional, atualização cruzada em instalações reais, execução da matriz em Linux/macOS e assinatura dos pacotes. |

### Falhas observadas e correções na auditoria inicial

- A instalação padrão tinha credencial compartilhada. Novas instalações geram senha exclusiva. A migração troca a credencial pública antiga quando corresponde ao administrador inicial, preservando seu ID. Sessões emitidas pela versão anterior expiram com a atualização.
- Registros marcados como pendentes ou parciais entravam nos indicadores de recebimento. Agora o painel e o relatório mensal usam entradas com estado `recebido`. Como a base atual não guarda o montante já pago para estados parciais, a entrada parcial fica fora do realizado até conclusão.
- Exportações de planilha podiam interpretar texto como fórmula. Os campos são protegidos em CSV e gravados como texto em XLSX. O PDF faz quebra de linha sem truncar os campos por quantidade fixa de caracteres. Os links permitem baixar novamente.
- O relatório mensal alargava a página em 320 e 390 px. O layout passou a conter o excesso de largura em cada tabela. O menu móvel gerencia o foco, e as regiões de tabela do relatório podem receber foco para rolagem por teclado.
- `npm audit` apontou quatro avisos em dependências transitivas da compilação CSS. O lockfile foi atualizado e o audit subsequente retornou zero. O ambiente anterior também continha versões desatualizadas de Pillow e Werkzeug. As duas dependências foram fixadas em versões corrigidas e `pip-audit` retornou zero no ambiente limpo de build. O Bandit inicial sinalizou quatro construções de consulta com fragmentos estáticos e valores fornecidos como parâmetros, sem resultado de alta gravidade.
- A versão original ignorava `INFINANCE_DATA_DIR` ao executar pelo código-fonte. O override agora se aplica aos dois modos de execução, e a suíte cria seus próprios usuários e bases em diretórios temporários.

### Verificação da auditoria inicial

- `python -m unittest discover -s tests -q` e `python -m compileall -q app.py desktop.py core scripts`.
- `npm ci`, `npm run build:css`, `npm audit` e `python -m pip_audit -r requirements.txt -r requirements-build.txt`.
- Chromium Playwright em base fictícia. Treze rotas autenticadas com HTTP 200 em 320, 390, 768 e 1440 px, sem rolagem horizontal na página após o ajuste. Verificados foco e restauração de foco do menu por Escape, downloads CSV, XLSX, TXT, PDF, repetição de CSV e os dois formulários de planejamento.
- PyInstaller e Inno Setup em Windows. Em instalação temporária, verifiquei o login na janela embutida, o atalho da área de trabalho e os controles de minimizar, maximizar e fechar. A desinstalação removeu o atalho e preservou o banco fictício.
- O lançador `infinance.bat` respondeu com HTTP 200 na tela de login usando diretório temporário. Um PDF fictício de cinco páginas preservou todas as ocorrências de texto longo testadas dentro da largura disponível.
