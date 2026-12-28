# Histórico de alterações

## 1.5.0

- Configuração visual do SMTP com teste de envio, controle da recuperação por e-mail e lembretes de vencimento optativos por conta.
- Espaçamento entre textos e ações revisto, avisos de entrada e saída dispensáveis e cópia do código de recuperação com confirmação visual.
- Os metadados de versão dos instaladores e do aplicativo macOS usam `package.json` como fonte.
- Os testes de distribuição verificam a atualização a partir da 1.4.1 com dados fictícios, login e leitura de registros no aplicativo instalado. Windows e Ubuntu também verificam a preservação dos dados após remover o aplicativo.
- O pacote do Ubuntu é instalado primeiro em um contêiner limpo e exercitado em X11 e Wayland. Os pacotes macOS conferem versão, arquitetura e integridade do bundle.
- A publicação exige os testes e as auditorias Python e npm. Uma reexecução pode completar um rascunho a partir dos arquivos verificados, com proteção do selo Latest para lançamentos mais novos.
- As Actions oficiais do pipeline usam a geração compatível com Node.js 24. A execução manual pode selecionar macOS 15 ou 26 para testar Apple Silicon.

## 1.4.1

- A validação de e-mail verifica o comprimento e os caracteres de cada parte sem usar uma expressão regular de custo variável.
- O Pillow passou a usar uma versão oficial que inclui a correção da CVE-2026-137940.
- O instalador de Apple Silicon é gerado no runner macOS 26, com alvo de implantação macOS 15.

## 1.4.0

- Cadastro com consulta de disponibilidade de e-mail e nome de usuário e confirmação de senha durante a digitação. Login aceita e-mail ou nome de usuário.
- Na aprovação de uma conta, o administrador pode liberar a Área compartilhada ou limitar o acesso aos espaços privados. O administrador inicial mantém seu acesso e o nome protegido.
- Recuperação por código enviado por e-mail com SMTP configurável, por código guardado e por redefinição local no desktop ou no terminal.
- Ajuda integrada ao menu com orientações sobre as telas, os espaços financeiros e a recuperação de acesso.
- Verificação de atualizações com alternativa pela página oficial do GitHub.
- Rodapé centralizado, ícones nos dados da empresa e nos espaços, cards de conta centralizados e ações padronizadas em Compromissos, Dívidas e Planejamento.

## 1.3.0

- Os lembretes do aplicativo desktop passaram para **Configurações → Notificações**, com acesso também em **Alertas e agenda**.
- A logo tem fundo transparente e mantém o mesmo desenho nos dois temas, com a cor do nome adaptada para contraste.
- Seletor de tema claro e escuro no cabeçalho, com preferência salva por conta.
- Ícones de fundo nos indicadores do Dashboard, do Relatório mensal, de Contas e de outros resumos. Telas de trabalho alinhadas à largura padrão do sistema.
- Média de despesas por categoria no Orçamento mensal, com base em até três competências encerradas.
- Link do perfil de Alex Brito atualizado na página Sobre.

## 1.2.0

### Interface e distribuição

- Marca única nos temas claro e escuro. O símbolo é usado no favicon, no instalador, nos atalhos e na barra de tarefas do Windows.
- Dashboard em acesso direto e módulos agrupados em Cadastros, Financeiro, Fiscal, Gestão e Configurações.
- Painéis laterais recolhíveis, abertos por padrão, e ícones nos botões, nos links de ação e nos indicadores do Dashboard.
- Revisão de contraste, avisos, divisórias e espaçamentos em desktop, tablet e celular. Em telas estreitas, a lista de usuários apresenta uma conta por cartão.

### Atualizações

- A página Sobre compara a versão instalada com a última publicação estável no GitHub e oferece acesso à versão oficial quando há uma atualização disponível.

## 1.1.0

### Conciliação, patrimônio e simulações

- Conciliação de uma linha bancária com múltiplos lançamentos da mesma conta, janela de sete dias e registro de diferenças sem ajuste automático do caixa.
- Planos de crise por espaço, com cenário base, impacto, medidas planejadas e conclusão.
- Carteiras com avaliação, aportes, resgates, custos, tributos informados e cálculo do patrimônio.
- Estimativas de pró-labore e retenção sobre lucros para os cenários de 2026 descritos no sistema.
- Migração v9 com backup e preservação das associações de extrato.

