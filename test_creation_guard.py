"""Regression: existing CREATE/ADD targets block irrespective of equivalence."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

import pgddl
import creation_guard
import preflight_existing


def get_step(sql):
    with tempfile.TemporaryDirectory() as folder:
        file=Path(folder)/'test.ddl'
        file.write_text(sql+';', encoding='utf-8')
        return pgddl.load_manifest(file).steps[0]


class FakeCatalog:
    def __init__(self, existing=None, exists_column=False):
        self.existing=existing
        self.exists_column=exists_column
        self.calls=[]

    def execute(self,sql,params):
        self.calls.append((sql,params))
        if 'pg_catalog.pg_attribute' in sql:
            return SimpleNamespace(fetchone=lambda: (1,) if self.exists_column else None)
        return SimpleNamespace(fetchone=lambda: (self.existing,) if self.existing else None)


class CollisionTests(unittest.TestCase):
    def assert_blocks(self,stmt,existing,kind,expected):
        step=get_step(stmt)
        conn=FakeCatalog(existing=existing)
        found=creation_guard.inspect(conn,step,'public',pgddl.target(step))
        self.assertIsNotNone(found)
        self.assertEqual(found.kind,kind)
        self.assertEqual(found.object_name,expected)
        self.assertIn('já existe',str(pgddl.CreationConflictError(found)))
        self.assertIsNone(creation_guard.inspect(FakeCatalog(),step,'public',pgddl.target(step)))

    def test_tables_and_sequences_existing_regardless_relkind(self):
        self.assert_blocks('CREATE TABLE movgerpendfinc (x INTEGER)', 'r','CREATE TABLE','public.movgerpendfinc')
        self.assert_blocks('CREATE TABLE public.movgerpendfinc (x INTEGER)', 'v','CREATE TABLE','public.movgerpendfinc')
        self.assert_blocks('CREATE SEQUENCE public.seq_mov', 'S','CREATE SEQUENCE','public.seq_mov')

    def test_index_and_unique_name_occupied_even_other_table(self):
        for prefix in ('CREATE INDEX', 'CREATE UNIQUE INDEX'):
            with self.subTest(prefix=prefix):
                self.assert_blocks(f'{prefix} tgr_grouping_code_idx ON public.t(c)', 'i',prefix,'public.tgr_grouping_code_idx')
                self.assert_blocks(f'{prefix} tgr_grouping_code_idx ON public.t(c)', 'r',prefix,'public.tgr_grouping_code_idx')

    def test_add_column_creation_existing_even_exact(self):
        stmt='ALTER TABLE pendfincobapi ADD COLUMN Pfca_Release NUMERIC(15,0)'
        step=get_step(stmt)
        conn=FakeCatalog(exists_column=True)
        found=creation_guard.inspect(conn,step,'public',pgddl.target(step))
        self.assertEqual(found.object_name,'public.pendfincobapi.pfca_release')
        self.assertIsNotNone(found)
        self.assertIsNone(creation_guard.inspect(FakeCatalog(),step,'public',pgddl.target(step)))

    def test_alter_type_and_alter_sequence_never_creation(self):
        for stmt in ('ALTER TABLE tab ALTER COLUMN col TYPE VARCHAR(10)',
                     'ALTER SEQUENCE seq RESTART WITH 1'):
            with self.subTest(stmt=stmt):
                step=get_step(stmt)
                conn=FakeCatalog(existing='r',exists_column=True)
                self.assertIsNone(creation_guard.inspect(conn,step,'public',pgddl.target(step)))
                self.assertFalse(conn.calls)

    def test_preflight_equivalent_is_blocking(self):
        self.assertTrue(preflight_existing.Finding('EQUIVALENTE','public.t','mesma estrutura').blocking)
        self.assertTrue(preflight_existing.Finding('DIVERGENTE','public.t','tipo diferente').blocking)

    def test_no_automatic_flags_or_index_rename_option(self):
        args=pgddl.build_parser().parse_args(['apply','file.ddl','-d','erp'])
        for name in ('existing_table_policy','existing_column_policy','existing_index_policy','index_name_conflict_policy'):
            self.assertFalse(hasattr(args,name))


if __name__=='__main__': unittest.main()
