# Verificação do INFinance

O INFinance executa localmente com Flask, SQLite e, no aplicativo desktop, Qt WebEngine e Waitress. As bases financeiras privadas ficam separadas por espaço. As verificações abaixo usam dados fictícios.

| Área | Verificação |
| --- | --- |
| Acesso | Cadastro, autenticação por e-mail ou usuário, recuperação da conta, aprovação, CSRF e autorização por espaço em rotas, arquivos e exportações. |
| Dados | Migrações versionadas, backup SQLite, restauração com permissões preservadas, criptografia autenticada opcional e testes de rejeição de senha ou arquivo inválido. |
| Financeiro | Centavos, transferências, cartões, baixas e estornos, projeção, conciliação, recorrências, contratos, dívidas e patrimônio. |
| Fiscal | Cenários de 2026 com valores informados pelo usuário. A interface documenta as premissas de cada estimativa. O controle local de DAS guarda previsão, apuração informada, revisões e baixas por competência. |
| Desktop | Testes nativos em Windows x64, Ubuntu 24.04 AMD64 e macOS 15 Intel e Apple Silicon. No Windows, o teste local verificou atalho, controles de janela e preservação da base após desinstalar. |
| Interface | Navegação por teclado, atalho para conteúdo, menu móvel, temas claro e escuro e verificações no Chromium a partir de 320 px. |

## Validação da versão 1.4.1

- Os 108 testes locais passaram, incluindo os limites de tamanho e a sintaxe do e-mail. A validação mantém os formatos aceitos pelo cadastro, login e recuperação.
- A auditoria Python consultou a base OSV, que também verifica o identificador da versão de desenvolvimento do Pillow. A auditoria não encontrou vulnerabilidades conhecidas nas dependências resolvidas.

## Validação da versão 1.4.0

- A suíte de 106 testes inclui login por e-mail, disponibilidade no cadastro, aprovação com e sem Área compartilhada, criação de espaço privado, proteção da conta inicial, expiração e uso único do código enviado por SMTP simulado.
- O Chromium conferiu a Ajuda, o Dashboard, as telas de conta, Compromissos e Dívidas entre 320 e 1280 px. A captura do README usa uma base de demonstração isolada.
- A consulta real ao GitHub reconheceu a publicação 1.3.0 a partir da versão candidata. Um teste cobre o uso da página oficial quando a API limita solicitações.

## Validação da versão 1.2.0

- Os 99 testes automatizados passaram. A consulta de versões foi testada para uma publicação mais nova, a mesma versão, uma instalação adiantada, ausência de publicação e indisponibilidade da consulta. Perfis de leitura também podem usar a função.
- No Edge, passaram 388 verificações de tela e tema em 320, 768, 1024 e 1440 px, com conferência de teclado, submenus, painéis recolhíveis e ícones. A consulta real comparou a instalação 1.2.0 com a publicação estável 1.1.0.
- No Windows x64, o pacote local da 1.2.0 instalou, abriu a tela de login e mostrou o ícone na barra de tarefas. O atalho opcional foi criado e removido na desinstalação. A base fictícia foi preservada.

## Evidências da versão 1.1.0

A migração v9 preserva a associação anterior do extrato e permite vincular vários lançamentos a uma linha. O saldo bancário vem dos lançamentos da conta. A associação do extrato guarda evidência e diferença, sem mover o caixa.

A suíte de 96 testes inclui a abertura de um espaço legado pelo saldo consolidado, a restauração dos vínculos de extrato e a separação de aportes e resgates do caixa operacional. O Chromium verificou oito telas em 320, 768 e 1440 px, com 24 verificações sem rolagem horizontal ou erro JavaScript. Também foram conferidos o cálculo de pró-labore, o registro de um plano de crise, o aporte em uma carteira e a conciliação da linha correspondente.

O patrimônio apresenta as carteiras com base na última avaliação e nos movimentos posteriores. Aportes e resgates alteram a conta vinculada. Taxas e tributos informados reduzem o saldo em conta.

Os cálculos de pró-labore e lucros são estimativas mensais dentro dos cenários descritos na interface. As regras conferidas incluem a tabela mensal do IRRF e suas reduções de 2026, os limites previdenciários do ano e a retenção sobre lucros de uma mesma fonte para o mesmo beneficiário. [Tabela da Receita Federal](https://www.gov.br/receitafederal/pt-br/assuntos/meu-imposto-de-renda/tabelas/2026) · [Tabela do INSS](https://www.gov.br/inss/pt-br/direitos-e-deveres/inscricao-e-contribuicao/tabela-de-contribuicao-mensal) · [Lei nº 15.270/2025](https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2025/lei/l15270.htm)

Na distribuição desktop, o arquivo `SHA256SUMS.txt` acompanha os quatro instaladores publicados na release. Os pacotes não têm assinatura comercial nem notarização.

- [Testes e auditorias de dependências](https://github.com/informigados/infinance/actions/workflows/ci.yml)
- [Validação e pacotes desktop](https://github.com/informigados/infinance/actions/workflows/desktop.yml)
