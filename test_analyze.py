"""ANALYSE/ANALYZE support regression tests for ERP 5.09.10."""
import unittest
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from pgddl import load_manifest, target, canonical_name, RunnerError, dry_run, CONFLICTS

class AnalyzeTests(unittest.TestCase):
    def manifest(self, text):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'vendor.ddl'
            p.write_text(text, encoding='utf-8')
            return load_manifest(p)
    def test_both_spellings_and_checkpoint_steps(self):
        m=self.manifest('ALTER TABLE progrprecos ADD COLUMN x numeric(12,3);\nAnalyse progrprecos;\nANALYZE public.grusuarios;')
        self.assertEqual([s.kind for s in m.steps], ['ALTER TABLE ADD COLUMN','ANALYZE','ANALYZE'])
        self.assertEqual([s.number for s in m.steps], [1,2,3])
        self.assertEqual([s.line for s in m.steps], [1,2,3])
        self.assertEqual(m.steps[1].sql, 'Analyse progrprecos')
    def test_qualified_quoted_and_case_insensitive(self):
        m=self.manifest('aNaLySe "ERP"."Tabela Quente"; ANALYZE public.faturamento;')
        self.assertEqual(canonical_name(target(m.steps[0]).name,'public'),('ERP','Tabela Quente'))
        self.assertEqual(target(m.steps[0]).mode,'SHARE UPDATE EXCLUSIVE')
        self.assertFalse(target(m.steps[0]).creates)
        self.assertEqual(target(m.steps[1]).name,'public.faturamento')
    def test_unsafe_other_forms_still_rejected(self):
        for command in ('ANALYSE', 'ANALYZE VERBOSE t', 'ANALYZE t (a)',
                        'ANALYZE t,u','ANALYZE t WHERE true',
                        'ANALYZE _pgddl_runner.applied','ANALYZE t\\g'):
            with self.subTest(command=command),self.assertRaises(RunnerError):
                self.manifest(command+';')
    def test_lock_conflicts(self):
        self.assertIn('ShareUpdateExclusiveLock',CONFLICTS['SHARE UPDATE EXCLUSIVE'])
        self.assertIn('ShareLock',CONFLICTS['SHARE UPDATE EXCLUSIVE'])
        self.assertNotIn('RowExclusiveLock',CONFLICTS['SHARE UPDATE EXCLUSIVE'])
    def test_dryrun_read_only_and_missing_table(self):
        m=self.manifest('ANALYSE t;')
        args=SimpleNamespace(schema='public',max_steps=0,verbose=False,locks_only=False)
        with (patch('pgddl.read_state',return_value=None),
              patch('pgddl.relation_info',return_value=(1,'r')),
              patch('pgddl.lock_snapshot',return_value=[]),
              patch('pgddl.structural_snapshot', side_effect=AssertionError('should not scan'))):
            self.assertEqual(dry_run(None,args,m,('public','lab'),'postgres'),0)
        with (patch('pgddl.read_state',return_value=None),
              patch('pgddl.relation_info',return_value=None),
              patch('pgddl.lock_snapshot',return_value=[])):
            self.assertEqual(dry_run(None,args,m,('public','lab'),'postgres'),4)
