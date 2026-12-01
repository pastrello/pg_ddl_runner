# PG DDL Runner 0.5.1-union2 — extensão experimental de UNION ALL

## Caso observado

No passo 3027 do DDL Golf em PostgreSQL 15.20, a view
`public.movprodd_2024` recusou a autorização `verified-union` porque a
variante union1 reconhecia somente referências `tabela.coluna` sem alias e
sem coluna literal. O diagnóstico fornecido mostrou **uma única divergência
em 168 colunas** (`mprd_piscofinsenttransacao`, VARCHAR typmod -1 -> 20),
ACL e opções idênticas, nenhuma outra mudança de definição.

A definição de 2024 no dump enviado contém 12 SELECTs com aliases de tabela
(a,b,c,...,m) e a última projeção de cada ramo tem a forma
`'movproddMM24'::text AS optional`.

## Mudança

`union_validator.parse_simple_union_all` agora aceita aliases de tabela
ligados rigorosamente aos qualificadores SELECT e uma coluna literal final
`'nome_tabela'::text AS optional`, cuja constante deve ser exatamente o nome
da origem. Continua vedado: JOIN, WHERE, casts nas colunas de dados, funções,
subconsultas, expressão literal intermediária, comentários ou SQL residual.
A coluna modificada pelo DDL deve ser referência direta em todos os ramos.
O catálogo PostgreSQL continua confirmando, após DDL e antes do commit, tipo,
comprimento, collation, origem e tabela alterada. A validação de toda a
interface, privilégios, SQL original e outras propriedades continua ativa.

## Homologação

69/69 testes unitários, incluindo cenários negativos, executados em Linux; parser conferido
localmente contra a definição real de 2024 e uma prova simulada de catálogo.
**Não foi executado contra o PostgreSQL 15.20 real nem homologado em Windows.**
Política padrão: strict. Uso de verified-union requer autorização explícita
na linha de comando e --dependency-policy rebuild-views.

## Teste recomendado (somente clone)

```bash
./pgddl apply /software/comandos-golf-508.ddl \
  -H localhost -p 5333 -U postgres -d erp \
  --dependency-policy rebuild-views \
  --view-interface-policy verified-union \
  --max-steps 1
```

O comando pode modificar o banco de testes ao confirmar o passo. A numeração
3027 só se mantém se os checkpoints e a identidade de migração tiverem sido
preservados. Não reexecutar restore-views.sql após rollback íntegro.
