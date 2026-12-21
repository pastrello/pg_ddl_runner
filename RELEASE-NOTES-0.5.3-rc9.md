# PG DDL Runner 0.5.3-rc9 — candidata (não promovida à main)

## Motivo

O arquivo do fornecedor `parana-comandos-erp-509.ddl` (429 comandos)
contém nove instruções válidas no PostgreSQL 13 que a RC8 rejeitava:
- 1 × `ALTER TABLE ... ALTER COLUMN ... SET NOT NULL`;
- 4 × `ALTER TABLE ... ALTER COLUMN ... DROP DEFAULT`;
- 4 × `ALTER TABLE ... ALTER COLUMN ... DROP NOT NULL`.

A implementação aceita **somente essas três formas simples**, por instrução,
com qualificadores de tabela/coluna (aspas e `ONLY`) já suportados pelo runner.
Não aceita `IF EXISTS`, ações compostas, `SET DEFAULT`, `NOT VALID` ou
SQL arbitrário. **O DDL original não deve ser alterado.**

## Comportamento

- `plan`: reconhece as nove instruções e preserva a numeração e o SHA-256
  de `parana-comandos-erp-509.ddl`.
- `dry-run`: leitura de catálogos, sem executar DDL, sem `LOCK TABLE` ou
  varreduras das linhas do usuário. Informa estado `NOT NULL`, presença de
  `DEFAULT`, coluna inexistente, chave primária impeditiva e risco de
  `ACCESS EXCLUSIVE`. **Não comprova ausência de valores NULL**.
- `apply`: executa o SQL original, com a transação/checkpoint por passo
  existentes. Para `SET NOT NULL`, pode haver verificação dos registros
  e falha se surgirem valores `NULL` na tabela. `DROP NOT NULL` não é
  permitido para coluna que integra uma chave primária.
- `--lock-policy`: continua respeitando o padrão `nowait` e limite de
  `lock_timeout`; novas operações recebem classificação de lock
  `ACCESS EXCLUSIVE`. `--max-steps 1` **executa um comando real**.
- Restrições anteriores: `CREATE`/ `ADD COLUMN` existentes bloqueiam;
  reconstrução de views suportadas, SHA de arquivo, `ack` manual,
  checkpoint e restauração permanecem inalterados.
- `standard_conforming_strings` do servidor não é modificado globalmente.
  O parser continua rejeitando barras invertidas não suportadas.

## Validação nesta candidata

- **149 testes unitários** aprovados (141 anteriores + 8 novos).
- `plan` completo do `parana-comandos-erp-509.ddl`: **429/429 comandos**.
- `plan` de DDLs anteriores: Paraná 5.08 (2025), Golf 5.08 (5046)
  e ERP 5.09.10 (4735) sem regressão de reconhecimento.
- Sem conexão ao banco PostgreSQL do usuário: **não existe homologação
  de `apply` ou de `dry-run` real na base** nesta etapa.

## Instalação da branch de testes

```bash
git clone https://github.com/pastrello/pg_ddl_runner.git
cd pg_ddl_runner
git switch feat/rc9-alter-column-nullability
bash ./install.sh
./pgddl --version
./pgddl plan /caminho/parana-comandos-erp-509.ddl
./pgddl dry-run --verbose -H localhost -p 15777 -U postgres -d erp /caminho/parana-comandos-erp-509.ddl
```

O comando `dry-run` pode terminar com **código 4** por alertas
estruturais — isso não equivale a erro de sintaxe. Revise o log e os
impedimentos antes de avaliar `apply`. Use clone/snapshot; não execute
`apply` diretamente em produção.
