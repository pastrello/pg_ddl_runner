# PG DDL Runner 0.5.3-rc7 — resumo final orientado aos bloqueios do apply

- Adicionado quadro final **DRY RUN: IMPEDIMENTOS PARA APPLY**, após os outros
  resumos, restrito a impedimentos identificados ou potenciais.
- `CREATE TABLE`, `CREATE INDEX`, `CREATE UNIQUE INDEX`, `CREATE SEQUENCE`,
  `ALTER TABLE ... ADD COLUMN` com objetos já existentes aparecem como
  bloqueio certo **na fotografia do catálogo**, mesmo quando equivalentes.
- Alvos/colunas ausentes, relkind incompatível, criação repetida dentro do DDL,
  locks observados e dependências com materialized view populada aparecem em
  grupo separado de **potenciais impedimentos**.
- Contadores por causa, passo, linha, objeto e justificativa, ordenados por passo.
  Default: até 20 exemplos por legibilidade; `--verbose` mostra todos.
- Avisos de desempenho, alterações de tipos previstas e views comuns
  reconstruíveis permanecem no diagnóstico detalhado, não no quadro operacional.
- Sem mudanças no `apply`, política de criação, histórico, checkpoint, locks ou
  segurança dos dados. Sem novas consultas SQL; pré-análise somente leitura.
- Não publicado no GitHub; requer homologação de integração com PostgreSQL.
