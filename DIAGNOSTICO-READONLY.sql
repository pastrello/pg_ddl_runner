-- Conferência SOMENTE LEITURA da coluna afetada no PostgreSQL 15.
-- Execute conectado ao banco ERP correto. Não altera tabelas nem checkpoints.
BEGIN READ ONLY;
SELECT current_database(), current_setting('server_version') AS versao;
SELECT c.relname AS objeto, c.relkind, a.attname AS coluna,
       pg_catalog.format_type(a.atttypid,a.atttypmod) AS tipo,
       a.atttypmod AS typmod
FROM pg_catalog.pg_attribute a
JOIN pg_catalog.pg_class c ON c.oid=a.attrelid
JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public'
  AND a.attname='mprd_piscofinsenttransacao'
  AND NOT a.attisdropped
  AND (c.relname='movprodd13' OR
       (c.relkind='r' AND c.relname LIKE 'movprodd__13'))
ORDER BY c.relname;
ROLLBACK;
