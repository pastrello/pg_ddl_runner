"""RC9: contratos restritos e diagnósticos de ALTER COLUMN NULL/DEFAULT."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import column_properties
from pgddl import (RunnerError, load_manifest, target, structural_findings,
                   dry_run, canonical_name)


class ColumnPropertyTests(unittest.TestCase):
    def load(self, content):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'original.ddl'
            path.write_bytes(content.encode('utf-8'))
            return load_manifest(path)

    def test_supported_commands_types_and_locks(self):
        script = ('Alter Table rastetiquetasdet Alter Column raed_idetq Set Not Null;'
                  'Alter Table rastetiquetasdet Alter Column raed_Status Drop Default;'
                  'Alter Table rastetiquetasdet Alter Column raed_Status Drop Not Null;')
        m = self.load(script)
        self.assertEqual([s.kind for s in m.steps],
            ['ALTER TABLE ALTER COLUMN SET NOT NULL',
             'ALTER TABLE ALTER COLUMN DROP DEFAULT',
             'ALTER TABLE ALTER COLUMN DROP NOT NULL'])
        self.assertTrue(all(target(s).mode == 'ACCESS EXCLUSIVE' and not target(s).creates
                            for s in m.steps))
        self.assertEqual([column_properties.parse(s.sql).column for s in m.steps],
                         ['raed_idetq', 'raed_status', 'raed_status'])
        self.assertEqual([s.number for s in m.steps], [1, 2, 3])
        self.assertEqual([s.line for s in m.steps], [1, 1, 1])
        self.assertEqual(len(set(s.digest for s in m.steps)), 3)

    def test_quoted_schema_only_and_optional_column(self):
        s = self.load('ALTER TABLE ONLY "MySchema"."Mixed" ALTER COLUMN "MyColumn" DROP DEFAULT;').steps[0]
        self.assertEqual(target(s).name,'"MySchema"."Mixed"')
        self.assertTrue(target(s).only)
        self.assertEqual(canonical_name(target(s).name, 'public'), ('MySchema', 'Mixed'))
        self.assertEqual(column_properties.parse(s.sql).column, 'MyColumn')
        self.assertEqual(self.load('ALTER TABLE foo ALTER bar SET NOT NULL;').steps[0].kind,
                         'ALTER TABLE ALTER COLUMN SET NOT NULL')

    def test_reject_non_allowlisted_variants(self):
        denied = [
            'ALTER TABLE t ALTER COLUMN x SET DEFAULT 9;',
            'ALTER TABLE t ALTER COLUMN x SET NOT NULL NOT VALID;',
            'ALTER TABLE t ALTER COLUMN x DROP NOT NULL CASCADE;',
            'ALTER TABLE t ALTER COLUMN x DROP DEFAULT, ALTER y TYPE int;',
            'ALTER TABLE IF EXISTS t ALTER COLUMN x DROP DEFAULT;',
            'ALTER TABLE t ALTER COLUMN x DROP IDENTITY;',
            'ALTER TABLE t ALTER COLUMN x SET NOT NULL, DROP COLUMN y;',
        ]
        for stmt in denied:
            with self.subTest(stmt=stmt), self.assertRaises(RunnerError):
                self.load(stmt)

    def test_catalog_snapshot_set_not_null_no_data_scans(self):
        conn = Mock()
        cache={10:((10,100,8192), {'raed_idetq':('numeric(12,0)', False, False)},[])}
        s = self.load('ALTER TABLE rastetiquetasdet ALTER COLUMN raed_idetq SET NOT NULL;').steps[0]
        findings=structural_findings(s,conn,(10,'r'),cache,{}, {}, ('public','rastetiquetasdet'), set())
        self.assertEqual(findings[0][0], 'ALTER_SET_NOT_NULL_REVISAR')
        self.assertTrue(findings[0][2])
        self.assertIn('NÃO verificados', findings[0][1])
        self.assertFalse(conn.execute.called, 'SET NOT NULL dry-run não pode percorrer linhas')

    def test_drop_default_and_nullability_snapshot(self):
        conn = Mock();conn.execute.return_value.fetchone.return_value=(False,)
        cache={10:((10,100,8192),{'raed_status':('character varying(1)',True,False)},[])}
        for statement, expected in [
            ('ALTER TABLE t ALTER COLUMN raed_status DROP DEFAULT;', 'ALTER_DROP_DEFAULT_REVISAR'),
            ('ALTER TABLE t ALTER COLUMN raed_status DROP NOT NULL;', 'ALTER_DROP_NOT_NULL_REVISAR'),
        ]:
            with self.subTest(statement=statement):
                s = self.load(statement).steps[0]
                findings = structural_findings(s,conn,(10,'r'),cache,{}, {}, ('public','t'),set())
                self.assertEqual(findings[0][0],expected)
                self.assertIn('DEFAULT=ausente',findings[0][1])
        self.assertEqual(conn.execute.call_count,1,'Somente DROP NOT NULL precisa consultar chave primária')
        query, params = conn.execute.call_args.args
        self.assertIn('pg_catalog.pg_constraint',query)
        self.assertEqual(params,(10,'raed_status'))

    def test_primary_key_drop_not_null_reported(self):
        conn = Mock(); conn.execute.return_value.fetchone.return_value=(True,)
        cache={10:((10,100,8192),{'key':('integer',True,False)},[])}
        s = self.load('ALTER TABLE t ALTER COLUMN key DROP NOT NULL;').steps[0]
        findings=structural_findings(s,conn,(10,'r'),cache,{}, {}, ('public','t'),set())
        self.assertEqual(findings[0][0], 'ALTER_DROP_NOT_NULL_PK')
        self.assertIn('chave primária',findings[0][1])

    def test_missing_column_reports_observable_blocker(self):
        conn=Mock(); cache={10:((0,0,8192), {},[])}
        s=self.load('ALTER TABLE t ALTER COLUMN missing SET NOT NULL;').steps[0]
        findings=structural_findings(s,conn,(10,'r'),cache,{}, {}, ('public','t'),set())
        self.assertEqual(findings[0][0], 'COLUNA_ALVO_AUSENTE')

    def test_dryrun_read_only_structural(self):
        m=self.load('ALTER TABLE t ALTER COLUMN status SET NOT NULL;')
        args=SimpleNamespace(schema='public',max_steps=0,verbose=False,locks_only=False)
        with (patch('pgddl.read_state',return_value=0),
              patch('pgddl.relation_info',return_value=(10,'r')),
              patch('pgddl.lock_snapshot',return_value=[]),
              patch('pgddl.structural_snapshot',return_value=((10,100,8192),{'status':('text',False,False)},[])),
              self.assertLogs('pgddl',level='INFO') as log):
            self.assertEqual(dry_run(Mock(),args,m,('public','test'),'postgres'),4)
        output='\n'.join(log.output)
        self.assertIn('ALTER_SET_NOT_NULL_REVISAR',output)
        self.assertIn('SET NOT NULL',output)
        self.assertIn('Somente leitura',output)


if __name__ == '__main__':
    unittest.main()
