"""Conservative catalog-only verification of already existing simple CREATE INDEX.

Only recognizes ordinary B-tree indexes with simple column keys. A name collision
is never equivalent by itself. SQL is parsed, never executed or interpolated.
"""
import dataclasses
import hashlib
import re

IDENT = r'(?:"(?:[^"]|"")+"|[A-Za-z_][A-Za-z_0-9]*)'
REL = IDENT + r'(?:\s*\.\s*' + IDENT + r')?'
INDEX_SQL = re.compile(
    rf'^\s*CREATE\s+(?P<unique>UNIQUE\s+)?INDEX\s+(?P<index>{IDENT})'
    rf'\s+ON\s+(?P<table>{REL})\s*(?:USING\s+btree\s*)?'
    rf'\(\s*(?P<keys>{IDENT}(?:\s*,\s*{IDENT})*)\s*\)\s*$',
    re.IGNORECASE | re.DOTALL,
)

@dataclasses.dataclass(frozen=True)
class Verdict:
    state: str  # absent, verified, mismatch
    reason: str = ''
    evidence: dict | None = None


def identifier(text):
    text = text.strip()
    return text[1:-1].replace('""','"') if text.startswith('"') else text.lower()


def parse(sql):
    """Return strict identifier metadata or None; reject expressions and modifiers."""
    m = INDEX_SQL.fullmatch(sql)
    if not m:
        return None
    t = tuple(identifier(p) for p in re.findall(IDENT, m['table']))
    keys = tuple(identifier(p) for p in re.findall(IDENT, m['keys']))
    return dict(index=identifier(m['index']), table=t, keys=keys, unique=bool(m['unique']))


