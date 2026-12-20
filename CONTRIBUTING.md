# Contribuindo com o INFinance 🤝

Obrigado por contribuir com o projeto.

Este documento define o fluxo recomendado para manter qualidade, segurança e consistência do sistema.

## Sumário

- [Como começar](#como-comecar)
- [Tipos de contribuição](#tipos-de-contribuicao)
- [Padrões técnicos](#padroes-tecnicos)
- [Checklist antes de abrir PR](#checklist-antes-de-abrir-pr)
- [Diretrizes de Pull Request](#diretrizes-de-pull-request)

<a id="como-comecar"></a>
## 🚀 Como começar 

1. Faça um fork do projeto (ou use branch de feature no repositório principal).
2. Crie uma branch descritiva:
   - `feat/nome-da-feature`
   - `fix/nome-do-bug`
   - `docs/nome-da-documentacao`
3. Execute o ambiente local:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Ou no Windows, via script automatizado:

```bat
infinance.bat
```

<a id="tipos-de-contribuicao"></a>
## 🧩 Tipos de contribuição 

- Correções de bugs.
- Melhorias de UX/UI responsiva.
- Refino de regras fiscais e simulações.
- Melhorias de segurança.
- Evolução de exportações e relatórios.
- Ajustes de documentação.

<a id="padroes-tecnicos"></a>
## 🧱 Padrões técnicos 

- Backend em Flask deve manter foco em clareza e previsibilidade.
- Evite duplicação de lógica de negócio.
- Preserve compatibilidade com banco SQLite atual (`infinance.db`).
- Em formulários POST, mantenha proteção CSRF.
- Em alterações visuais, reutilize os estilos de `static/app.css`, os componentes de `templates/ui.html` e os ícones de `templates/icon_sprite.html`. Confira os dois temas.
- Mantenha textos e rótulos em **português do Brasil**.

<a id="checklist-antes-de-abrir-pr"></a>
## ✅ Checklist antes de abrir PR 

- [ ] O sistema sobe localmente sem erro.
- [ ] Fluxos principais testados manualmente:
  - [ ] Dashboard
  - [ ] Empresa
  - [ ] Clientes
  - [ ] Serviços
  - [ ] Entradas
  - [ ] Despesas
  - [ ] Relatório mensal
  - [ ] DAS/Fator R
  - [ ] Simulador
- [ ] Exportações validadas (CSV/XLSX/TXT/PDF) para a área alterada.
- [ ] Telas alteradas conferidas por teclado, nos dois temas, em desktop e em telas estreitas a partir de 320 px.
- [ ] Segurança preservada (CSRF, headers, sessão).
- [ ] `README.md` e `CHANGELOG.md` atualizados quando houver mudanças para quem usa o sistema.

<a id="diretrizes-de-pull-request"></a>
## 📌 Diretrizes de Pull Request 

Inclua no PR:

- Contexto do problema.
- O que foi alterado.
- Evidências (prints, logs ou passos de reprodução).
- Riscos e impactos.
- Passo a passo de validação.

Modelo recomendado:

```md
## Contexto
...

## Alterações
...

## Como validar
1. ...
2. ...

## Riscos
...
```

---

Contribuições que elevem segurança, confiabilidade e experiência do usuário têm prioridade. 💚
