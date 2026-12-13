# PG DDL Runner 0.5.3-rc2 — laboratório

**Status:** candidata para testes. Não homologada em PostgreSQL real e não publicada em `main`.

## Criação de tabela já existente — SQLSTATE 42P07

Nova opção de `apply`: `--existing-table-policy verify`. O padrão permanece `stop`.

- Quando a tabela **não existe**, o comando `CREATE TABLE` do DDL é executado normalmente.
- Quando a tabela **já existe**, o runner adquire `ACCESS EXCLUSIVE` (NOWAIT por padrão), consulta o catálogo e compara **exatamente** a lista de colunas, nomes, **ordem**, tipo completo (precisão e escala), nulabilidade e atributos relevantes.
- Somente `CREATE TABLE` simples, composto de colunas de tipos integrados e `NOT NULL` opcional, pode ser reconhecido. `DEFAULT`, `SERIAL`, `GENERATED`, constraints inline, tabelas particionadas, herança ou estruturas complexas exigem revisão manual.
- Rejeita índice, constraint, trigger, regra, política, ACL, proprietário, tablespace, método ou configuração extraordinários; coluna removida, coluna extra e diferenças de precisão bloqueiam.
- Qualquer alteração de estrutura inconclusiva é **fatal para o reconhecimento**. O runner **não** executa DROP, ALTER, UPDATE, casts ou reconstrução de tabela para corrigir diferenças.
- Equivalência comprovada é registrada como `acknowledged` automático, com hash do passo, evidências e checkpoint na **mesma transação** da leitura protegida por lock.
- O relatório e o status distinguem tabela equivalente reconhecida de `ack` manual.
- Mensagens SQLSTATE `42P07` agora diferenciam CREATE TABLE, CREATE INDEX e CREATE SEQUENCE.

## Teste controlado (somente banco clonado)

```sh
./pgddl apply -H localhost -p 15777 -U postgres -d erp \
  --dependency-policy rebuild-views \
  --view-interface-policy verified-union \
  --existing-column-policy verify \
  --existing-index-policy verify \
  --existing-table-policy verify \
  --max-steps 1 \
  /software/comandos-golf-508.ddl
```

A execução confirma **um** passo novo. Não é dry-run: quando o objeto ainda não existe, o SQL original é executado. Use o mesmo DDL e os mesmos parâmetros de conexão da execução iniciada.

Quando a tabela do passo 18 já possui índices, constraints, triggers, ACL, proprietário divergente ou colunas adicionais, a verificação interrompe. Isso é intencional: compare os metadados e, se adequado, recorra a `ack` manual documentado, sem exclusão nem conversão de dados.

## Limites e segurança

- Testes automatizados com catálogo simulado; é necessária homologação em PostgreSQL real.
- Sem mudanças no formato do DDL, no hash, no esquema de histórico e nos checkpoints antigos.
- Verificação evita repetição de criação, **não** certifica a correção funcional dos dados existentes.
- `--existing-table-policy` não modifica o comportamento dos comandos `ALTER TABLE ... ALTER COLUMN TYPE`.
