<img src="static/infinance-logo.svg" alt="Marca do INFinance" width="232" height="56">

Sistema de controle financeiro pessoal e empresarial, com gestão de receitas, despesas, orçamento, compromissos e estimativas tributárias para negócios brasileiros.

[![Python](https://img.shields.io/badge/Python-3.x-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.1.3-000000?logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![SQLite](https://img.shields.io/badge/SQLite-3-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-CSS_Compilado-06B6D4?logo=tailwindcss&logoColor=white)](https://tailwindcss.com/)
[![CI](https://github.com/INformigados/infinance/actions/workflows/ci.yml/badge.svg)](https://github.com/INformigados/infinance/actions/workflows/ci.yml)
[![Exportações](https://img.shields.io/badge/Exportações-CSV%20%7C%20XLSX%20%7C%20TXT%20%7C%20PDF-0F766E)](#exportacoes-inteligentes)
[![Licença](https://img.shields.io/badge/Licença-MIT-16A34A)](#licenca)
[![DeepWiki](docs/assets/deepwiki.svg)](https://deepwiki.com/informigados/infinance)

Versão **1.5.0**. Consulte o [histórico de alterações](CHANGELOG.md).

## Painel executivo

![Painel executivo do INFinance em tema escuro, com indicadores de caixa, receitas, impostos e despesas](.github/assets/infinance-dashboard.png)

*Painel executivo com dados fictícios.*

## 📚 Sumário

- [Visão geral](#visao-geral)
- [Funcionalidades](#funcionalidades)
- [Stack técnica](#stack-tecnica)
- [Segurança aplicada](#seguranca-aplicada)
- [Requisitos](#requisitos)
- [Como executar](#como-executar)
- [Variáveis de ambiente](#variaveis-de-ambiente)
- [Estrutura do projeto](#estrutura-do-projeto)
- [Página Sobre](#pagina-sobre)
- [Exportações inteligentes](#exportacoes-inteligentes)
- [Build de executável e instalador](#build-de-executavel-e-instalador)
- [CI no GitHub Actions](#ci-no-github-actions)
- [Histórico de alterações](CHANGELOG.md)
- [Contribuição e segurança](#contribuicao-e-seguranca)
- [Aviso importante](#aviso-importante)

<a id="visao-geral"></a>
## 🎯 Visão geral

O INFinance foi projetado para centralizar a operação financeira/fiscal de negócios de serviço no Brasil, permitindo:

- Controle de clientes, serviços e movimentações.
- Estimativa tributária por tipo de operação.
- Gestão de despesas e resultado mensal.
- Simulação de DAS com suporte a múltiplos anexos e Fator R.
- Exportação de dados em formatos prontos para operação e análise.

<a id="funcionalidades"></a>
## ✅ Funcionalidades 

### Operação financeira

- Cadastro de **clientes** (PF/PJ).
- Cadastro de **serviços** com:
  - tipo do serviço;
  - alíquota personalizada;
  - CNAE e descrição;
  - anexo (I, II, III, IV, V ou III/V);
  - aplicabilidade de Fator R.
- Cadastro de **entradas/receitas** com:
  - canal PF/PJ;
  - status da entrada;
  - emissão de nota;
  - estimativa de tributos por cenário.
- Cadastro de **despesas/saídas** com categorias e recorrência (fixa/variável).
- CRUD completo para clientes, serviços, entradas e despesas.
- Busca textual e paginação nas listagens para operação com bases maiores.
- Espaços PF e PJ separados por titular, com acesso de leitura ou operação por espaço.
- Contas bancárias, dinheiro e reservas com saldo inicial, transferências e estornos.
- Cartões com fechamento, compras parceladas e baixa de fatura. Compromissos com recorrência mensal, liquidação parcial e projeção de caixa.
- Recorrências com frequência configurável, renovação automática da previsão e encerramento com preservação das baixas.
- Orçamento mensal por categoria, conciliação de CSV e OFX, metas de reserva e avaliações de patrimônio.
- Propostas, contratos vinculados a clientes, cronograma de recebíveis, reajustes por vigência, renovações e comparação entre contratado e recebido.
- Cadastro de dívidas com credor, CET informado, cotação de quitação e cronograma de principal e encargos.
- Registro de renegociações já acordadas, com histórico e substituição de vencimentos selecionados no caixa projetado.
- Alertas locais com acompanhamento e histórico, agenda de vencimentos e lembretes exportáveis em ICS.
- Busca por espaço de nomes, descrições e números de nota em clientes, serviços, entradas, despesas, compromissos, contratos e dívidas.

### Gestão e inteligência

- **Dashboard executivo** com totais, margens e indicadores.
- **Relatório mensal consolidado** com insights automáticos.
- **Simulador** de entrada fiscal.
- **Planejamento** com simulações de recuperação financeira e preço de serviço.
- Simulações de antecipação de dívida e investimento com premissas informadas pelo usuário.
- Comparação de parcelas mínimas, avalanche e bola de neve no mesmo cenário de caixa.
- **DAS/Fator R avançado** com cenários por anexos.
- Simulação por anexo de receitas ordinárias do mercado interno, com proporcionalização no início de atividade para competências de 2026.
- Estimativas mensais de pró-labore, INSS, IRRF e retenção sobre lucros para os cenários de 2026 descritos no formulário.
- Planos de crise por espaço, com cenários de perda, ações registradas e prazo.
- Carteiras de investimentos com aportes, resgates, taxas, tributos informados e avaliação de mercado.
- **Controle de DAS** com previsão gerencial, valores apurados, revisões e baixas por competência. A apuração e a emissão oficiais são feitas no PGDAS-D. [Portal do Simples Nacional](https://www8.receita.fazenda.gov.br/SimplesNacional/aplicacoes.aspx?id=13)
- **Gestão de usuários** com perfis `admin`, `operator` e `viewer` e autorização independente para a Área compartilhada.
- **Ajuda integrada** com orientações sobre as abas do sistema e recuperação de acesso.
- Cadastro com e-mail, nome de usuário e senha própria, aprovação de novos usuários e recuperação offline.

### Interface e UX

- Layout responsivo (desktop, tablet e mobile).
- Tema claro ou escuro pelo seletor de sol e lua no cabeçalho ou em **Configurações → Minha conta → Aparência**. A escolha é salva por conta. O primeiro foco de teclado oferece um atalho para o conteúdo.
- **Dashboard**, **Cadastros**, **Financeiro**, **Fiscal**, **Gestão** e **Configurações** compõem o menu principal, com submenus e indicação da página ativa.
- O menu abre pelo botão **Menu** em telas estreitas. Os painéis de cadastro e simulação começam abertos e podem ser recolhidos pelo controle **Recolher painel**.
- Logo única nos dois temas, com favicon, ícone do instalador e atalhos derivados do símbolo da marca.
- Paginação numérica nas listagens com filtros preservados.
- Feedback visual de envio em formulários (`Processando...`) para evitar cliques duplicados.
- Feedback de geração nos links de exportação (`Gerando...`) para downloads pesados.

<a id="stack-tecnica"></a>
## 🧰 Stack técnica 

- **Backend:** Flask 3.1.3 (Python)
- **Banco:** SQLite (`infinance.db`)
- **Frontend:** Jinja2 + Tailwind CSS compilado (`static/vendor/tailwind.compiled.css`)
- **Exportações:** CSV, XLSX (openpyxl), TXT, PDF (reportlab)

<a id="seguranca-aplicada"></a>
## 🔐 Segurança aplicada 

- Proteção CSRF em formulários (`before_request`).
- Cabeçalhos de segurança HTTP (`X-Frame-Options`, `CSP`, etc.).
- `CSP` restritiva com `script-src 'self'` e `style-src 'self'` (sem `unsafe-inline`).
- `SESSION_COOKIE_HTTPONLY` e `SESSION_COOKIE_SAMESITE=Lax`.
- `SESSION_COOKIE_SECURE` configurado de forma condicional (ambiente).
- `SECRET_KEY` com suporte a env var e fallback persistente em `.infinance.secret`.
- Bloqueio padrão de bind remoto (exige `INFINANCE_ALLOW_REMOTE=1` para exposição externa).
- Inicialização do banco com proteção contra execução duplicada.

Para processo de reporte de vulnerabilidades, veja [SECURITY.md](SECURITY.md).

<a id="requisitos"></a>
## 📦 Requisitos

- Python 3.13 recomendado
- Pip atualizado
- Node.js 24 (para build do CSS Tailwind)
- Windows (script `.bat`) ou ambiente compatível para execução manual

Dependências Python:

- Flask==3.1.3
- openpyxl==3.1.5
- Pillow 13.1.0, com o build de desenvolvimento oficial 13.1.0.dev0 disponível enquanto a versão estável não chega ao PyPI.
- reportlab==4.4.10
- Waitress==3.0.2 e Werkzeug==3.1.9

<a id="como-executar"></a>
## 🚀 Como executar

### Aplicativo desktop

Consulte [Releases](https://github.com/informigados/infinance/releases) para baixar os instaladores da versão publicada e o arquivo `SHA256SUMS.txt`. A versão indicada no início deste README acompanha o código desta branch.

- **Windows x64** — execute `INFinance-Setup.exe`. O instalador cria uma entrada no menu Iniciar e oferece um atalho opcional na área de trabalho. O ícone aparece na barra de tarefas enquanto o programa está aberto.
- **Ubuntu 24.04 AMD64** — abra o arquivo `.deb` no gerenciador de pacotes. Pelo terminal, use `sudo apt install ./arquivo-baixado.deb`, substituindo `arquivo-baixado.deb` pelo nome do instalador.
- **macOS 15** — abra a imagem `.dmg` da sua arquitetura (Intel ou Apple Silicon) e arraste o INFinance para Aplicativos.

### Executar pelo navegador no Windows

```bat
infinance.bat
```

O script:

- cria `.venv` se necessário;
- instala/atualiza dependências;
- encontra porta disponível automaticamente;
- carrega/gera chave local;
- inicia a aplicação e abre no navegador.

### Execução manual (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Aplicação padrão: `http://127.0.0.1:5000`

### Cadastro e recuperação de senha

1. Em uma instalação nova, abra o INFinance no computador que o hospeda e selecione **Criar conta de administrador**. Informe e-mail, nome de usuário e uma senha de 12 a 128 caracteres. Guarde o código exibido e entre com o e-mail ou nome de usuário.
2. O administrador confere os novos cadastros em **Configurações → Usuários**. Ao aprovar, selecione **Permitir** ou **Não permitir** em **Área compartilhada**. As duas opções permitem que a pessoa crie um espaço privado. O titular do espaço pode convidar outras contas aprovadas em **Acessos**.
3. O administrador inicial mantém o acesso ao espaço padrão, a titularidade dos seus espaços privados e a gestão de usuários. O sistema protege seu nome, perfil, exclusão e acesso à Área compartilhada. Contas já aprovadas conservam o acesso que tinham antes da atualização. Administradores podem revisar permissões em **Usuários**.
4. Quem já tinha uma conta sem e-mail pode cadastrá-lo em **Minha conta**. Confirme a senha atual e guarde o novo código de recuperação.

Abra **Esqueci minha senha** no login para escolher um método.

- **Por e-mail.** Solicite um código para o e-mail da conta aprovada quando o SMTP estiver configurado. O código vale por 15 minutos e pode ser usado uma vez.
- **Com código guardado.** Informe o e-mail cadastrado e o código gerado pelo sistema. Esse método funciona offline.
- **Redefinição local.** A pessoa que administra o computador precisa ter acesso à pasta de dados. Feche o desktop e execute `INFinance.exe --reset-local-password` no Windows ou o binário `INFinance` com o mesmo argumento no Linux e macOS. Pelo código-fonte, execute `python -m flask --app app reset-local-password NOME_DE_USUARIO` na raiz do projeto, com o mesmo `INFINANCE_DATA_DIR` da instalação. A senha é solicitada de forma oculta.

A redefinição encerra as sessões anteriores. Guarde o novo código exibido após usar e-mail ou código guardado. Após redefinir localmente, entre e gere um código em **Minha conta**.

#### Configurar SMTP

Em **Configurações → E-mail (SMTP)**, um administrador informa o servidor, a porta, a criptografia e o e-mail remetente. Use as credenciais fornecidas pelo provedor, incluindo uma senha de aplicativo quando for necessário. Informe a senha atual do INFinance para salvar ou enviar um teste ao e-mail da sua conta. A opção **Ativar recuperação de senha por e-mail** controla esse método independentemente dos lembretes.

A tela grava a configuração em `smtp.ini`, ao lado do banco de dados. Instalações com um arquivo anterior continuam compatíveis. Proteja esse arquivo com as permissões do sistema operacional. Para provisionamento manual existe um [modelo de SMTP](smtp.example.ini).

Na instalação desktop, a pasta padrão é `%LOCALAPPDATA%\INFinance` no Windows, `~/Library/Application Support/INFinance` no macOS e `${XDG_DATA_HOME:-~/.local/share}/infinance` no Linux. No código-fonte, o padrão é a pasta do projeto. `INFINANCE_DATA_DIR` substitui esses padrões.

<a id="variaveis-de-ambiente"></a>
## ⚙️ Variáveis de ambiente 

| Variável | Descrição | Exemplo |
| --- | --- | --- |
| `INFINANCE_HOST` | Host de bind do servidor Flask | `127.0.0.1` |
| `INFINANCE_PORT` | Porta de execução | `5000` |
| `INFINANCE_ALLOW_REMOTE` | Permite bind externo com proxy reverso HTTPS e cookie Secure | `0` / `1` |
| `INFINANCE_WAITRESS_THREADS` | Número de threads do Waitress no modo produção | `8` |
| `INFINANCE_ADMIN_USER` | Nome de usuário do administrador no bootstrap automatizado | `admin` |
| `INFINANCE_ADMIN_PASSWORD` | Senha exclusiva para bootstrap automatizado, com ao menos 12 caracteres | Defina via gerenciador de segredos |
| `INFINANCE_ADMIN_EMAIL` | E-mail opcional do administrador no bootstrap automatizado | `admin@example.test` |
| `INFINANCE_SECRET_KEY` | Chave secreta da sessão (prioridade máxima) | `chave_forte` |
| `SECRET_KEY` | Alternativa para chave secreta | `chave_forte` |
| `INFINANCE_SESSION_COOKIE_SECURE` | Força cookie secure (`true`/`false`) | `true` |
| `INFINANCE_NO_BROWSER` | Evita abrir navegador no `.bat` | `1` |
| `INFINANCE_DATA_DIR` | Diretório de dados para execução por código-fonte, desktop ou teste | `C:\Dados\INFinance` |
| `INFINANCE_DEMO` | Inclui exemplos somente na criação de uma base nova | `1` |

Se nenhuma chave for informada, o sistema usa `.infinance.secret` como fallback persistente.
Para uma base nova exposta por um servidor remoto, configure o administrador com as variáveis de bootstrap antes da primeira execução.

<a id="estrutura-do-projeto"></a>
## 🗂️ Estrutura do projeto 

```text
infinance/
├─ .github/workflows/ci.yml
├─ app.py
├─ desktop.py
├─ core/
│  ├─ access_control.py
│  └─ updates.py
├─ infinance.spec
├─ infinance.bat
├─ installer/INFinance.iss
├─ requirements.txt
├─ requirements-build.txt
├─ scripts/
│  ├─ build_executable.ps1
│  ├─ build_icons.py
│  └─ build_installer.ps1
├─ static/
│  ├─ app.css
│  ├─ app.js
│  ├─ infinance-icon.svg
│  ├─ infinance-logo.svg
│  └─ vendor/
│     ├─ tailwind.compiled.css
│     └─ tailwind.input.css
├─ tailwind.config.js
├─ package.json
├─ package-lock.json
├─ templates/
│  ├─ base.html
│  ├─ navigation.html
│  └─ ui.html
├─ tests/
│  ├─ test_auth_and_calculations.py
│  ├─ test_release_check.py
│  └─ test_routes_smoke.py
└─ CHANGELOG.md
```

<a id="pagina-sobre"></a>
## 👤 Página Sobre

Abra **Configurações → Sobre o INFinance** para ver a versão instalada, o histórico de alterações e os autores.

Clique em **Procurar atualizações** para comparar a instalação com a versão estável mais recente publicada no GitHub. A consulta precisa de internet e envia apenas uma solicitação pública, sem dados da conta nem da base financeira. Quando existe uma versão mais nova, o INFinance mostra o número e oferece um link para a publicação oficial. A instalação da atualização é feita pelo usuário.

<a id="exportacoes-inteligentes"></a>
## 📤 Exportações inteligentes 

O sistema exporta com filtro mensal (`?month=YYYY-MM`) nas rotas de export:

- Entradas: **CSV, XLSX, TXT, PDF**
- Despesas: **CSV, XLSX, TXT, PDF**
- Relatório mensal: **CSV, XLSX, TXT, PDF**

<a id="build-de-executavel-e-instalador"></a>
## 🖥️ Build de executável e instalador

Use as instruções abaixo para gerar pacotes a partir do código-fonte.

### Windows x64

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build_executable.ps1 -Clean
powershell -ExecutionPolicy Bypass -File .\scripts\build_installer.ps1
```

Saída esperada:

- `dist\INFinance\INFinance.exe`
- `dist\installer\INFinance-Setup.exe`, com Inno Setup 6 disponível

### Linux e macOS

A matriz [Instaladores desktop](.github/workflows/desktop.yml) testa os pacotes em Windows x64, Ubuntu 24.04 AMD64, macOS 15 Intel e macOS 26 Apple Silicon. O Apple Silicon usa macOS 15 como alvo de implantação. Uma execução manual permite selecionar o runner macOS 15 para validar essa versão do sistema.

O pipeline testa a atualização a partir da 1.4.1, com uma base fictícia criada pelo aplicativo anterior. Depois de instalar a versão candidata, o teste entra pelo Qt WebEngine e confere os registros preservados. O Ubuntu faz a primeira instalação em um contêiner limpo e exercita o aplicativo em X11 e Wayland. No macOS, o pipeline verifica os metadados de versão, a arquitetura e a integridade do bundle. A distribuição é feita sem assinatura comercial ou notarização Apple.

Uma tag de versão inicia as auditorias Python e npm, os testes e a publicação dos quatro instaladores com seus checksums. Se um runner falhar, reexecute os jobs que falharam enquanto os artefatos anteriores estiverem disponíveis. Se o envio for interrompido, a publicação pode retomar o rascunho após conferir os arquivos já enviados. Releases anteriores preservam a indicação de Latest da versão mais nova.

### Dados, atualização e reversão

| Execução | Diretório padrão |
| --- | --- |
| Windows instalado | `%LOCALAPPDATA%\INFinance` |
| Linux instalado | `${XDG_DATA_HOME:-~/.local/share}/infinance` |
| macOS instalado | `~/Library/Application Support/INFinance` |
| Código-fonte | Raiz do projeto |

Para mover os dados entre instalações ou verificar uma restauração, encerre o sistema e copie o diretório de dados com o comando abaixo. O destino precisa ser novo e o diretório pai precisa existir. O comando verifica a base principal e todas as bases privadas cadastradas, e preserva o segredo local quando presente.

```powershell
python scripts/backup_database.py --installation "C:\origem\INFinance" "C:\backups\INFinance"
```

Para restaurar, use o mesmo comando com o backup como origem e abra o aplicativo apontando `INFINANCE_DATA_DIR` para o diretório restaurado. Para voltar à versão anterior depois de uma migração, use o backup completo feito antes de abrir a versão nova. Guarde o backup em local privado e preserve a base atual para recuperar lançamentos posteriores. Os arquivos da cópia usam o formato SQLite original.

Para guardar a cópia em um único arquivo protegido por senha, use os comandos abaixo no terminal com as dependências instaladas. A restauração autentica toda a cópia antes de criar o diretório final. Guarde a senha separadamente, pois ela é necessária para restaurar. Durante a operação, o sistema usa arquivos temporários locais. O arquivo final usa AES-256-GCM com chave derivada por scrypt. [Criptografia autenticada](https://cryptography.io/en/stable/hazmat/primitives/symmetric-encryption/)

```powershell
python scripts/backup_database.py --encrypt "C:\origem\INFinance" "C:\backups\INFinance.ifbackup"
python scripts/backup_database.py --decrypt "C:\backups\INFinance.ifbackup" "C:\dados\INFinance-restaurado"
```

Consulte as evidências da revisão em [AUDIT.md](AUDIT.md) e as mudanças em [CHANGELOG.md](CHANGELOG.md).

### Operação dos espaços financeiros

- Abra **Espaços financeiros** para criar espaços de pessoa física ou jurídica. A **Área compartilhada** preserva os registros e os perfis que já existiam na instalação. Um espaço novo começa vazio. Seu titular concede ou retira acesso em **Acessos**. Cadastros, painel, relatórios e exportações usam o espaço selecionado na URL.
- Em **Contas**, informe o saldo inicial e a data a partir da qual quer acompanhar os movimentos. Vincule as entradas recebidas e despesas já pagas às contas, sem relançar saldos que já estavam incluídos no valor inicial. Transferências dentro de um espaço só movem o saldo. Em **Saldos consolidados**, o titular consegue registrar transferências entre seus próprios espaços com natureza e referência.
- Registre uma parcela ou previsão em **Compromissos**. Uma liquidação pode ser parcial e precisa indicar a conta. Use **Cartões** para registrar compras e baixar a fatura. Registre o mesmo pagamento uma vez, pela fatura ou pelo compromisso correspondente. **Contas** mostra os saldos registrados, **Compromissos** projeta valores em aberto e o **Relatório mensal** apresenta o resultado operacional legado e um quadro separado do caixa vinculado a contas.
- Em **Compromissos → Gerenciar recorrências**, informe o primeiro vencimento, o valor e a frequência. Quando você consulta a agenda, a previsão ou o painel, a regra preenche a janela de 12 meses. Encerrar uma regra cancela os vencimentos futuros sem histórico de baixa.
- Em **Orçamento**, compare o limite com despesas registradas e pagamentos operacionais da categoria. Em **Conciliação bancária**, importe um CSV UTF-8 ou OFX em BRL. Cada linha permite associar lançamentos da mesma conta e direção, com diferença de até sete dias. Informe um motivo quando a soma diferir do extrato. Importar, associar ou retirar o lote altera só a conciliação. [Especificações OFX](https://financialdataexchange.org/about-fdx/ofx-work-group/)
- Em **Contratos**, ative uma proposta aceita para gerar os recebíveis. Use **Reajustar recebíveis** para informar o novo valor e a vigência a partir de hoje. O reajuste preserva os recebíveis anteriores à vigência, os cancelados e todos os que têm histórico de pagamento. **Preparar renovação** cria uma proposta vinculada com primeiro vencimento depois do último do contrato anterior. Ative essa proposta quando for aceita. Ao encerrar um contrato, os recebíveis futuros sem baixa ativa saem da projeção.
- Em **Dívidas**, mantenha a cotação do credor separada da soma dos vencimentos. Para registrar um acordo confirmado, selecione os vencimentos substituídos e informe os valores por parcela para principal e encargos. Vencimentos com histórico de baixa ficam preservados.
- Em **Patrimônio**, cadastre os ativos externos e as obrigações que ainda não estão representados nas contas. A avaliação mais recente de cada item compõe o patrimônio estimado. Uma meta por conta de reserva acompanha os fundos já existentes nessa conta.
- Em **Carteiras de investimentos**, registre aportes e resgates na conta correspondente, com os valores brutos e os encargos em separado. Atualize a avaliação pela posição de mercado. O patrimônio soma essa posição, ajustada pelos movimentos registrados depois da avaliação.
- Em **DAS/Fator R → Controle de DAS**, registre a previsão e depois informe o valor apurado, o vencimento e a referência. Registre o pagamento no compromisso vinculado e use o mesmo cadastro para retificar o total. Se já registrou um pagamento antigo em Despesas ou em outro compromisso, confira o lançamento existente antes de dar uma nova baixa.
- Em **Alertas**, confira vencimentos em 7, 14 ou 30 dias, orçamento excedido, concentração dos recebimentos registrados e saldo projetado negativo quando houver contas cadastradas. Cada alerta mostra o valor, o período e a regra usada. Usuários com acesso de operação podem registrar uma ação, concluí-la ou ignorar o alerta.
- Em **Agenda de vencimentos**, consulte o mês ou baixe um arquivo ICS dos compromissos em aberto. O arquivo inclui lembretes para um dia antes. Importe-o em um calendário compatível para receber os lembretes. O arquivo é uma cópia do mês selecionado. Mudanças feitas depois no INFinance exigem uma nova exportação e conferência no calendário. [Padrão iCalendar](https://www.rfc-editor.org/rfc/rfc5545.html)
- No aplicativo desktop, abra **Configurações → Notificações** ou use o botão **Configurar notificações** em **Alertas e agenda**. Os lembretes exigem suporte a avisos na bandeja. Enquanto o aplicativo estiver aberto e autenticado, ele consulta o espaço exibido e avisa uma vez por dia sobre compromissos pendentes vencidos ou com vencimento até amanhã. O aviso fica genérico para preservar os dados.
- Para receber por e-mail, ative o envio na mesma tela depois de configurar o SMTP e cadastrar o e-mail da conta. O processo do INFinance verifica os espaços aos quais a conta tem acesso e envia até um lembrete genérico por dia quando há compromisso vencido ou com vencimento até amanhã. O aplicativo desktop deve estar aberto ou o servidor deve estar em execução. Em hospedagem WSGI externa, agende `python -m flask --app app send-due-reminders` no servidor usando o diretório de dados da instalação.

A migração v9 preserva os registros anteriores e acrescenta os dados de conciliação, planos de crise e carteiras. A migração guarda uma cópia anterior como `infinance-pre-v9-*.db` para a base principal e usa o identificador do espaço nas cópias privadas. Para restaurar toda a instalação, use um backup completo da mesma data para preservar permissões e transferências entre espaços.

<a id="ci-no-github-actions"></a>
## 🧪 CI no GitHub Actions

O workflow reutilizável [CI](.github/workflows/ci.yml) roda nas alterações de código e antes do empacotamento desktop. Ele compila o CSS, audita o npm e as dependências Python da aplicação e do build, verifica a compilação e executa a suíte `unittest`. A suíte cobre autenticação, permissões, cadastros, exportações, migrações, cálculos e as regras de publicação.

<a id="contribuicao-e-seguranca"></a>
## 🤝 Contribuição e segurança

- Guia de contribuição: [CONTRIBUTING.md](CONTRIBUTING.md)
- Política de segurança: [SECURITY.md](SECURITY.md)

<a id="aviso-importante"></a>
## ⚠️ Aviso importante

As simulações e projeções tributárias do INFinance são apoio à gestão.  
O fechamento fiscal/oficial deve ser validado com a contabilidade responsável.

<a id="autores"></a>
## 👥 Autores

- [Alex Brito](https://github.com/alexbritodev)
- [INformigados](https://github.com/informigados)

<a id="licenca"></a>
## 📄 Licença

Este projeto está licenciado sob a [Licença MIT](LICENSE).
