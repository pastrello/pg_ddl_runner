"""Strict, read-only verifier for existing plain CREATE TABLE statements.

Never changes an existing table. Unrecognized/ambiguous SQL or catalog state is
fatal for automatic acknowledgment; a lock is required by the calling runner.
"""
from dataclasses import dataclass
import re
from column_verify import IDENT, REL, ident, normalize_type

CREATE = re.compile(rf'^\s*CREATE\s+TABLE\s+(?P<table>{REL})\s*\((?P<body>.*)\)\s*$', re.I | re.S)
COL = re.compile(rf'^\s*(?P<col>{IDENT})\s+(?P<type>.*?)\s*$', re.S)


@dataclass(frozen=True)
class Verdict:
    state: str  # verified, mismatch, unsupported
    reason: str = ''
    evidence: dict | None = None


def split_columns(body):
    """Only commas at nesting level zero; no SQL strings/expressions allowed."""
    parts, buf, depth, quoted, i = [], [], 0, False, 0
    while i < len(body):
        ch = body[i]
        if quoted:
            buf.append(ch)
            if ch == '"':
                if i + 1 < len(body) and body[i + 1] == '"':
                    buf.append('"'); i += 1
                else:
                    quoted = False
        elif ch == '"':
            quoted = True; buf.append(ch)
        elif ch == '(':
            depth += 1; buf.append(ch)
        elif ch == ')':
            depth -= 1
            if depth < 0: return None
            buf.append(ch)
        elif ch == ',' and depth == 0:
            parts.append(''.join(buf).strip()); buf = []
        elif ch in "';$\\":
            return None
        else:
            buf.append(ch)
        i += 1
    if quoted or depth or not ''.join(buf).strip(): return None
    parts.append(''.join(buf).strip())
    return parts if all(parts) else None


def parse(sql):
    match = CREATE.fullmatch(sql)
    if not match: return None
    table = tuple(ident(v) for v in re.findall(IDENT, match['table']))
    parts = split_columns(match['body'])
    if not parts: return None
    columns = []
    for part in parts:
        found = COL.fullmatch(part)
        if not found: return None
        type_raw = found['type'].strip()
        notnull = bool(re.search(r'\s+NOT\s+NULL\s*$',type_raw,re.I))
        if notnull: type_raw = re.sub(r'\s+NOT\s+NULL\s*$','',type_raw,flags=re.I)
        typ = normalize_type(type_raw)
        if typ is None: return None
        columns.append((ident(found['col']),typ,notnull))
    if len(set(name for name,_,_ in columns)) != len(columns): return None
    return {'table':table,'columns':columns}


