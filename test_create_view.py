"""Check that CREATE VIEW is narrow and always blocks pre-existing objects."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pgddl import load_manifest, target, dry_run, RunnerError
import creation_guard
import preflight_existing


def load(*statements):
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'views.ddl'
        p.write_text(';\n'.join(statements)+';',encoding='utf-8')
        return load_manifest(p)


class ViewCreateTests(unittest.TestCase):
    def test_restricted_union_all_and_schema(self):
        m=load('CREATE VIEW public.movprodd18 AS select * from public.movprodd0118 union all select * from public.movprodd0218')
        self.assertEqual(m.steps[0].kind,'CREATE VIEW')
        t=target(m.steps[0]);self.assertEqual(t.name,'public.movprodd18')
        self.assertTrue(t.creates)
        self.assertEqual(t.mode,'')
    def test_no_unsafe_arbitrary_view(self):
        for view in ('CREATE OR REPLACE VIEW v AS SELECT * FROM a',
                     'CREATE VIEW v AS SELECT * FROM a',
                     'CREATE VIEW v AS SELECT * FROM a UNION SELECT * FROM b',
                     'CREATE VIEW v AS SELECT * FROM a UNION ALL SELECT a FROM b',
                     'CREATE VIEW v AS SELECT 1 FROM a UNION ALL SELECT * FROM b',
                     'CREATE VIEW v AS SELECT * FROM a UNION ALL SELECT * FROM b WHERE true',
                     'CREATE VIEW IF NOT EXISTS v AS SELECT * FROM a UNION ALL SELECT * FROM b',
                     'DROP VIEW v'):
            with self.subTest(view=view),self.assertRaises(RunnerError):load(view)
    def test_guard_existing_view_or_other_relation(self):
        s=load('CREATE VIEW public.v AS SELECT * FROM a UNION ALL SELECT * FROM b').steps[0]
        for relkind in ('v','r','m'):
            with self.subTest(relkind=relkind):
                conn=Mock()
                conn.execute.return_value.fetchone.return_value=(relkind,)
                found=creation_guard.inspect(conn,s,'public',target(s))
                self.assertEqual(found.object_name,'public.v')
                self.assertEqual(found.kind,'CREATE VIEW')
    def test_preflight_existing_view_is_blocking(self):
        s=load('CREATE VIEW v AS SELECT * FROM a UNION ALL SELECT * FROM b').steps[0]
        f=preflight_existing.inspect(None,s,'public',(1,'v'))
        self.assertTrue(f.blocking)
        self.assertEqual(f.status,'REVISAO_MANUAL')
        f=preflight_existing.inspect(None,s,'public',(1,'r'))
        self.assertEqual(f.status,'DIVERGENTE')
        self.assertIsNone(preflight_existing.inspect(None,s,'public',None))
    def test_dry_run_marks_existing_view_blocking(self):
        m=load('CREATE VIEW v AS SELECT * FROM a UNION ALL SELECT * FROM b')
        args=SimpleNamespace(schema='public',max_steps=0,verbose=False,locks_only=False)
        with (patch('pgddl.read_state',return_value=None),
              patch('pgddl.relation_info',return_value=(1,'v')),
              patch('pgddl.lock_snapshot',return_value=[]),
              patch('pgddl.structural_snapshot',side_effect=AssertionError('no scan'))):
            self.assertEqual(dry_run(None,args,m,('public','lab'),'postgres'),4)
