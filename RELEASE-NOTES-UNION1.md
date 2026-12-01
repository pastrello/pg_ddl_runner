# PG DDL Runner 0.5.1-union1 — release experimental

## Motivo

Views anuais com UNION ALL de tabelas mensais podem mudar o metadado da coluna
resultante de VARCHAR sem limite (`typmod=-1`) para VARCHAR(16) (`typmod=20`)
quando a última origem passa para VARCHAR(16). Os passos 1167 e 2236 do
manifesto Golf evidenciaram o padrão; o primeiro foi validado em PostgreSQL
15.20 mediante autorização **manual**, não mediante a política automática.

## Interface

`--view-interface-policy strict|verified-union` (strict por padrão).
`verified-union` exige `--dependency-policy rebuild-views`. Não altera a
identidade da migração, checkpoints, ordem do DDL ou arquivo original.

## Proteções

- Análise estritamente limitada a SELECT de referências diretas de colunas e
  FROM schema.tabela, ligados por UNION ALL. Não é parser SQL universal.
- SQL que não pertença ao subconjunto é recusado sem fallback permissivo.
- Para cada origem, valida OID do tipo, typmod, collation e relkind=r
  no catálogo PostgreSQL, na transação do passo.
- Confirma relação e coluna do comando DDL e tipo solicitado; recusa alteração
  em qualquer outro metadado da view.
- Materialized views e casos de herança/partições continuam bloqueados.
- Registra JSON privado com as origens comprovadas e autorização aplicada.
- Qualquer falha retorna ao rollback da transação e preservação do checkpoint.

## Testes e status

- 65/65 testes unitários locais em Linux, incluindo regressão da CLI,
  integração simulada de reconstrução, casos negativos e prova de catálogo.
- Reconhecimento local da definição real de 2013 fornecida pelo usuário:
  12 ramos, 125 colunas, coluna afetada na posição 75; prova simulada de
  catálogo com 12 origens VARCHAR(16). Os arquivos reais não são distribuídos.
- Não houve execução deste pacote com PostgreSQL 15.20 nem homologação Windows.

## Teste recomendado em clone

```bash
./pgddl apply /software/comandos-golf-508.ddl -H localhost -p 5333 -U postgres -d erp \
  --dependency-policy rebuild-views \
  --view-interface-policy verified-union \
  --max-steps 1
```

A clonagem deve incluir o histórico de checkpoints; caso contrário o primeiro
comando executado não será o passo 2236. A opção `--max-steps 1` limita a um
novo passo confirmado, mas ele altera o banco se tiver sucesso.
