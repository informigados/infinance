# Histórico de alterações

## Em desenvolvimento

- Cadastro do primeiro administrador com senha própria e aprovação de contas adicionais.
- Recuperação offline por código individual de uso único, com encerramento de sessões após redefinição.
- Migração v2 preserva as contas existentes e prepara o cadastro de e-mail e código em Minha conta.

## 1.1.0 · Prévia local de 30/11/2026

- Nova janela desktop com controles nativos, identidade visual e salvamento de exportações por diálogo do sistema.
- Senha inicial exclusiva, troca obrigatória de credenciais temporárias, invalidação de sessões após troca e limitação de tentativas de login.
- Backup SQLite verificado antes da migração de bases antigas. Bases novas começam vazias por padrão.
- Painel e relatório mensal passaram a contar somente entradas totalmente recebidas. A listagem de entradas continua exibindo os estados pendente e parcial.
- Exportações CSV e XLSX tratam campos de texto como dados e o PDF usa quebras de linha conforme a largura disponível.
- Melhorias de foco, navegação por teclado, tabelas em telas estreitas e downloads repetidos.
- Simulações locais de recuperação financeira e precificação com aritmética decimal.
- Automação de build desktop para Windows x64, Ubuntu AMD64 e macOS Intel e Apple Silicon. Consulte o estado de validação em [AUDIT.md](AUDIT.md).
