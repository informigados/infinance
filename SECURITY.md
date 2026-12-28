# Política de Segurança do INFinance 🔐

Este documento descreve como reportar vulnerabilidades e como tratamos incidentes de segurança.

## Versões suportadas

Atualmente, o projeto mantém uma linha principal em evolução contínua.

| Versão | Suporte |
| --- | --- |
| Atual (branch principal em produção) | ✅ |
| Versões antigas sem manutenção ativa | ⚠️ Limitado |

## Como reportar uma vulnerabilidade

Se você identificar uma falha de segurança:

1. **Não** abra issue pública com detalhes sensíveis.
2. Compartilhe o reporte de forma privada com o mantenedor responsável do projeto (canal interno do time/repositório).
3. Inclua as informações abaixo:
   - tipo da vulnerabilidade;
   - impacto potencial;
   - passos para reprodução;
   - evidências (payload, request/response, prints, logs);
   - sugestão de mitigação, se houver.

## O que esperar após o reporte

- Confirmação inicial de recebimento.
- Triagem técnica para classificar severidade e impacto.
- Definição de correção e priorização.
- Retorno com status até a resolução.

## Boas práticas para quem contribui

- Não remover proteções CSRF.
- Não enfraquecer cabeçalhos de segurança HTTP.
- Não expor segredos em código, logs ou commits.
- Preservar configuração de cookies de sessão e política de sessão.
- Manter `.infinance.secret`, `smtp.ini` e bancos locais fora do versionamento.

## Escopo de segurança atual do sistema

O INFinance já implementa mecanismos importantes:

- validação CSRF em rotas de escrita;
- cabeçalhos de segurança (CSP, X-Frame-Options, etc.);
- cookies com `HttpOnly`, `SameSite` e suporte a `Secure` condicional;
- chave secreta persistente com fallback local;
- autorização da Área compartilhada independente da aprovação da conta e das permissões por espaço privado;
- recursos de cadastro e recuperação com limitação de tentativas, códigos armazenados como hashes e códigos de e-mail com expiração e uso único;
- envio SMTP protegido por TLS, configuração reservada a administradores com confirmação da senha atual e redefinição local restrita ao ambiente de execução da instalação;
- lembretes por e-mail optativos, limitados à conta e aos espaços aos quais ela tem acesso. As mensagens usam texto genérico.

## Divulgação responsável

A divulgação pública de detalhes técnicos deve ocorrer **somente após** correção validada em ambiente de produção.

## Dependências da versão 1.4.1

O requisito do Pillow aceita o build oficial 13.1.0.dev0 que inclui a correção upstream e a versão estável 13.1.0 assim que estiver disponível no PyPI. O repositório adicional de wheels é exclusivo do Pillow. [Correção no Pillow](https://github.com/python-pillow/Pillow/commit/f1d7ae17507a9131ee5f7599dd045a6ef4d40e08) · [CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)