def inspect(conn, sql, schema):
    parsed = parse(sql)
    if parsed is None:
        return Verdict('unsupported','CREATE TABLE complexo/fora da gramática segura: somente colunas simples, tipo integrado e NOT NULL são reconhecidos.')
    t = parsed['table']
    table_schema, table_name = (schema, t[0]) if len(t) == 1 else t
    name = f'{table_schema}.{table_name}'
    row = conn.execute('''SELECT c.oid,c.relkind,c.relpersistence,c.reltablespace,c.reloptions,
       c.relispartition,c.relhassubclass,c.relrowsecurity,c.relforcerowsecurity,
       c.relreplident,c.relacl,c.relowner=(SELECT oid FROM pg_catalog.pg_roles WHERE rolname=current_user),
       am.amname,pg_catalog.current_setting('default_table_access_method')
       FROM pg_catalog.pg_class c
       JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
       LEFT JOIN pg_catalog.pg_am am ON am.oid=c.relam
       WHERE n.nspname=%s AND c.relname=%s''',(table_schema,table_name)).fetchone()
    if row is None:
        return Verdict('mismatch','Objeto existente não encontrado durante a verificação; possível alteração concorrente.', {'table':name})
    (oid,kind,persistence,tablespace,options,partition,subclasses,rls,force_rls,
     replident,acl,owner,am,default_am)=row
    evidence={'table':name,'table_oid':oid,'expected_columns':parsed['columns'],'existing_columns':[]}
    problems=[]
    if kind!='r': problems.append(f'objeto existente não é tabela comum (relkind={kind})')
    if persistence!='p' or partition or subclasses: problems.append('persistência, particionamento ou descendentes incompatíveis')
    if tablespace != 0 or options: problems.append('tablespace/reloptions não padrão')
    if rls or force_rls or replident != 'd': problems.append('política RLS ou replica identity alteradas')
    if acl is not None or not owner: problems.append('owner ou ACL não equivalentes à criação padrão')
    if am!='heap' or default_am!='heap': problems.append('access method não comprovadamente heap padrão')
    inh=conn.execute('''SELECT 1 FROM pg_catalog.pg_inherits
             WHERE inhrelid=%s OR inhparent=%s LIMIT 1''',(oid,oid)).fetchone()
    if inh: problems.append('tabela participa de herança/particionamento')
    constraints=conn.execute('''SELECT conname,contype FROM pg_catalog.pg_constraint
        WHERE conrelid=%s ORDER BY conname''',(oid,)).fetchall()
    if constraints: problems.append('constraints adicionais: '+', '.join(n for n,_ in constraints))
    extra=conn.execute('''SELECT
        EXISTS(SELECT 1 FROM pg_catalog.pg_index WHERE indrelid=%s),
        EXISTS(SELECT 1 FROM pg_catalog.pg_trigger WHERE tgrelid=%s AND NOT tgisinternal),
        EXISTS(SELECT 1 FROM pg_catalog.pg_rewrite WHERE ev_class=%s),
        EXISTS(SELECT 1 FROM pg_catalog.pg_policy WHERE polrelid=%s)
        ''',(oid,oid,oid,oid)).fetchone()
    if any(extra): problems.append('índices, triggers, rules ou políticas adicionais presentes')
    rows=conn.execute('''SELECT a.attnum,a.attname,
        pg_catalog.format_type(a.atttypid,a.atttypmod),a.attnotnull,
        a.attisdropped,d.oid IS NOT NULL,a.attidentity,a.attgenerated,
        a.attislocal,a.attinhcount,a.attcollation=typ.typcollation,
        a.attstorage=typ.typstorage,a.atthasmissing,
        a.attoptions IS NOT NULL,a.attfdwoptions IS NOT NULL,
        tn.nspname,typ.typtype
        FROM pg_catalog.pg_attribute a
        JOIN pg_catalog.pg_type typ ON typ.oid=a.atttypid
        JOIN pg_catalog.pg_namespace tn ON tn.oid=typ.typnamespace
        LEFT JOIN pg_catalog.pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum
        WHERE a.attrelid=%s AND a.attnum>0 ORDER BY a.attnum''',(oid,)).fetchall()
    if len(rows) != len(parsed['columns']):
        problems.append(f'quantidade de colunas divergente: DDL={len(parsed["columns"])}, banco={len(rows)}')
    for i, row in enumerate(rows):
        (num,col,typ,notnull,dropped,default,identity,generated,local,inhcount,
         coll_default,storage_default,missing,opts,fdwopts,typ_schema,typkind)=row
        evidence['existing_columns'].append({'pos':num,'column':col,'type':typ,'not_null':notnull})
        if dropped or num!=i+1: problems.append(f'coluna removida/reordenada na posição {i+1}')
        if i < len(parsed['columns']):
            expected=parsed['columns'][i]
            if (col,typ,notnull)!=expected:
                problems.append(f'coluna {i+1}: esperado {expected}, atual {(col,typ,notnull)}')
        if (default or identity or generated or not local or inhcount or not coll_default or
                not storage_default or missing or opts or fdwopts or typ_schema!='pg_catalog' or typkind!='b'):
            problems.append(f'atributos especiais ou tipo não padrão na coluna {col}')
    if problems:
        return Verdict('mismatch','; '.join(problems),evidence)
    return Verdict('verified',f'{len(rows)} colunas equivalentes, sem estruturas adicionais ou metadados divergentes.',evidence)
