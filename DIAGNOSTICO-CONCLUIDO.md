# Diagnóstico concluído — PostgreSQL 15.20, passo 1167

Arquivos avaliados: views.json, validation-step-1167-view-001.json e restore-views.sql.
O JSON do diagnóstico foi localizado: a gravação ocorreu e o rollback PostgreSQL não o apagou.

## Resultado real do arquivo

- Banco erp, passo 1167: ALTER TABLE movprodd1213 ALTER COLUMN Mprd_PisCofinsEntTransacao TYPE VARCHAR(16).
- View comum `public.movprodd13`, owner `erp`, formada por UNION ALL de 12 tabelas mensais.
- 125 colunas antes/depois, com divergência apenas na coluna 75 `mprd_piscofinsenttransacao`.
- Mesmo tipo base (OID 1043), mas `atttypmod=-1` -> `atttypmod=20` (VARCHAR(16)).
- 28 entradas de ACL, idênticas antes e depois; zero opções ou issues; definição SQL sem divergências registradas.
- `restore-views.sql` é contingência para views ausentes; NÃO execute após rollback bem-sucedido.

## Exceção implementada na variante experimental

Por padrão, o runner mantém a recusa e o rollback. `--allow-view-varchar-bound public.movprodd13.mprd_piscofinsenttransacao` com `--dependency-policy rebuild-views` permite apenas essa transição, caso as demais propriedades permaneçam idênticas. Grava aviso e arquivo JSON de autorização dentro do backup. Não equivale a garantia de compatibilidade com aplicações consumidoras. Requer teste em clone do PostgreSQL 15 antes de produção.
