# PG DDL Runner 0.5.3-rc5 — política universal de criação

Decisão: um comando CREATE ou ADD COLUMN é válido apenas quando cria um objeto
que ainda não existe. `dry-run` alerta para qualquer colisão e `apply` bloqueia,
inclusive para objetos equivalentes. A comparação do preflight permanece
informativa; jamais é autorização automática para omitir o DDL.

- `CREATE TABLE`, `CREATE INDEX`, `CREATE UNIQUE INDEX`, `CREATE SEQUENCE` e
  `ALTER TABLE ... ADD COLUMN`: verificam nome/coluna ocupado antes do DDL;
  nenhuma confirmação automática ou modificação do objeto existente.
- `ALTER COLUMN TYPE` e `ALTER SEQUENCE RESTART`: execução normal do DDL,
  mantendo as políticas de segurança existentes e exigência de revisão de dados.
- Removido da CLI o bypass `--index-name-conflict-policy rename-verified`.
  Não alterar nem renomear índice preexistente automaticamente.
- `dry-run` emite WARNING para objeto existente equivalente; o primeiro
  bloqueio provável passa a incluir os equivalentes.
- `ack` permanece exclusivamente explícito, manual e auditado.
- Histórico de reconhecimentos automáticos de RCs anteriores continua legível;
  checkpoints já gravados não são reescritos.

Apenas testes locais e simulações de catálogo foram executados; homologar em
PostgreSQL real antes de publicar na main. O DDL original mantém seu SHA-256.