def inspect(conn, sql, schema):
    # If the SQL isn't recognized, don't try to verify/ignore it.
    requested = parse(sql)
    if requested is None:
        return Verdict('unsupported', 'CREATE INDEX com sintaxe complexa; verificação automática recusada.')
    table = requested['table']
    t_schema, t_name = (schema, table[0]) if len(table)==1 else table
    index_name = requested['index']
    # CREATE INDEX automatically creates the index in the *table's* namespace.
    row = conn.execute('''SELECT ic.oid, ic.relkind, ic.reloptions, ic.relpersistence, ic.reltablespace,
        t.oid, t.relkind, i.indisunique, i.indisprimary, i.indisexclusion,
        i.indisvalid, i.indisready, i.indislive, i.indnkeyatts, i.indnatts,
        i.indpred IS NULL, i.indexprs IS NULL,
        coalesce((to_jsonb(i)->>'indnullsnotdistinct')::boolean,false),
        am.amname,
        EXISTS (SELECT 1 FROM pg_catalog.pg_constraint co WHERE co.conindid=ic.oid),
        pg_catalog.pg_get_indexdef(ic.oid)
      FROM pg_catalog.pg_class ic
      JOIN pg_catalog.pg_namespace ns ON ns.oid=ic.relnamespace
      LEFT JOIN pg_catalog.pg_index i ON i.indexrelid=ic.oid
      LEFT JOIN pg_catalog.pg_class t ON t.oid=i.indrelid
      LEFT JOIN pg_catalog.pg_am am ON am.oid=ic.relam
      WHERE ns.nspname=%s AND ic.relname=%s''',(t_schema,index_name)).fetchone()
    if row is None:
        return Verdict('absent')
    (oid,kind,options,persistence,tablespace,t_oid,t_kind,unique,primary,exclusion,
     valid,ready,live,nkeys,natts,pred_absent,expr_absent,nulls_not_distinct,method,
     constraint,definition) = row
    evidence=dict(index=f'{t_schema}.{index_name}',table=f'{t_schema}.{t_name}',
                  requested_columns=list(requested['keys']),requested_unique=requested['unique'],
                  existing_sql=definition,index_oid=oid)
    mismatches=[]
    if kind!='i': mismatches.append('objeto não é índice comum')
    if t_oid is None: mismatches.append('índice sem tabela correspondente')
    elif t_kind!='r': mismatches.append('alvo não é tabela comum')
    # Verify actual associated table by exact catalog identifiers, not search_path.
    actual_table=conn.execute('''SELECT n.nspname,c.relname FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace WHERE c.oid=%s''',(t_oid,)).fetchone() if t_oid is not None else None
    evidence['existing_table']='.'.join(actual_table) if actual_table else None
    evidence['existing_kind']=kind
    evidence['other_table_name_conflict'] = bool(kind=='i' and actual_table and actual_table != (t_schema,t_name))
    if actual_table != (t_schema,t_name): mismatches.append('índice pertence a outra tabela')
    if unique != requested['unique']: mismatches.append('unicidade divergente')
    if primary or exclusion or constraint: mismatches.append('índice associado a constraint ou índice especial')
    if not (valid and ready and live): mismatches.append('índice inválido, não pronto ou em remoção')
    if nkeys != len(requested['keys']) or natts != len(requested['keys']): mismatches.append('número de chaves/INCLUDE divergente')
    if not pred_absent or not expr_absent: mismatches.append('índice parcial ou de expressão')
    if nulls_not_distinct: mismatches.append('NULLS NOT DISTINCT')
    if method!='btree': mismatches.append('método diferente de B-tree')
    if options: mismatches.append('opções de armazenamento não padrão')
    if persistence!='p': mismatches.append('persistência não padrão')
    if tablespace != 0: mismatches.append('tablespace explicitamente diferente do padrão')
    if t_oid is not None and nkeys and kind=='i':
        key_rows=conn.execute('''SELECT a.attname, i.indoption[g.k]=0,
            i.indcollation[g.k]=a.attcollation, op.opcdefault AND op.opcmethod=am.oid
          FROM pg_catalog.pg_index i
          JOIN pg_catalog.pg_class ic ON ic.oid=i.indexrelid
          JOIN pg_catalog.pg_am am ON am.oid=ic.relam
          CROSS JOIN LATERAL generate_series(0,i.indnkeyatts::integer-1) AS g(k)
          LEFT JOIN pg_catalog.pg_attribute a ON a.attrelid=i.indrelid
            AND a.attnum=i.indkey[g.k] AND NOT a.attisdropped
          LEFT JOIN pg_catalog.pg_opclass op ON op.oid=i.indclass[g.k]
          WHERE i.indexrelid=%s ORDER BY g.k''',(oid,)).fetchall()
        actual_keys=tuple(k[0] for k in key_rows)
        evidence['existing_columns']=list(actual_keys)
        if actual_keys != requested['keys']: mismatches.append('colunas ou ordem divergentes')
        if not all(k[1] is True for k in key_rows): mismatches.append('DESC ou NULLS FIRST diferente do padrão')
        if not all(k[2] is True for k in key_rows): mismatches.append('collation diferente da coluna')
        if not all(k[3] is True for k in key_rows): mismatches.append('operator class não padrão')
    else:
        mismatches.append('chaves não verificáveis')
    if mismatches:
        return Verdict('mismatch','; '.join(mismatches),evidence)
    return Verdict('verified','Definição simples B-tree comprovada em catálogos PostgreSQL.',evidence)


def alternative_name(sql_text, schema):
    """Stable PostgreSQL identifier (max 63 UTF-8 bytes) for simple index DDL."""
    wanted=parse(sql_text)
    if not wanted: raise ValueError('CREATE INDEX fora da gramática restrita')
    namespace,table = (schema,wanted['table'][0]) if len(wanted['table'])==1 else wanted['table']
    fingerprint = hashlib.sha256(repr((namespace,table,wanted['index'],wanted['keys'],wanted['unique'])).encode('utf-8')).hexdigest()[:10]
    suffix='_pgddl_'+fingerprint
    prefix=wanted['index']
    # PostgreSQL truncates identifiers at 63 bytes by default; never truncate the suffix.
    while len((prefix+suffix).encode('utf-8'))>63: prefix=prefix[:-1]
    return prefix+suffix


def replace_index_name(sql_text, new_name):
    """Changes only the explicitly parsed index identifier, not table/keys/options."""
    match=INDEX_SQL.fullmatch(sql_text)
    if not match or not re.fullmatch(r'[a-z][a-z0-9_]*',new_name) or len(new_name.encode('utf-8'))>63:
        raise ValueError('renomeação exigiria CREATE INDEX não reconhecido ou nome inválido')
    return sql_text[:match.start('index')] + '"' + new_name + '"' + sql_text[match.end('index'):]
