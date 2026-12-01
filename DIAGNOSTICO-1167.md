# Build de diagnóstico 0.5.1-diag1 — passo 1167 (PostgreSQL 15)

Esta é uma versão para **laboratório**, derivada da fonte Windows/Linux 0.5.1. Preserva a política conservadora de comparação de views e **não libera** a operação que a versão atual recusou. Não houve homologação com um PostgreSQL real neste ambiente.

## Evidências da análise

- Passo 1167 (linha 1309 do `comandos-golf-508.ddl`): `ALTER TABLE movprodd1213 ALTER COLUMN Mprd_PisCofinsEntTransacao TYPE VARCHAR(16)`.
- O DDL tem alterações anteriores nas tabelas de janeiro a novembro de 2013 (passos 56,157,...1066) para o mesmo VARCHAR(16).
- No dump PostgreSQL 15.18, as 12 tabelas de 2013 começam com VARCHAR(12) e a view `public.movprodd13` usa `UNION ALL` entre as 12 tabelas.
- Hipótese principal: view tipmod antigo `-1` (VARCHAR sem limite) -> novo `20` (`VARCHAR(16)`), devido à uniformização dos tipos das colunas após o último ALTER. A função `interface_ok` original reprova exatamente isso, confirmado por teste local. A causa exata no banco precisa ser verificada pelo novo diagnóstico.

## Novos diagnósticos

Ao reconstruir views, uma discrepância agora gera um log `VIEW DIVERGÊNCIAS` explicando campos divergentes, sem expor SQL integral. Um arquivo `validation-step-1167-view-001.json` no backup de views contém comparação de colunas, ACLs, opções e diffs limitados de definição para análise. O arquivo é persistido fora da transação DDL, com modo 0600 em Linux. **O rollback e o checkpoint permanecem inalterados**.

## Uso em clone / banco de teste

```bash
./pgddl apply /software/comandos-golf-508.ddl -H localhost -p 5333 -U postgres -d erp --dependency-policy rebuild-views
```

Manter o **mesmo arquivo original** e os parâmetros de identidade de migração (não renomear ou editar seu DDL). Após a parada, examine o log e apenas o JSON novo no diretório do backup; não compartilhe dumps completos nem credenciais. Não reaplicar as etapas anteriores manualmente, não usar `ack` para ignorar a falha, e não desabilitar a validação de views.

## Próxima correção

Se o diagnóstico comprovar que a única diferença é a transição controlada VARCHAR sem limite -> VARCHAR(16), poderá ser estudada uma aceitação específica, com aviso de mudança do contrato da view e confirmação de compatibilidade de seus consumidores. **Este build não a autoriza automaticamente**.
