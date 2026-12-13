"""Fail-closed, catalog-only verification of an existing ADD COLUMN target.

Never changes data, constraints, or column types. An existing column may only be
acknowledged for a deliberately small set of plain nullable ADD COLUMN commands.
All comparisons run under the DDL target lock held by the caller.
"""
from dataclasses import dataclass
import re

IDENT = r'(?:"(?:[^"]|"")+"|[A-Za-z_][A-Za-z_0-9]*)'
REL = IDENT + r'(?:\s*\.\s*' + IDENT + r')?'
ADD = re.compile(
    rf'^\s*ALTER\s+TABLE\s+(?:ONLY\s+)?(?P<table>{REL})\s+'
    rf'ADD\s+(?:COLUMN\s+)?(?P<column>{IDENT})\s+(?P<tail>.*?)\s*$',
    re.I | re.S,
)


@dataclass(frozen=True)
class Verdict:
    state: str  # absent | verified | mismatch | unsupported
    reason: str = ''
    evidence: dict | None = None


def ident(value):
    value = value.strip()
    return value[1:-1].replace('""', '"') if value.startswith('"') else value.lower()


def normalize_type(value):
    """Only proven built-in spellings; unknown grammar is NEVER assumed equivalent."""
    value = re.sub(r'\s+', ' ', value.strip().lower())
    value = re.sub(r'\s*([(),])\s*', r'\1', value)
    value = re.sub(r'\)(?=[a-z])', ') ', value)
    value = re.sub(r'^varchar(?=\(|$)', 'character varying', value)
    value = re.sub(r'^decimal(?=\(|$)', 'numeric', value)
    value = {'int': 'integer', 'int4': 'integer', 'int8': 'bigint',
             'int2': 'smallint', 'bool': 'boolean',
             'timestamp': 'timestamp without time zone',
             'timestamptz': 'timestamp with time zone'}.get(value, value)
    match = re.fullmatch(r'numeric\((\d+)\)', value)
    if match:
        value = f'numeric({int(match[1])},0)'
    if re.fullmatch(r'character varying(?:\(\d+\))?|numeric(?:\(\d+,-?\d+\))?|'
                    r'integer|smallint|bigint|boolean|text|date|double precision|real|'
                    r'bytea|uuid|timestamp(?:\(\d+\))? (?:with|without) time zone', value):
        return value
    # PostgreSQL's format_type uses "timestamp(3) without time zone"; bare
    # TIMESTAMP without precision is handled above. Support explicit shorthand.
    ts = re.fullmatch(r'timestamp\((\d+)\)', value)
    if ts:
        return f'timestamp({int(ts[1])}) without time zone'
    return None


def parse(sql):
    match = ADD.fullmatch(sql)
    if not match:
        return None
    table = tuple(ident(v) for v in re.findall(IDENT, match['table']))
    column = ident(match['column'])
    return {'table': table, 'column': column,
            'type': normalize_type(match['tail']), 'requested_sql': sql}


def inspect(conn, sql, schema):
    request = parse(sql)
    if request is None:
        return Verdict('unsupported', 'ADD COLUMN fora da gramática verificada; revisão manual necessária.')
    table = request['table']
    table_schema, table_name = (schema, table[0]) if len(table) == 1 else table
    col = request['column']
    row = conn.execute('''SELECT c.oid, c.relkind, a.attnum,
        pg_catalog.format_type(a.atttypid,a.atttypmod),
        a.attnotnull, d.oid IS NOT NULL, a.attidentity, a.attgenerated,
        a.attislocal, a.attinhcount, a.attcollation, typ.typcollation,
        tn.nspname, typ.typtype, a.attstorage, typ.typstorage,
        a.atthasmissing, a.attoptions IS NOT NULL, a.attfdwoptions IS NOT NULL
      FROM pg_catalog.pg_class c
      JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
      JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid
      JOIN pg_catalog.pg_type typ ON typ.oid=a.atttypid
      JOIN pg_catalog.pg_namespace tn ON tn.oid=typ.typnamespace
      LEFT JOIN pg_catalog.pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum
      WHERE n.nspname=%s AND c.relname=%s AND a.attname=%s
        AND a.attnum>0 AND NOT a.attisdropped''',
        (table_schema, table_name, col)).fetchone()
    if row is None:
        # Missing columns go through the exact original DDL; nothing is inferred.
        return Verdict('absent', evidence={'table':f'{table_schema}.{table_name}','column':col})
    (oid,kind,attnum,actual_type,not_null,has_default,identity,generated,
     is_local,inhcount,attcoll,typcoll,type_schema,typkind,storage,type_storage,
     has_missing,has_options,has_fdw_options) = row
    evidence = {'table':f'{table_schema}.{table_name}', 'column':col,
                'requested_type':request['type'], 'existing_type':actual_type,
                'nullable':not not_null, 'has_default':bool(has_default),
                'identity':identity, 'generated':generated,
                'attnum':attnum, 'table_oid':oid}
    problems=[]
    if request['type'] is None:
        problems.append('tipo ou cláusulas do ADD COLUMN não reconhecidos com segurança')
    elif request['type'] != actual_type:
        problems.append(f'tipo/precisão divergente: solicitado {request["type"]}, existente {actual_type}')
    if kind!='r': problems.append(f'alvo não é tabela comum (relkind={kind})')
    if type_schema!='pg_catalog' or typkind!='b':
        problems.append('tipo customizado, domain ou tipo não integrado ao pg_catalog')
    if not_null: problems.append('coluna existente possui NOT NULL; DDL não solicita')
    if has_default: problems.append('coluna existente possui DEFAULT; DDL não solicita')
    if identity: problems.append('coluna é IDENTITY')
    if generated: problems.append('coluna é GENERATED')
    if not is_local or inhcount: problems.append('coluna herdada ou com ancestralidade')
    if attcoll!=typcoll: problems.append('collation não padrão para o tipo')
    if storage!=type_storage: problems.append('estratégia de armazenamento modificada')
    if has_missing: problems.append('coluna contém metadados de valor ausente (atthasmissing)')
    if has_options or has_fdw_options: problems.append('coluna possui opções adicionais')
    constraints=conn.execute('''SELECT conname, contype FROM pg_catalog.pg_constraint
        WHERE conrelid=%s AND %s = ANY(conkey) ORDER BY conname''',(oid,attnum)).fetchall()
    evidence['column_constraints']=[{'name':name,'type':ctype} for name,ctype in constraints]
    if constraints:
        problems.append('restrições referenciam a coluna existente: '+', '.join(name for name,_ in constraints))
    # UNIQUE / EXCLUDE indexes may impose constraints without being backed by
    # a pg_constraint row; neither is implied by plain ADD COLUMN.
    enforcing_indexes=conn.execute('''SELECT ic.relname FROM pg_catalog.pg_index i
        JOIN pg_catalog.pg_class ic ON ic.oid=i.indexrelid
        WHERE i.indrelid=%s AND (i.indisunique OR i.indisexclusion)
        AND %s = ANY(i.indkey::smallint[]) ORDER BY ic.relname''',(oid,attnum)).fetchall()
    evidence['enforcing_indexes']=[name for (name,) in enforcing_indexes]
    if enforcing_indexes:
        problems.append('índices UNIQUE/EXCLUDE associados: '+', '.join(name for (name,) in enforcing_indexes))
    if problems:
        return Verdict('mismatch','; '.join(problems),evidence)
    return Verdict('verified','Coluna existente corresponde ao ADD COLUMN simples e nullable, sem DEFAULT ou restrições.',evidence)
