# PG DDL Runner 0.5.1-index1 — reconhecimento de índices equivalentes

Base: `0.5.1-union2`. Variante experimental para homologação; não publicada no GitHub.

## Caso motivador

DDL Golf, passo 4822/5046, linha 5731:

```sql
CREATE INDEX tgr_grouping_code_idx ON bank_transaction_group_rules(tgr_grouping_code);
```

O PostgreSQL retornou SQLSTATE 42P07 (`relation ... already exists`). Não basta adicionar `IF NOT EXISTS` nem confirmar o passo sem validar a definição, porque o nome poderia pertencer a outro objeto, índice com outras colunas, índice inválido ou índice com opção diferente.

## Nova política de execução

`--existing-index-policy verify` permite confirmar um comando `CREATE [UNIQUE] INDEX` sem o executar novamente **somente quando o catálogo prova equivalência estrutural**.

Padrão: `--existing-index-policy stop`, sem alteração do comportamento anterior.

Verificações realizadas no catálogo PostgreSQL, dentro da transação do checkpoint:

- SQL original interpretável por uma gramática **intencionalmente limitada**: `CREATE [UNIQUE] INDEX nome ON [schema.]tabela ([coluna, ...])`, com `USING btree` opcional.
- Nome e schema da relação existente, e pertencimento à tabela correta.
- Tabela comum e índice comum permanente; índice válido, pronto e ativo.
- Mesma quantidade, nomes e ordem das colunas-chave; nenhuma coluna INCLUDE.
- Mesmo atributo de unicidade; nenhum `NULLS NOT DISTINCT` ou índice de constraint.
- Método B-tree; sem expressões, predicado WHERE, collation/opclass personalizados, opções DESC/NULLS FIRST, opções de armazenamento ou tablespace explicitamente diferente do padrão.
- Bloqueio SHARE na tabela antes da comparação e até o registro transacional (NOWAIT/retry seguem política já existente; `wait` usa SHARE com timeout configurado).

Se não existir índice homônimo, **o comando original será executado normalmente**. Se o nome existir, mas qualquer critério divergir, o runner interrompe, sem confirmar checkpoint. Se o SQL for complexo ou não reconhecido, permanece a execução original, inclusive com a possibilidade de erro 42P07.

### Registro e relatório

Em caso de equivalência, o comando não é executado novamente e o checkpoint é registrado no modo existente `acknowledged`, com `detail.automatic_verified_index=true`, evidências do catálogo, SHA do passo e SQL original. Isso preserva o esquema de histórico existente sem executar migrações de constraint. `status` e `report` **separam os reconhecimentos automáticos dos `ack` manuais**. Ao final ou em pausa, o log inclui um resumo dos índices equivalentes reconhecidos nesta execução.

A auditoria distingue a equivalência do fato de ter sido criado pelo runner. O índice é comparado estruturalmente, não byte a byte; isso não certifica desempenho, ausência de corrupção física, disponibilidade do objeto no futuro ou equivalência com SQL avançado.

## Teste de homologação no passo 4822

```bash
./pgddl apply -H localhost -p 5333 -U postgres -d erp \
  --dependency-policy rebuild-views \
  --view-interface-policy verified-union \
  --existing-index-policy verify \
  --max-steps 1 \
  /software/comandos-golf-508.ddl
```

Atenção: `--max-steps 1` limita a um novo passo confirmado; esse passo pode alterar o banco caso o índice não exista. Confirme o estado do banco e os checkpoints antes da execução.

Se o índice atual for equivalente, o log deve emitir `ÍNDICE JÁ EXISTENTE EQUIVALENTE` e confirmar o passo 4822, sem recriar o objeto. Uma definição divergente deve interromper a migração, sem criar checkpoint.

## Limitações

- Sem integração PostgreSQL real neste ambiente de desenvolvimento: testes unitários e inspeção do DDL original realizados localmente.
- O modo `verify` é explícito, não habilitado por padrão.
- SQL avançado, índices de expressão, parciais, particionados, collations/opclasses personalizadas, opções DESC/INCLUDE e índices inválidos não são ignorados automaticamente.
- A comparação estrutural não prova equivalência funcional em todos os casos e não substitui a homologação do ERP.
- O histórico existente de `ack` manual não é alterado.
