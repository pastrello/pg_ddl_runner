# Guia de solução de problemas — PG DDL Runner 0.5.3-rc6

Aplique essas orientações **antes** de usar `ack` ou alterar qualquer estrutura
manualmente. Mensagens do PostgreSQL são evidências, não autorização para bypass.
Conserve o DDL fornecido pelo fabricante **sem edições** e use sempre a mesma
identidade de migração (`--migration-id` se originalmente informado).

## 1. `23505`: erro ao criar índice UNIQUE

**Causa:** há dados duplicados ou outra violação da regra de unicidade.
O runner não substitui automaticamente `UNIQUE` por índice comum: isso muda uma
regra de integridade do negócio.

**Procedimento:** investigue os valores repetidos com SQL somente leitura. Em um
**laboratório**, se tiver autorização funcional para abandonar a unicidade,
crie um índice comum deliberadamente, confira sua estrutura e use `ack` com
justificativa explícita. Em produção, corrija a causa dos dados ou obtenha
aprovação antes de qualquer exceção.

## 2. `42701`: coluna já existe

`ALTER TABLE ... ADD COLUMN` cria uma coluna. **Se a coluna já existe, o apply
PARA mesmo quando tipo, precisão e restrições são idênticos.** O dry-run alerta
e explica se a estrutura parece equivalente ou divergente. Não há `IF NOT
EXISTS`, conversão de tipo, redução de tamanho nem checkpoint automático.
Confirme se o banco já recebeu o DDL. O `ack` só é permitido após revisão
independente, com justificativa; prefira restaurar o clone pré-atualização.

## 3. `42P07`: tabela, sequência ou índice já existe

Se o nome do objeto já existe, **o apply PARA independentemente da equivalência**.
Isso inclui CREATE TABLE, CREATE INDEX, CREATE UNIQUE INDEX e CREATE SEQUENCE.
O runner não renomeia índices automaticamente nesta versão.

O `dry-run --verbose` informa os passos e, quando suportado, compara a definição
existente para ajudar no diagnóstico. Não confunda equivalência com autorização
para pular uma etapa. Se o banco já passou por essa atualização, restaure uma
cópia anterior ou faça uma reconciliação manual documentada; não apague objetos
nem altere dados apenas para fazer a migração avançar.

## 4. View `UNION ALL` divergiu após `ALTER COLUMN TYPE`

**Sintoma:** `DEPENDENCY STOP` com `VARCHAR [typmod=-1] -> VARCHAR(N)`.

`--dependency-policy rebuild-views --view-interface-policy verified-union`
permite apenas normalizações comprovadas entre tabelas de origem de um
`UNION ALL` simples. Views com SQL fora da gramática segura, dependências ou
metadados diferentes continuam exigindo revisão manual. JSONs de diagnóstico
são gravados em diretório privado fora da transação de rollback.

Nunca execute `restore-views.sql` apenas porque uma tentativa de reconstrução
falhou: em condições normais o rollback já preservou as views originais.

## 4.1. Dependências em views materializadas

Desde a rc6, `rebuild-views` é o padrão. Uma MATERIALIZED VIEW **sem dados**,
sem índices ou metadados especiais, pode ser reconstruída transacionalmente
com `WITH NO DATA`, com log `AGUARDE: recriando VIEW MATERIALIZADA`.

Uma MATERIALIZED VIEW **populada** bloqueia a atualização **antes do DROP**:
recriá-la com `WITH DATA` produziria novo conteúdo e poderia alterar dados
materializados. O programa não promete `REFRESH`, não elimina índices e não
concede ACK automaticamente. Use `dependencies` e a captura JSON para preparar
um plano de recriação controlada e validada por quem conhece a aplicação.

A mensagem `AGUARDE` só é mostrada quando uma recriação segura efetivamente
começa; uma materializada populada mostra mensagem explícita de bloqueio.

## 5. SSL EOF, SIGKILL, reinício ou erro de conexão

**Sintoma:** `consuming input failed: SSL error: unexpected eof while reading`.

**Procedimento:** confira logs do PostgreSQL e do kernel no instante do erro,
procure OOM, `SIGKILL`, falhas de rede ou reinício. Depois consulte o `status`
para verificar o checkpoint real. Não use `ack` e não repita o DDL cegamente:
o estado do COMMIT pode ser desconhecido para o cliente.

## 6. Locks (`55P03`/`40P01`)

**Causa:** timeout de aquisição de lock ou deadlock.

Inspecione sessões bloqueadoras e faça manutenção em janela apropriada.
`--lock-policy retry` cobre somente pré-locks que o runner consegue repetir
seguramente; não repete automaticamente uma transação com resultado incerto.

## 7. `ack` manual

O `ack` marca um passo como reconhecido **sem executar seu SQL**. Só use após
comprovar um efeito equivalente ou aprovar explicitamente a omissão. Isso fica
documentado no histórico e aparece no relatório. Não use para silenciar erros
de conexão, de catálogo, de permissão ou de integridade sem análise.

## 8. Retomada e relatório

```bash
./pgddl status /caminho/atualizacao.ddl -d erp -U postgres --history
./pgddl report /caminho/atualizacao.ddl -d erp -U postgres --validate
./pgddl apply /caminho/atualizacao.ddl -d erp -U postgres --max-steps 1
```

Acrescente host, porta e políticas originalmente selecionados, conforme o
ambiente. Em Windows, use `pgddl.cmd`. `--max-steps 1` limita a um novo passo
confirmado, mas **não é simulação**: o banco pode ser modificado.

**Para escalar o problema:** envie o trecho do log contendo passo, SQLSTATE,
SQL, horário, saída de `status`, definição do objeto (`pg_get_indexdef` ou
`pg_get_viewdef`) e logs do servidor no mesmo período. Não divulgue senhas,
tokens nem dumps com dados pessoais.

### 42P07 no CREATE TABLE (ex.: movgerpendfinc)

A tabela preexistente bloqueia o `apply`, mesmo com todas as colunas iguais.
Inspecione com `\d+ public.movgerpendfinc` no `psql` ou use `pg_dump
--schema-only -t public.movgerpendfinc`. Isso não altera dados. Para repetir
uma migração, restaure um clone anterior ao DDL; não exclua a tabela para
forçar a execução. `ack` exige justificativa e prova independentes.

## Prevenir falhas no `apply`: preflight do `dry-run` (RC5)

```bash
./pgddl dry-run /software/comandos-golf-508.ddl \
  -H localhost -p 15777 -U postgres -d erp
```

Sem histórico, examina desde o primeiro passo; com histórico, examina os
pendentes. **Qualquer CREATE ou ADD COLUMN existente é bloqueio do `apply`**,
inclusive `PREFLIGHT EQUIVALENTE`. Outras classificações (`DIVERGENTE`,
`NAO_COMPROVAVEL`, `REVISAO_MANUAL`) servem ao diagnóstico, não mudam o bloqueio.
O primeiro bloqueio provável é destacado. Use `--verbose` para todos os itens;
`--locks-only` desativa intencionalmente esse diagnóstico de objetos.

O dry-run não executa nem simula sequencialmente o arquivo. Uma tabela com
índices adicionados posteriormente pode parecer diferente do CREATE original,
mas isso não prova corrupção. A saída 4 significa alertas.
