"""Fail-closed collision guard for every CREATE object supported by the DDL parser.

No equivalence bypass. This is only a catalog pre-check; PostgreSQL's CREATE
still enforces uniqueness in the event of concurrent schema changes.
"""
from dataclasses import dataclass
import re

import column_verify

_IDENT = r'(?:(?:"(?:[^"]|"")+")|(?:[A-Za-z_][A-Za-z_0-9]*))'
_INDEX = re.compile(rf'^\s*CREATE\s+(?:UNIQUE\s+)?INDEX\s+(?P<name>{_IDENT})\s+ON\s+',re.I)


@dataclass(frozen=True)
class Collision:
    kind: str
    object_name: str
    detail: str


def _part(name):
    return name[1:-1].replace('""','"') if name.startswith('"') else name.lower()


def _class(conn,schema,name):
    return conn.execute('''SELECT c.relkind FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname=%s AND c.relname=%s''',(schema,name)).fetchone()


def inspect(conn, step, schema, target):
    """Detect existing objects for creation steps; return Collision or None.

    ADD COLUMN is syntactically ALTER TABLE but semantically CREATE COLUMN.
    Normal ALTER TYPE and ALTER SEQUENCE RESTART are never considered collisions.
    """
    kind=step.kind
    if kind in ('CREATE TABLE','CREATE SEQUENCE','CREATE VIEW'):
        # Already parsed as a safe target by pgddl.target().
        parts=tuple(_part(v) for v in re.findall(_IDENT,target.name))
        qualified=(schema,parts[0]) if len(parts)==1 else parts
        if len(qualified)!=2:
            raise ValueError('Identificador CREATE fora da gramática segura')
        row=_class(conn,*qualified)
        if row:
            return Collision(kind,'.'.join(qualified),f'objeto de relkind={row[0]}')
        return None
    if kind=='ALTER TABLE ADD COLUMN':
        request=column_verify.parse(step.sql)
        if request is None:
            raise ValueError('ADD COLUMN fora da gramática segura; revisão manual necessária')
        parts=request['table']
        qualified=(schema,parts[0]) if len(parts)==1 else parts
        row=conn.execute('''SELECT a.attnum FROM pg_catalog.pg_attribute a
            JOIN pg_catalog.pg_class c ON c.oid=a.attrelid
            JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname=%s AND c.relname=%s AND a.attname=%s
              AND a.attnum>0 AND NOT a.attisdropped''',
            (*qualified,request['column'])).fetchone()
        if row:
            return Collision(kind,'.'.join((*qualified,request['column'])),
                             'coluna já existente; equivalência não autoriza ignorar ADD')
        return None
    if kind in ('CREATE INDEX','CREATE UNIQUE INDEX'):
        match=_INDEX.match(step.sql)
        if not match:
            raise ValueError('CREATE INDEX fora da gramática segura; revisão manual necessária')
        parts=tuple(_part(v) for v in re.findall(_IDENT,target.name))
        qualified=(schema,parts[0]) if len(parts)==1 else parts
        # Index is created in the table's schema, even when table is qualified.
        name=_part(match['name'])
        row=_class(conn,qualified[0],name)
        if row:
            return Collision(kind,f'{qualified[0]}.{name}',f'nome ocupado por relkind={row[0]}')
        return None
    return None
