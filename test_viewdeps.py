import unittest
from unittest.mock import Mock, patch
import sys
import tempfile
from pathlib import Path
import json
import os
import types
import viewdeps

class ViewDependencyTests(unittest.TestCase):
    def test_topological_diamond(self):
        self.assertEqual(viewdeps.topo([4,3,2,1],[(1,2),(1,3),(2,4),(3,4)]),[1,2,3,4])
    def test_cycle(self):
        with self.assertRaises(viewdeps.DependencyError): viewdeps.topo([1,2],[(1,2),(2,1)])
    def test_distinct_cross_schema_chain(self):
        conn=Mock(); conn.execute.return_value.fetchall.return_value=[(5,'a','v','v','owner',True,True,None),(6,'b','mv','m','owner',False,False,5),(7,'c','v2','v','owner',True,False,6)]
        nodes,edges=viewdeps.discover(conn,1,'column')
        self.assertEqual([x['oid'] for x in nodes],[5,6,7]); self.assertEqual(edges,[(5,6),(6,7)])
        self.assertEqual(nodes[1]['kind'],'m')
        with self.assertLogs('pgddl',level='WARNING') as logs: viewdeps.report(nodes,20)
        self.assertIn('!!! MATERIALIZED VIEW !!!',' '.join(logs.output))
    def test_interface_widening(self):
        old=[(1,'name',1043,24,100,'character varying(20)',None,False)]
        new=[(1,'name',1043,44,100,'character varying(40)',None,False)]
        self.assertTrue(viewdeps.interface_ok(old,new)); self.assertFalse(viewdeps.interface_ok(new,old))
        self.assertFalse(viewdeps.interface_ok(old,[(1,'name',25,-1,100,'text',None,False)]))
        self.assertFalse(viewdeps.interface_ok(old,[(1,'name',1043,44,101,'character varying(40)',None,False)]))
    def test_bounded_varchar_explicit_approval_only(self):
        old=[(75,'mprd_piscofinsenttransacao',1043,-1,100,'character varying',None,False)]
        new=[(75,'mprd_piscofinsenttransacao',1043,20,100,'character varying(16)',None,False)]
        approval={'mprd_piscofinsenttransacao'}
        self.assertFalse(viewdeps.interface_ok(old,new))
        self.assertTrue(viewdeps.interface_ok(old,new,approval))
        self.assertFalse(viewdeps.interface_ok(old,new,{'outro_campo'}))
        # Explicit permission does not authorize a different type, changed name,
        # changed collation, shortened bounded varchar or non-positive length.
        self.assertFalse(viewdeps.interface_ok(old,[(75,'mprd_piscofinsenttransacao',25,-1,100,'text',None,False)],approval))
        self.assertFalse(viewdeps.interface_ok(old,[(75,'outro',1043,20,100,'character varying(16)',None,False)],approval))
        self.assertFalse(viewdeps.interface_ok(old,[(75,'mprd_piscofinsenttransacao',1043,20,101,'character varying(16)',None,False)],approval))
        self.assertFalse(viewdeps.interface_ok(old,[(75,'mprd_piscofinsenttransacao',1043,4,100,'character varying(0)',None,False)],approval))
        before=[(75,'mprd_piscofinsenttransacao',1043,24,100,'character varying(20)',None,False)]
        after=[(75,'mprd_piscofinsenttransacao',1043,16,100,'character varying(12)',None,False)]
        self.assertFalse(viewdeps.interface_ok(before,after,approval))

    def test_approval_cannot_hide_other_drift(self):
        old=dict(schema='public',name='movprodd13',issues=[],columns=[(75,'mprd_piscofinsenttransacao',1043,-1,100,'character varying',None,False)],acl=[(0,'owner','app','SELECT',False)],options=[],comment=None,definition='SELECT x')
        new=dict(old,columns=[(75,'mprd_piscofinsenttransacao',1043,20,100,'character varying(16)',None,False)],acl=[])
        changes=viewdeps.validation_differences(old,new,{'mprd_piscofinsenttransacao'})
        self.assertEqual(len(changes),1)
        self.assertTrue(changes[0].startswith('ACL:'))
        self.assertEqual(viewdeps.validation_differences(old,dict(new,acl=old['acl']),{'mprd_piscofinsenttransacao'}),[])

    def test_process_approved_varchar_emits_audit_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn=Mock(); conn.execute.return_value.fetchone.side_effect=[('public',),(True,),(99,)]
            node=dict(oid=42,schema='public',name='movprodd13',owner='erp',kind='v')
            before=dict(node,issues=[],columns=[(75,'mprd_piscofinsenttransacao',1043,-1,100,'character varying',None,False)],
                        acl=[],options=[],comment=None,definition='SELECT x FROM a UNION ALL SELECT x FROM b')
            after=dict(before,columns=[(75,'mprd_piscofinsenttransacao',1043,20,100,'character varying(16)',None,False)])
            args=types.SimpleNamespace(lock_timeout=3,_hierarchy=False,
                   _rediscover=Mock(return_value=([node],[])),
                   allow_view_varchar_bound=['public.movprodd13.mprd_piscofinsenttransacao'])
            step=types.SimpleNamespace(number=1167,sql='ALTER TABLE movprodd1213 ALTER COLUMN x TYPE varchar(16)')
            manifest=types.SimpleNamespace(digest='abc123')
            fake_sql=types.SimpleNamespace(SQL=lambda x:x)
            with patch.dict(sys.modules,{'psycopg':types.SimpleNamespace(sql=fake_sql)}), \
                 patch.object(viewdeps,'snapshot',side_effect=[before,before,after]), \
                 patch.object(viewdeps,'qname',return_value='public.movprodd13'), \
                 patch.object(viewdeps,'statements',return_value=[]), \
                 patch.object(viewdeps,'report'), \
                 patch.object(viewdeps,'write_backup',return_value=tmp):
                with self.assertLogs('pgddl',level='WARNING') as logs:
                    self.assertEqual(viewdeps.process(conn,[node],[],args,step,manifest,rebuild=True),tmp)
            record=Path(tmp)/'approved-view-interface-step-1167-view-001.json'
            self.assertTrue(record.exists())
            info=json.loads(record.read_text())
            self.assertEqual(info['manifest_sha256'],'abc123')
            self.assertEqual(info['changes'][0]['before_typmod'],-1)
            self.assertEqual(info['changes'][0]['after_typmod'],20)
            self.assertIn('EXPLICITAMENTE AUTORIZADA',' '.join(logs.output))

    def test_process_verified_union_rebuild_and_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn=Mock()
            # current_search_path, is_superuser, new_view_oid; source catalog rows
            conn.execute.return_value.fetchone.side_effect=[('public',),(True,),(99,),
                (70,'r',1043,20,100),(71,'r',1043,20,100)]
            node=dict(oid=42,schema='public',name='movprodd14',owner='erp',kind='v')
            before=dict(node,issues=[],columns=[(1,'c',1043,-1,100,'character varying',None,False)],
                acl=[],options=[],comment=None,
                definition='SELECT a.c FROM public.a UNION ALL SELECT b.c FROM public.b')
            after=dict(before,columns=[(1,'c',1043,20,100,'character varying(16)',None,False)])
            args=types.SimpleNamespace(lock_timeout=3,_hierarchy=False,
                _rediscover=Mock(return_value=([node],[])),
                allow_view_varchar_bound=[],view_interface_policy='verified-union',
                _changed_table_oid=70,_changed_column='c',
                _changed_request_type='character varying(16)')
            step=types.SimpleNamespace(number=2236,sql='ALTER TABLE a ALTER COLUMN c TYPE VARCHAR(16)')
            manifest=types.SimpleNamespace(digest='sha-hash')
            fake_sql=types.SimpleNamespace(SQL=lambda x:x)
            with patch.dict(sys.modules,{'psycopg':types.SimpleNamespace(sql=fake_sql)}), \
                 patch.object(viewdeps,'snapshot',side_effect=[before,before,after]), \
                 patch.object(viewdeps,'qname',return_value='public.movprodd14'), \
                 patch.object(viewdeps,'statements',return_value=[]), \
                 patch.object(viewdeps,'report'), \
                 patch.object(viewdeps,'write_backup',return_value=tmp):
                with self.assertLogs('pgddl',level='WARNING') as logs:
                    self.assertEqual(viewdeps.process(conn,[node],[],args,step,manifest,rebuild=True),tmp)
            info=json.loads((Path(tmp)/'approved-view-interface-step-2236-view-001.json').read_text())
            self.assertEqual(info['changes'][0]['authorization'],'verified-union')
            self.assertEqual(len(info['changes'][0]['verified_sources']),2)
            self.assertIn('AUTOMATICAMENTE COMPROVADA',' '.join(logs.output))

    def test_process_verified_union_strict_fallback_rolls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn=Mock()
            conn.execute.return_value.fetchone.side_effect=[('public',),(True,),(99,)]
            node=dict(oid=42,schema='public',name='movprodd14',owner='erp',kind='v')
            before=dict(node,issues=[],columns=[(1,'c',1043,-1,100,'character varying',None,False)],
                acl=[],options=[],comment=None,definition='SELECT a.c FROM public.a UNION ALL SELECT b.c FROM public.b WHERE c IS NOT NULL')
            after=dict(before,columns=[(1,'c',1043,20,100,'character varying(16)',None,False)])
            args=types.SimpleNamespace(lock_timeout=3,_hierarchy=False,
                _rediscover=Mock(return_value=([node],[])),view_interface_policy='verified-union',
                allow_view_varchar_bound=[],_changed_table_oid=70,
                _changed_column='c',_changed_request_type='character varying(16)')
            step=types.SimpleNamespace(number=2236,sql='ALTER TABLE a ALTER COLUMN c TYPE VARCHAR(16)')
            manifest=types.SimpleNamespace(digest='sha-hash')
            fake_sql=types.SimpleNamespace(SQL=lambda x:x)
            with patch.dict(sys.modules,{'psycopg':types.SimpleNamespace(sql=fake_sql)}), \
                 patch.object(viewdeps,'snapshot',side_effect=[before,before,after]), \
                 patch.object(viewdeps,'qname',return_value='public.movprodd14'), \
                 patch.object(viewdeps,'statements',return_value=[]), \
                 patch.object(viewdeps,'report'), \
                 patch.object(viewdeps,'write_backup',return_value=tmp):
                with self.assertRaisesRegex(viewdeps.DependencyError,'Validação de view divergente'):
                    viewdeps.process(conn,[node],[],args,step,manifest,rebuild=True)
            self.assertFalse((Path(tmp)/'approved-view-interface-step-2236-view-001.json').exists())
            detail=json.loads((Path(tmp)/'validation-step-2236-view-001.json').read_text())
            self.assertIn('análise UNION ALL:', ' '.join(detail['reasons']))

    def test_diagnostic_backup_unique_and_matview_only(self):
        with tempfile.TemporaryDirectory() as directory:
            args=types.SimpleNamespace(backup_dir=directory,dbname='erp',schema='public')
            step=types.SimpleNamespace(number=20,sql='ALTER TABLE t ALTER COLUMN c TYPE VARCHAR(40)')
            manifest=types.SimpleNamespace(digest='hash')
            nodes=[{'kind':'m','issues':['MATERIALIZED VIEW'],'definition':'SELECT 1','indexes':['CREATE INDEX ...'],'populated':True}]
            a=Path(viewdeps.write_backup(None,nodes,[],args,step,manifest)); b=Path(viewdeps.write_backup(None,nodes,[],args,step,manifest))
            self.assertNotEqual(a,b); self.assertRegex(a.name,r'^\d\d-\d\d-\d{4}_\d\d[:\-]\d\d_step-0020_')
            self.assertTrue((a/'LEIA-ME.txt').exists()); self.assertFalse((a/'restore-views.sql').exists())
            self.assertEqual(json.loads((a/'views.json').read_text())['views'][0]['kind'],'m')
            if os.name != 'nt': self.assertEqual((a/'views.json').stat().st_mode&0o777,0o600)

    def test_unpopulated_materialized_view_rebuild_transactionally(self):
        conn=Mock()
        conn.execute.return_value.fetchone.side_effect=[('public',),(True,),(77,)]
        node=dict(oid=42,schema='public',name='cache_vazia',owner='postgres',kind='m',populated=False)
        captured=dict(node,issues=[],columns=[],acl=[],options=[],comment=None,
                      definition='SELECT c FROM public.t',indexes=[],
                      materialized_storage=('p',0,'heap'))
        args=types.SimpleNamespace(lock_timeout=3,_hierarchy=False,
                                   _rediscover=Mock(return_value=([node],[])),
                                   view_interface_policy='strict',allow_view_varchar_bound=[])
        step=types.SimpleNamespace(number=20,sql='ALTER TABLE public.t ALTER COLUMN c TYPE varchar(40)')
        class SqlText(str):
            def format(self,*values): return SqlText(super().format(*values))
            def as_string(self, conn): return str(self)
        fake_sql=types.SimpleNamespace(SQL=SqlText)
        commands=[SqlText('CREATE MATERIALIZED VIEW public.cache_vazia AS SELECT c FROM public.t WITH NO DATA')]
        with patch.dict(sys.modules,{'psycopg':types.SimpleNamespace(sql=fake_sql)}), \
             patch.object(viewdeps,'snapshot',side_effect=[captured,captured,captured]), \
             patch.object(viewdeps,'qname',return_value='public.cache_vazia'), \
             patch.object(viewdeps,'statements',return_value=commands), \
             patch.object(viewdeps,'report'), \
             patch.object(viewdeps,'write_backup',return_value='/backup'):
            with self.assertLogs('pgddl',level='WARNING') as logs:
                self.assertEqual(viewdeps.process(conn,[node],[],args,step,None,rebuild=True),'/backup')
        calls=[call.args[0] for call in conn.execute.call_args_list]
        self.assertIn('DROP MATERIALIZED VIEW public.cache_vazia RESTRICT',calls)
        self.assertIn('CREATE MATERIALIZED VIEW public.cache_vazia AS SELECT c FROM public.t WITH NO DATA',calls)
        self.assertLess(calls.index('DROP MATERIALIZED VIEW public.cache_vazia RESTRICT'), calls.index(step.sql))
        self.assertLess(calls.index(step.sql), calls.index('CREATE MATERIALIZED VIEW public.cache_vazia AS SELECT c FROM public.t WITH NO DATA'))
        self.assertTrue(any('AGUARDE: recriando VIEW MATERIALIZADA' in msg for msg in logs.output))

    def test_snapshot_materialized_catalog_metadata(self):
        def fetch(kind='m',populated=False,index_rows=(),options=None,storage=('p',0,'heap')):
            conn=Mock()
            cursors=[]
            for row,rows in [
                ((' SELECT c FROM public.t',options,None,'postgres',kind,populated,
                  False,False,False,False,False),None),
                (None,[(1,'c',1043,24,100,'character varying(20)',None,False)]),
                (None,list(index_rows)),
                (storage,None),
            ]:
                cur=Mock(); cur.fetchone.return_value=row; cur.fetchall.return_value=rows
                cursors.append(cur)
            conn.execute.side_effect=cursors
            node=dict(oid=22,schema='public',name='mv',owner='postgres',kind=kind,populated=populated)
            with patch.object(viewdeps,'acl',return_value=[]):
                return viewdeps.snapshot(conn,node)
        plain=fetch()
        self.assertEqual(plain['issues'],[])
        self.assertEqual(plain['materialized_storage'],('p',0,'heap'))
        self.assertFalse(plain['populated'])
        self.assertTrue(any('populada' in reason for reason in fetch(populated=True)['issues']))
        self.assertTrue(any('índices' in reason for reason in fetch(index_rows=[('CREATE INDEX x',)])['issues']))
        self.assertTrue(any('tablespace' in reason for reason in fetch(storage=('p',123,'heap'))['issues']))
        self.assertTrue(any('opções' in reason for reason in fetch(options=['fillfactor=90'])['issues']))

    def test_populated_materialized_view_blocks_before_drop(self):
        conn=Mock(); conn.execute.return_value.fetchone.return_value=('public',)
        node=dict(oid=42,schema='public',name='cache_populada',owner='postgres',kind='m',populated=True)
        captured=dict(node,issues=['MATERIALIZED VIEW populada'],columns=[],acl=[],options=[],
                      comment=None,definition='SELECT c FROM t',indexes=[],materialized_storage=('p',0,'heap'))
        args=types.SimpleNamespace(lock_timeout=3,_hierarchy=False)
        step=types.SimpleNamespace(number=20,sql='ALTER TABLE public.t ALTER COLUMN c TYPE varchar(40)')
        with patch.dict(sys.modules,{'psycopg':types.SimpleNamespace(sql=Mock())}), \
             patch.object(viewdeps,'snapshot',return_value=captured), \
             patch.object(viewdeps,'report'), \
             patch.object(viewdeps,'write_backup',return_value='/backup'):
            with self.assertRaisesRegex(viewdeps.DependencyError,'MATERIALIZED VIEW populada'):
                viewdeps.process(conn,[node],[],args,step,None,rebuild=True)
        self.assertFalse(any('DROP' in str(c.args[0]) for c in conn.execute.call_args_list))

    def test_materialized_population_and_storage_changes_are_fatal(self):
        base=dict(kind='m',issues=[],columns=[],acl=[],options=[],comment=None,
                  definition='SELECT 1',populated=False,indexes=[],materialized_storage=('p',0,'heap'))
        self.assertTrue(any('população' in d for d in viewdeps.validation_differences(base,dict(base,populated=True))))
        self.assertTrue(any('armazenamento' in d for d in viewdeps.validation_differences(base,dict(base,materialized_storage=('p',99,'heap')))))

    def test_rebuild_no_recursive_lock_and_backup_before_drop(self):
        conn=Mock()
        conn.execute.return_value.fetchone.side_effect=[('public',),(True,),(42,)]
        node=dict(oid=42,schema='bi',name='itens',owner='reader',kind='v')
        captured=dict(node,issues=[],columns=[],acl=[],options=[],comment=None,definition='SELECT 1')
        args=types.SimpleNamespace(lock_timeout=3,_hierarchy=False,_rediscover=Mock(return_value=([node],[])))
        step=types.SimpleNamespace(number=20,sql='ALTER TABLE t ALTER COLUMN c TYPE VARCHAR(40)')
        fake_sql=types.SimpleNamespace(SQL=lambda x:x)
        with patch.dict(sys.modules,{'psycopg':types.SimpleNamespace(sql=fake_sql)}), patch.object(viewdeps,'snapshot',return_value=captured), patch.object(viewdeps,'qname',return_value='bi.itens'), patch.object(viewdeps,'statements',return_value=[]), patch.object(viewdeps,'report'), patch.object(viewdeps,'write_backup',side_effect=lambda *a: conn.execute('BACKUP') and '/backup'):
            self.assertEqual(viewdeps.process(conn,[node],[],args,step,None,rebuild=True),'/backup')
        calls=[c.args[0] for c in conn.execute.call_args_list]
        self.assertFalse(any(c.startswith('LOCK TABLE') for c in calls))
        self.assertLess(calls.index('BACKUP'),calls.index('DROP VIEW bi.itens RESTRICT'))
        self.assertLess(calls.index('DROP VIEW bi.itens RESTRICT'),calls.index(step.sql))
        self.assertEqual(args._rediscover.call_count,2)

    def test_rebuild_detects_metadata_change_before_drop(self):
        conn=Mock(); conn.execute.return_value.fetchone.side_effect=[('public',),(True,)]
        node=dict(oid=42,schema='bi',name='itens',owner='reader',kind='v')
        captured=dict(node,issues=[],definition='SELECT 1')
        args=types.SimpleNamespace(lock_timeout=3,_hierarchy=False,_rediscover=Mock(return_value=([node],[])))
        step=types.SimpleNamespace(number=20,sql='ALTER TABLE t ALTER COLUMN c TYPE varchar(40)')
        with patch.dict(sys.modules,{'psycopg':types.SimpleNamespace(sql=Mock())}), patch.object(viewdeps,'snapshot',side_effect=[captured,dict(captured,definition='SELECT 2')]), patch.object(viewdeps,'report'), patch.object(viewdeps,'write_backup',return_value='/backup'):
            with self.assertRaisesRegex(viewdeps.DependencyError,'Metadados mudaram'):
                viewdeps.process(conn,[node],[],args,step,None,rebuild=True)
        self.assertFalse(any(str(c.args[0]).startswith('DROP VIEW') for c in conn.execute.call_args_list))


    def test_diagnostic_identifies_union_varchar_typmod(self):
        before=dict(schema='public',name='movprodd13',issues=[],columns=[(75,'mprd_piscofinsenttransacao',1043,-1,100,'character varying',None,False)],acl=[],options=[],comment=None,definition='SELECT x FROM a UNION ALL SELECT x FROM b')
        after=dict(before,columns=[(75,'mprd_piscofinsenttransacao',1043,20,100,'character varying(16)',None,False)])
        self.assertFalse(viewdeps.interface_ok(before['columns'],after['columns']))
        differences=viewdeps.validation_differences(before,after)
        self.assertEqual(len(differences),1)
        self.assertIn('typmod=-1',differences[0]);self.assertIn('typmod=20',differences[0])
        with tempfile.TemporaryDirectory() as tmp:
            output=viewdeps.write_validation_diagnostic(tmp,types.SimpleNamespace(number=1167),1,before,after,differences)
            info=json.loads(Path(output).read_text(encoding='utf-8'))
            self.assertEqual(info['step'],1167);self.assertEqual(info['old_columns'][0]['typmod'],-1)
            self.assertEqual(info['new_columns'][0]['typmod'],20)
            if os.name!='nt': self.assertEqual(Path(output).stat().st_mode & 0o777,0o600)

    def test_diagnostic_detects_other_drift(self):
        original=dict(schema='public',name='v',issues=[],columns=[],acl=[(0,'owner','reader','SELECT',False)],options=[],comment=None,definition='SELECT 1')
        recreated=dict(original,acl=[],definition='SELECT 2')
        labels=viewdeps.validation_differences(original,recreated)
        self.assertEqual(len(labels),2)
        self.assertTrue(any(label.startswith('ACL:') for label in labels))
        self.assertTrue(any(label.startswith('definição:') for label in labels))

if __name__=='__main__': unittest.main()
