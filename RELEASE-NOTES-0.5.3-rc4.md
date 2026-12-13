# PG DDL Runner 0.5.3-rc4 — dry-run com preflight estrito

## Objetivo

Identificar preventivamente objetos existentes numa base que pode ter recebido
parte ou toda uma DDL, mesmo sem histórico de execução (ex.: restauração ZFS).

## Alterações

- O `dry-run` chama os **mesmos verificadores do `apply`** para colunas
  `ADD COLUMN`, tabelas `CREATE TABLE` e índices simples `CREATE INDEX`.
- Sequência já existente recebe `REVISAO_MANUAL`; o estado mutável não é
  tratado como equivalente automaticamente.
- Status `EQUIVALENTE`, `DIVERGENTE`, `NAO_COMPROVAVEL`, `REVISAO_MANUAL` por
  comando, contadores, primeiro bloqueio provável e `--verbose` integral.
- Redução de ruído: por padrão mostra no máximo 40 avisos detalhados de
  equivalência/preflight e 50 avisos estruturais; o resumo inclui todos.
- Todo o `dry-run` roda em transação `REPEATABLE READ, READ ONLY`. Nenhuma
  mudança de catálogo, histórico ou dado. `--locks-only` continua sendo
  exclusivamente diagnóstico de locks.
- Sem alterações nas políticas de `apply`, parser, manifesto, SHA-256,
  checkpoints, formatos da tabela `_pgddl_runner` ou scripts de instalação.

## Limites e segurança

O preflight **não simula** a execução sequencial dos comandos, não verifica
conteúdo real dos registros, nem prova que um DDL já foi totalmente aplicado.
Uma tabela que evoluiu após sua criação pode divergir da definição inicial;
jamais é omitida automaticamente por isso. A verificação do `apply` continua
transacional, com proteção por locks conforme a operação. `ALTER COLUMN TYPE`
continua exigindo auditoria própria de perda/corte de valores.

Código de saída 4 = alertas (não uma falha ao executar DDL). `--max-steps`
limita a abrangência do exame. São necessários testes em PostgreSQL de
laboratório antes de homologar a candidata como estável.
