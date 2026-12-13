# PG DDL Runner 0.5.3-rc3 — candidata de laboratório

## Mudança funcional

Reconhecimento seguro de objetos existentes deixa de exigir opções CLI:

- `CREATE TABLE` → comparação integral via `table_verify`.
- `ALTER TABLE ... ADD COLUMN` → comparação estrita via `column_verify`.
- `CREATE INDEX` e `CREATE UNIQUE INDEX` → comparação via `index_verify`.

Os antigos switches `--existing-table-policy`, `--existing-column-policy` e
`--existing-index-policy` foram removidos da CLI. Verificação é obrigatória no
`apply`; não é possível desligá-la por parâmetro. Objetos ausentes seguem o DDL
original. Divergência ou não comprovação de equivalência interrompe sem modificar
objeto existente ou confirmar checkpoint.

`--index-name-conflict-policy rename-verified` continua opcional e separado:
por padrão há interrupção se o nome solicitado pertencer a índice de outra tabela.
`CREATE SEQUENCE` não foi incluído na equivalência automática porque sua
segurança depende do estado da sequência e de seus consumidores.

## Segurança preservada

- Nenhum `IF NOT EXISTS` indiscriminado, nenhuma conversão ou truncamento.
- `ALTER COLUMN TYPE` do fornecedor segue executável, sem ignorar o SQL.
- A mesma transação registra o reconhecimento automático e checkpoint.
- Hash do arquivo, sequência de comandos, esquema de histórico e retomada intactos.
- `ack` manual continua disponível mediante verificação e justificativa.

## Homologação

Teste de unidade não substitui teste em PostgreSQL real. Fazer backup, executar
em clone e usar `--max-steps 1` para o primeiro caso de equivalência.

```bash
./pgddl apply -H localhost -p 15777 -U postgres -d erp \
  --dependency-policy rebuild-views \
  --view-interface-policy verified-union \
  --max-steps 1 /software/comandos-golf-508.ddl
```

Não publicar como estável sem homologação em PostgreSQL real.
