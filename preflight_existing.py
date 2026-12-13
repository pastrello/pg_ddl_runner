"""Read-only preflight of objects created by migration steps.

Uses the *same* fail-closed catalog verifiers as apply. This is an advisory
snapshot; ALL existing creation targets block apply regardless of equivalence.
"""
from dataclasses import dataclass
from types import SimpleNamespace
import re

import column_verify
import creation_guard
import index_verify
import table_verify


@dataclass(frozen=True)
class Finding:
    status: str  # EQUIVALENTE | DIVERGENTE | NAO_COMPROVAVEL | REVISAO_MANUAL
    object_name: str
    explanation: str

    @property
    def blocking(self):
        return True  # CREATE/ADD existente sempre bloqueia o apply, mesmo equivalente


def inspect(conn, step, schema, info, columns=None):
    """Check a *currently present* creation target, without any DDL or locks.

    ``columns`` is the cached map returned by structural_snapshot(). Do not
    query expensive per-column verifiers for columns that do not exist.
    Return None if no already-existing object is evidenced.
    """
    kind = step.kind
    if kind == 'CREATE VIEW' and info is not None:
        # CREATE VIEW jamais recebe aceite automático, mesmo com SQL idêntico.
        match=re.match(r'^CREATE\s+VIEW\s+(?P<name>(?:[A-Za-z_][A-Za-z_0-9]*|"(?:[^"]|"")+")(?:\s*\.\s*(?:[A-Za-z_][A-Za-z_0-9]*|"(?:[^"]|"")+"))?)\s+AS\s+', step.sql, re.I)
        label=match['name'] if match else 'CREATE VIEW'
        if info[1] != 'v':
            return Finding('DIVERGENTE',label, f'nome já ocupado por relkind={info[1]}, não por VIEW')
        return Finding('REVISAO_MANUAL',label, 'VIEW já existente; CREATE irá bloquear, mesmo se definição coincidir')

    if kind == 'CREATE TABLE':
        if info is None:
            return None
        if info[1] != 'r':
            return Finding('DIVERGENTE', step.sql.split('(')[0].strip(),
                           f'nome ocupado por relkind={info[1]}, não por tabela comum')
        verdict = table_verify.inspect(conn, step.sql, schema)
        label = (verdict.evidence or {}).get('table', step.sql.split('(')[0].strip())
        return _verdict(verdict, label)

    if kind == 'ALTER TABLE ADD COLUMN':
        request = column_verify.parse(step.sql)
        if request is None:
            return Finding('NAO_COMPROVAVEL', 'ADD COLUMN',
                           'sintaxe não reconhecida para preflight; é necessária revisão manual')
        table = request['table']
        qualified = (schema, table[0]) if len(table) == 1 else table
        label = '.'.join((*qualified, request['column']))
        if info is None:
            return None  # missing parent is separately reported as ALVO_AUSENTE
        if info[1] != 'r':
            return Finding('DIVERGENTE', label, f'alvo relkind={info[1]} não é tabela comum')
        if columns is None:
            # Missing cache is not proof of absence. Never claim a clean preflight.
            return Finding('NAO_COMPROVAVEL', label, 'metadados de colunas indisponíveis')
        if request['column'] not in columns:
            return None
        return _verdict(column_verify.inspect(conn, step.sql, schema), label)

    if kind in ('CREATE INDEX', 'CREATE UNIQUE INDEX'):
        request = index_verify.parse(step.sql)
        if request is None:
            # Complex expressions are not equivalent-verifiable, but index name
            # occupancy still is. Avoid a false preflight collision on a new name.
            match=creation_guard._INDEX.match(step.sql)
            if match is None:
                return Finding('NAO_COMPROVAVEL', 'CREATE INDEX',
                               'nome não identificado; comparação impossível')
            # The caller already parsed the target; split on ON conservatively.
            target_match=re.match(r'^\s*CREATE\s+(?:UNIQUE\s+)?INDEX\s+.*?\s+ON\s+(?:ONLY\s+)?(?P<table>(?:"(?:[^"]|"")+"|[A-Za-z_][A-Za-z_0-9]*)(?:\s*\.\s*(?:"(?:[^"]|"")+"|[A-Za-z_][A-Za-z_0-9]*))?)',step.sql,re.I|re.S)
            if not target_match:
                return Finding('NAO_COMPROVAVEL','CREATE INDEX',
                               'schema do índice não identificável; exige revisão')
            idx_collision=creation_guard.inspect(conn,step,schema,
                                    SimpleNamespace(name=target_match['table']))
            if not idx_collision:
                return None
            return Finding('NAO_COMPROVAVEL',idx_collision.object_name,
                           'nome já existente; índice com expressão/opções não comparável')
        table = request['table']
        qualified = (schema, table[0]) if len(table) == 1 else table
        label = f'{qualified[0]}.{request["index"]}'
        # Index name belongs to the table's schema, not necessarily search_path.
        verdict = index_verify.inspect(conn, step.sql, schema)
        if verdict.state == 'absent':
            return None
        return _verdict(verdict, label)

    if kind == 'CREATE SEQUENCE' and info is not None:
        if info[1] != 'S':
            return Finding('DIVERGENTE', step.sql.strip(),
                           f'nome ocupado por relkind={info[1]}, não por sequência')
        return Finding('REVISAO_MANUAL', step.sql.strip(),
                       'sequência já existe; definição e estado/consumidores não são '
                       'autoaceitos pelo apply, mesmo que o nome coincida')
    return None


def _verdict(verdict, label):
    if verdict.state == 'verified':
        return Finding('EQUIVALENTE', label, verdict.reason)
    if verdict.state == 'mismatch':
        return Finding('DIVERGENTE', label, verdict.reason)
    return Finding('NAO_COMPROVAVEL', label,
                   verdict.reason or 'equivalência não comprovada por catálogo')