### Backup, acessibilidade e planejamento

- Backup criptografado da instalação completa e restauração com autenticação, em arquivo separado por senha.
- Lembretes opcionais de vencimento na bandeja enquanto o aplicativo desktop estiver aberto.
- Temas claro e escuro por conta e atalho de teclado para o conteúdo.
- Simulação de receitas por anexo e início de atividade para cenários ordinários de 2026.
- Comparação de quitação por parcelas mínimas, avalanche e bola de neve, com impacto no caixa mensal.
- Recorrências com frequência configurável e renovação automática de vencimentos.
- Contratos vinculados ao cadastro de clientes, com preservação do nome histórico e contagem de propostas ativadas. A migração v8 acrescenta os vínculos, as regras de recorrência e a preferência de tema.

### Controle fiscal, recuperação e operação local

- Controle mensal de DAS por espaço com previsão, apuração informada, retificações e baixas. Um único compromisso por competência acompanha o valor confirmado.
- Registro de renegociação com substituição explícita dos vencimentos sem histórico de baixa, novo cronograma, principal e encargos em separado.
- Busca por espaço com nomes, descrições e números de nota. O painel mostra caixa livre estimado e pagamentos dos próximos 30 dias. Alertas sinalizam concentração de receitas recebidas.
- Backup verificado da instalação completa com todas as bases dos espaços e restauração em um diretório novo.
- Migração v7 com backup antes de criar o histórico de apurações de DAS e renegociações.

### Contratos e versão

- Reajuste por vigência dos recebíveis válidos sem histórico de pagamento, com registro do novo valor e da quantidade de recebíveis alterados.
- Renovação cria uma proposta vinculada ao contrato anterior. A ativação gera os novos recebíveis depois do último vencimento do contrato original.
- Migração v6 com backup antes da criação do histórico de reajustes e dos vínculos de renovação.
- A página Sobre exibe a versão do aplicativo e liga ao histórico de alterações.

### Evolução financeira e contas

- Migração v5 com alertas financeiros, estados de acompanhamento, histórico por espaço e agenda mensal exportável em ICS.
- Espaços PF e PJ com permissões, bases independentes e exportação por espaço.
- Migração v4 com backup, centavos nas entradas e despesas e alíquota estimada preservada por lançamento.
- Contas, transferências internas e entre espaços, orçamento, compromissos, cartões e conciliação de extrato CSV e OFX.
- Propostas e contratos com geração de recebíveis e comparação mensal de valores contratados e recebidos.
- Cadastro de dívidas com credor, CET informado, cotação de quitação e parcelas de principal e encargos.
- Patrimônio manual, metas de reserva e simuladores de antecipação de dívida e investimento.
- Simulação DAS com regras delimitadas às competências de 2026 cobertas e cálculo decimal.
- Cadastro do primeiro administrador com senha própria e aprovação de contas adicionais.
- Recuperação offline por código individual de uso único, com encerramento de sessões após redefinição.
- Migração v2 preserva as contas existentes e prepara o cadastro de e-mail e código em Minha conta.

### Aplicativo desktop

- Nova janela desktop com controles nativos, identidade visual e salvamento de exportações por diálogo do sistema.
- Senha inicial exclusiva, troca obrigatória de credenciais temporárias, invalidação de sessões após troca e limitação de tentativas de login.
- Backup SQLite verificado antes da migração de bases antigas. Bases novas começam vazias por padrão.
- Painel e relatório mensal passaram a contar somente entradas totalmente recebidas. A listagem de entradas continua exibindo os estados pendente e parcial.
- Exportações CSV e XLSX tratam campos de texto como dados e o PDF usa quebras de linha conforme a largura disponível.
- Melhorias de foco, navegação por teclado, tabelas em telas estreitas e downloads repetidos.
- Simulações locais de recuperação financeira e precificação com aritmética decimal.
- Automação de build desktop para Windows x64, Ubuntu AMD64 e macOS Intel e Apple Silicon. Consulte o estado de validação em [AUDIT.md](AUDIT.md).

## 1.0.0 · 31/03/2026

- Lançamento inicial.
