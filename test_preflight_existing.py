"""Dry-run regression: never turn an uncertain catalog observation into safety."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, MagicMock

import pgddl
import preflight_existing as pre


def step(sql):
    with tempfile.TemporaryDirectory() as folder:
        ddl=Path(folder)/'x.ddl'
        ddl.write_text(sql + ';',encoding='utf-8')
        return pgddl.load_manifest(ddl).steps[0]


class PreflightVerdicts(unittest.TestCase):
    def test_existing_table_exact_and_metadata_conflict(self):
        s=step('CREATE TABLE movgerpendfinc (mgpc_transacao varchar(16) NOT NULL)')
        for state,expected in [('verified','EQUIVALENTE'),('mismatch','DIVERGENTE'),('unsupported','NAO_COMPROVAVEL')]:
            with self.subTest(state=state), patch('preflight_existing.table_verify.inspect',return_value=SimpleNamespace(state=state,reason='owner, ACL, índices',evidence={'table':'public.movgerpendfinc'})):
                f=pre.inspect(None,s,'public',(1,'r'))
                self.assertEqual(f.status,expected)
                self.assertTrue(f.blocking)
        self.assertIsNone(pre.inspect(None,s,'public',None))
        self.assertEqual(pre.inspect(None,s,'public',(1,'v')).status,'DIVERGENTE')

    def test_columns_only_when_already_present(self):
        s=step('ALTER TABLE pendfincobapi ADD COLUMN pfca_release NUMERIC(15,0)')
        self.assertIsNone(pre.inspect(None,s,'public',None))
        self.assertIsNone(pre.inspect(None,s,'public',(1,'r'),{'other':('integer',False,False)}))
        self.assertEqual(pre.inspect(None,s,'public',(1,'r')).status,'NAO_COMPROVAVEL')
        for state,expected in [('verified','EQUIVALENTE'),('mismatch','DIVERGENTE'),('unsupported','NAO_COMPROVAVEL')]:
            with self.subTest(state=state), patch('preflight_existing.column_verify.inspect',return_value=SimpleNamespace(state=state,reason='precisão ou DEFAULT divergente',evidence={})):
                self.assertEqual(pre.inspect(None,s,'public',(1,'r'),{'pfca_release':('numeric(15,0)',False,False)}).status,expected)
        self.assertEqual(pre.inspect(None,s,'public',(1,'p'),{'pfca_release':('numeric(15,0)',False,False)}).status,'DIVERGENTE')

    def test_index_simple_exact_vs_other_table_and_unique_mismatch(self):
        s=step('CREATE INDEX idx ON tab(c)')
        for state,expected in [('verified','EQUIVALENTE'),('mismatch','DIVERGENTE'),('unsupported','NAO_COMPROVAVEL'),('absent',None)]:
            with self.subTest(state=state), patch('preflight_existing.index_verify.inspect',return_value=SimpleNamespace(state=state,reason='índice de outra tabela ou UNIQUE divergente',evidence={})):
                finding=pre.inspect(None,s,'public',(1,'r'))
                self.assertEqual(finding.status if finding else None,expected)
        complex_s=step('CREATE INDEX idx ON tab(lower(c))')
        catalog=MagicMock()
        catalog.execute.return_value.fetchone.return_value=('i',)
        self.assertEqual(pre.inspect(catalog,complex_s,'public',(1,'r')).status,'NAO_COMPROVAVEL')
        catalog.execute.return_value.fetchone.return_value=None
        self.assertIsNone(pre.inspect(catalog,complex_s,'public',(1,'r')))

    def test_existing_sequence_is_manual_and_alter_type_untouched(self):
        s=step('CREATE SEQUENCE sq')
        self.assertIsNone(pre.inspect(None,s,'public',None))
        self.assertEqual(pre.inspect(None,s,'public',(2,'S')).status,'REVISAO_MANUAL')
        s=step('ALTER TABLE tab ALTER COLUMN c TYPE VARCHAR(16)')
        self.assertIsNone(pre.inspect(None,s,'public',(1,'r')))

    def test_dry_run_prioritizes_first_blocking_step_and_preserves_all_checks(self):
        with tempfile.TemporaryDirectory() as folder:
            ddl=Path(folder)/'file.ddl'
            ddl.write_text('''ALTER TABLE pendfincobapi ADD COLUMN pfca_release NUMERIC(15,0);
                CREATE TABLE movgerpendfinc (mgpc_transacao VARCHAR(16) NOT NULL);
                CREATE INDEX sample_idx ON movgerpendfinc(mgpc_transacao);''')
            m=pgddl.load_manifest(ddl)
            args=SimpleNamespace(schema='public',max_steps=0,verbose=False,locks_only=False)
            def info(conn,t):
                return (1,'r')
            def snapshot(conn,oid):
                return ((0,0,8192), {'pfca_release':('numeric(15,0)',False,False)}, [])
            def guard(conn,s,schema,info,columns):
                return [pre.Finding('EQUIVALENTE','public.pendfincobapi.pfca_release','OK'),
                        pre.Finding('DIVERGENTE','public.movgerpendfinc','acl presente'),
                        pre.Finding('DIVERGENTE','public.sample_idx','chaves incompatíveis')][s.number-1]
            with patch('pgddl.read_state',return_value=0),patch('pgddl.relation_info',side_effect=info),patch('pgddl.lock_snapshot',return_value=[]),patch('pgddl.structural_snapshot',side_effect=snapshot),patch('pgddl.structural_findings',return_value=[]),patch('pgddl.preflight_existing.inspect',side_effect=guard), self.assertLogs('pgddl',level='INFO') as log:
                self.assertEqual(pgddl.dry_run(None,args,m,('public','file.ddl'),'postgres'),4)
            rendered='\n'.join(log.output)
            self.assertIn('EQUIVALENTE=1',rendered)
            self.assertIn('DIVERGENTE=2',rendered)
            self.assertIn('PRIMEIRO BLOQUEIO PROVÁVEL (CREATE/ADD): passo 1',rendered)
            self.assertIn('DRY RUN: IMPEDIMENTOS PARA APPLY',rendered)
            self.assertIn('BLOQUEIOS CONFIRMADOS NESTA FOTOGRAFIA',rendered)
            self.assertNotIn('  [%04d] linha %d | %s | %s | %s 1 0 ALTER_TYPE_REVISAR',rendered)

    def test_no_false_assurance_without_inspection(self):
        m=pgddl.Manifest(Path('a.ddl'),'utf-8','checksum',(step('CREATE TABLE xyz (x integer)'),))
        args=SimpleNamespace(schema='public',max_steps=0,verbose=False,locks_only=True)
        with patch('pgddl.read_state',return_value=None),patch('pgddl.relation_info',return_value=None),patch('pgddl.lock_snapshot',return_value=[]),patch('pgddl.preflight_existing.inspect') as check:
            self.assertEqual(pgddl.dry_run(None,args,m,('public','a'),'postgres'),0)
            check.assert_not_called()

    def test_dry_run_never_alters_types(self):
        s=step('ALTER TABLE tab ALTER COLUMN c TYPE VARCHAR(10)')
        self.assertIsNone(pre.inspect(None,s,'public',(1,'r'),{'c':('character varying(16)',False,False)}))


if __name__=='__main__': unittest.main()
