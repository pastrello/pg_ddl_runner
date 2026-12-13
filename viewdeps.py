"""Conservative transactional rebuild of ordinary views and safely empty materialized views (PostgreSQL 13+)."""
import datetime
import json
import os
from pathlib import Path
import tempfile
import platform_paths
import union_validator
import logging
from contextlib import contextmanager
import threading
import time

LOG = logging.getLogger('pgddl')

class DependencyError(Exception):
    pass


@contextmanager
def progress_notice(node, *, phase="criando", interval=15):
    """Operator heartbeat without reading/querying the connection from another thread."""
    kind='VIEW MATERIALIZADA' if node['kind']=='m' else 'VIEW'
    qualified=node['schema']+'.'+node['name']
    start=time.monotonic()
    done=threading.Event()
    def notify():
        while not done.wait(interval):
            LOG.warning('AGUARDE: recriando %s %s (etapa: %s); decorrido %.0fs. O processo segue em execução.',
                        kind,qualified,phase,time.monotonic()-start)
    LOG.warning('AGUARDE: recriando %s %s (etapa: %s); aguarde a validação e a confirmação transacional.',kind,qualified,phase)
    thread=threading.Thread(target=notify,daemon=True,name='pgddl-view-rebuild-status')
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join(timeout=1)
        LOG.info('RECRIAÇÃO %s %s: etapa %s encerrada em %.2fs.',kind,qualified,phase,time.monotonic()-start)


def topo(nodes, edges):
    """Parents before dependent children, no recursion/path explosion."""
    pending = {n: set() for n in nodes}
    for parent, child in edges:
        if parent != child and parent in pending and child in pending:
            pending[child].add(parent)
    result = []
    while pending:
        ready = sorted(n for n, parents in pending.items() if not parents)
        if not ready:
            raise DependencyError('Ciclo entre views: reconstrução automática recusada.')
        result.extend(ready)
        for n in ready: del pending[n]
        for parents in pending.values(): parents.difference_update(ready)
    return result


def discover(conn, oid, col, only=False):
    rows = conn.execute('''WITH RECURSIVE base(oid) AS (
        SELECT %s::oid UNION SELECT i.inhrelid FROM pg_catalog.pg_inherits i JOIN base b ON b.oid=i.inhparent WHERE NOT %s::boolean
      ), edges AS (
        SELECT DISTINCT d.refobjid AS parent,r.ev_class AS child,d.refobjsubid AS subid
        FROM pg_catalog.pg_depend d JOIN pg_catalog.pg_rewrite r ON r.oid=d.objid
        JOIN pg_catalog.pg_class c ON c.oid=r.ev_class
        WHERE d.classid='pg_catalog.pg_rewrite'::regclass AND d.refclassid='pg_catalog.pg_class'::regclass
          AND r.rulename='_RETURN' AND c.relkind IN ('v','m') AND d.refobjid<>r.ev_class
      ), seed AS (
        SELECT DISTINCT e.child FROM edges e JOIN base b ON b.oid=e.parent
        JOIN pg_catalog.pg_attribute a ON a.attrelid=b.oid AND a.attnum=e.subid
        WHERE a.attname=%s AND NOT a.attisdropped
      ), nodes(oid) AS (
        SELECT child FROM seed UNION SELECT e.child FROM edges e JOIN nodes n ON n.oid=e.parent
      ) SELECT DISTINCT c.oid,ns.nspname,c.relname,c.relkind,pg_catalog.pg_get_userbyid(c.relowner),
        c.relispopulated, EXISTS(SELECT 1 FROM seed s WHERE s.child=c.oid), e.parent
      FROM nodes n JOIN pg_catalog.pg_class c ON c.oid=n.oid
      JOIN pg_catalog.pg_namespace ns ON ns.oid=c.relnamespace
      LEFT JOIN edges e ON e.child=c.oid AND e.parent IN (SELECT oid FROM nodes)
      ORDER BY c.oid,e.parent''',(oid,only,col)).fetchall()
    nodes, edges = {}, set()
    for oid, ns, name, kind, owner, populated, direct, parent in rows:
        nodes[oid] = dict(oid=oid,schema=ns,name=name,kind=kind,owner=owner,populated=populated,direct=direct)
        if parent is not None: edges.add((parent,oid))
    return [nodes[n] for n in topo(nodes,edges)], sorted(edges)


def report(nodes, step):
    for n in nodes:
        if n['kind']=='m':
            LOG.warning('[%04d] !!! MATERIALIZED VIEW !!! %s.%s owner=%s populada=%s | %s',step,n['schema'],n['name'],n['owner'],n['populated'], 'BLOQUEIO SE POPULADA: dados não são recalculados automaticamente' if n['populated'] else 'ELEGÍVEL SOMENTE se vazia e sem metadados não suportados')
        else:
            LOG.warning('[%04d] DEPENDÊNCIA VIEW %s.%s owner=%s (%s)',step,n['schema'],n['name'],n['owner'],'direta' if n['direct'] else 'indireta')
    if nodes: LOG.warning('[%04d] DEPENDÊNCIAS: views=%s MATERIALIZED VIEWS=%s',step,sum(n['kind']=='v' for n in nodes),sum(n['kind']=='m' for n in nodes))


def acl(conn, oid):
    return conn.execute('''SELECT 0 AS attnum, pg_catalog.pg_get_userbyid(x.grantor) AS grantor,
        CASE WHEN x.grantee=0 THEN NULL ELSE pg_catalog.pg_get_userbyid(x.grantee) END AS grantee,x.privilege_type,x.is_grantable
      FROM pg_catalog.pg_class c CROSS JOIN LATERAL pg_catalog.aclexplode(coalesce(c.relacl,pg_catalog.acldefault('r',c.relowner))) x WHERE c.oid=%s
      UNION ALL SELECT a.attnum,pg_catalog.pg_get_userbyid(x.grantor),CASE WHEN x.grantee=0 THEN NULL ELSE pg_catalog.pg_get_userbyid(x.grantee) END,x.privilege_type,x.is_grantable
      FROM pg_catalog.pg_attribute a CROSS JOIN LATERAL pg_catalog.aclexplode(a.attacl) x WHERE a.attrelid=%s AND a.attnum>0 AND NOT a.attisdropped
      ORDER BY 1,2,3,4,5''',(oid,oid)).fetchall()


def snapshot(conn, node):
    oid=node['oid']
    row=conn.execute('''SELECT pg_catalog.pg_get_viewdef(c.oid,false),c.reloptions,pg_catalog.obj_description(c.oid,'pg_class'),
      pg_catalog.pg_get_userbyid(c.relowner), c.relkind,c.relispopulated,
      EXISTS(SELECT 1 FROM pg_catalog.pg_trigger WHERE tgrelid=c.oid),
      EXISTS(SELECT 1 FROM pg_catalog.pg_rewrite WHERE ev_class=c.oid AND rulename<>'_RETURN'),
      EXISTS(SELECT 1 FROM pg_catalog.pg_seclabel WHERE classoid='pg_catalog.pg_class'::regclass AND objoid=c.oid),
      EXISTS(SELECT 1 FROM pg_catalog.pg_depend WHERE classid='pg_catalog.pg_class'::regclass AND objid=c.oid AND deptype IN ('e','x')),
      EXISTS(SELECT 1 FROM pg_catalog.pg_depend d WHERE d.refclassid='pg_catalog.pg_class'::regclass AND d.refobjid=c.oid AND d.deptype IN ('a','i')
        AND NOT (d.classid='pg_catalog.pg_type'::regclass AND d.objid=c.reltype)
        AND NOT (d.classid='pg_catalog.pg_rewrite'::regclass AND EXISTS(SELECT 1 FROM pg_catalog.pg_rewrite r WHERE r.oid=d.objid AND r.ev_class=c.oid AND r.rulename='_RETURN')))
      FROM pg_catalog.pg_class c WHERE c.oid=%s''',(oid,)).fetchone()
    if not row: raise DependencyError('View desapareceu durante a análise; repita.')
    definition,options,comment,owner,kind,populated,*flags=row
    if (owner,kind)!=(node['owner'],node['kind']): raise DependencyError('View modificada durante a análise; repita.')
    cols=conn.execute('''SELECT attnum,attname,atttypid,atttypmod,attcollation,pg_catalog.format_type(atttypid,atttypmod),
      pg_catalog.col_description(attrelid,attnum),atthasdef
      FROM pg_catalog.pg_attribute WHERE attrelid=%s AND attnum>0 AND NOT attisdropped ORDER BY attnum''',(oid,)).fetchall()
    grants=acl(conn,oid)
    reasons=[label for flag,label in zip(flags,('triggers','regras adicionais','security labels','vínculo com extensão','dependência automática/interna adicional')) if flag]
    if any(c[7] for c in cols): reasons.append('default de coluna')
    if [c[0] for c in cols]!=list(range(1,len(cols)+1)): reasons.append('numeração de colunas não contínua')
    if any(g[1]!=owner for g in grants): reasons.append('GRANT com grantor diferente do owner')
    if any(g[3] not in ('SELECT','INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER','MAINTAIN') for g in grants): reasons.append('privilégio desconhecido')
    if any(o.split('=',1)[0] not in ('security_barrier','security_invoker','check_option') or '=' not in o for o in options or []): reasons.append('opção de view não suportada')
    if not definition: reasons.append('definição indisponível')
    indexes=conn.execute('SELECT pg_catalog.pg_get_indexdef(indexrelid) FROM pg_catalog.pg_index WHERE indrelid=%s ORDER BY indexrelid',(oid,)).fetchall()
    storage=None
    if kind=='m':
        # Populated MVs can contain an intentionally stale snapshot. Recomputing
        # with WITH DATA could change stored rows, even when no SQL UPDATE exists.
        # Only structurally simple MVs already WITH NO DATA can be recreated.
        storage=conn.execute('''SELECT c.relpersistence,c.reltablespace,am.amname
          FROM pg_catalog.pg_class c LEFT JOIN pg_catalog.pg_am am ON am.oid=c.relam
          WHERE c.oid=%s''',(oid,)).fetchone()
        if populated: reasons.append('MATERIALIZED VIEW populada: recalcular dados pode modificar resultados previamente materializados')
        if indexes: reasons.append('MATERIALIZED VIEW com índices: restauração automática de índices não homologada')
        if options: reasons.append('MATERIALIZED VIEW com opções de armazenamento: não suportado')
        if storage != ('p',0,'heap'): reasons.append('MATERIALIZED VIEW com tablespace, access method ou persistência não padrão')
    if indexes and kind=='v': reasons.append('índices inesperados')
    return dict(node,definition=definition,options=options or [],comment=comment,columns=cols,acl=grants,
                issues=reasons,indexes=[r[0] for r in indexes],populated=populated,materialized_storage=storage)


def qname(n):
    from psycopg import sql
    return sql.Identifier(n['schema'],n['name'])


def statements(conn, n):
    """Restoration SQL for supported views. No DROP in the backup file."""
    from psycopg import sql
    if n['issues']: raise DependencyError('Metadados não suportados: '+', '.join(n['issues']))
    q=qname(n); owner=sql.Identifier(n['owner'])
    cols=sql.SQL(', ').join(sql.Identifier(c[1]) for c in n['columns'])
    definition=n['definition'].rstrip().removesuffix(';')
    if n['kind']=='m':
        # WITH NO DATA is essential: never populate/refresh an MV implicitly.
        commands=[sql.SQL('CREATE MATERIALIZED VIEW {} ({}) AS {} WITH NO DATA').format(q,cols,sql.SQL(definition)),
                  sql.SQL('ALTER MATERIALIZED VIEW {} OWNER TO {}').format(q,owner)]
    else:
        commands=[sql.SQL('CREATE VIEW {} ({}) AS {}').format(q,cols,sql.SQL(definition)),
                  sql.SQL('ALTER VIEW {} OWNER TO {}').format(q,owner)]
    if n['options']:
        opts=sql.SQL(', ').join(sql.SQL('{} = {}').format(sql.Identifier(o.split('=',1)[0]),sql.Literal(o.split('=',1)[1])) for o in n['options'])
        commands.append(sql.SQL('ALTER VIEW {} SET ({})').format(q,opts))
    if n['comment'] is not None:
        kind=sql.SQL('MATERIALIZED VIEW' if n['kind']=='m' else 'VIEW')
        commands.append(sql.SQL('COMMENT ON {} {} IS {}').format(kind,q,sql.Literal(n['comment'])))
    for c in n['columns']:
        if c[6] is not None: commands.append(sql.SQL('COMMENT ON COLUMN {}.{} IS {}').format(q,sql.Identifier(c[1]),sql.Literal(c[6])))
    commands.append(sql.SQL('SET LOCAL ROLE {}').format(owner))
    # Remove any current defaults before applying the exact effective ACL.
    # Format qualified object names with %I; literal names inside DO body are quoted by SQL.Literal.
    body=sql.SQL('''DECLARE r record; rel oid; BEGIN
      SELECT c.oid INTO STRICT rel FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
       WHERE n.nspname={} AND c.relname={};
      FOR r IN SELECT DISTINCT x.grantee FROM pg_catalog.pg_class c CROSS JOIN LATERAL
       pg_catalog.aclexplode(coalesce(c.relacl,pg_catalog.acldefault('r',c.relowner))) x WHERE c.oid=rel
      LOOP EXECUTE pg_catalog.format('REVOKE ALL PRIVILEGES ON TABLE %I.%I FROM %s RESTRICT',{}, {},
       CASE WHEN r.grantee=0 THEN 'PUBLIC' ELSE pg_catalog.quote_ident(pg_catalog.pg_get_userbyid(r.grantee)) END); END LOOP;
      END;''').format(sql.Literal(n['schema']),sql.Literal(n['name']),sql.Literal(n['schema']),sql.Literal(n['name'])).as_string(conn)
    commands.append(sql.SQL('DO {}').format(sql.Literal(body)))
    colnames={c[0]:c[1] for c in n['columns']}
    for attnum,grantor,grantee,priv,grantable in n['acl']:
        # Snapshot has already allowlisted privileges and grantors.
        p=sql.SQL(priv) if not attnum else sql.SQL('{} ({})').format(sql.SQL(priv),sql.Identifier(colnames[attnum]))
        commands.append(sql.SQL('GRANT {} ON TABLE {} TO {}{}').format(p,q,sql.Identifier(grantee) if grantee is not None else sql.SQL('PUBLIC'),sql.SQL(' WITH GRANT OPTION' if grantable else '')))
    commands.append(sql.SQL('RESET ROLE'))
    return commands


def write_backup(conn, nodes, edges, args, step, manifest, reason=None):
    root=Path(args.backup_dir or (platform_paths.state_root()/'views'))
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    stamp=datetime.datetime.now().astimezone()
    directory=Path(tempfile.mkdtemp(prefix=platform_paths.timestamp_part(stamp)+f'_step-{step.number:04d}_',dir=root))
    def save(name,content):
        with os.fdopen(os.open(directory/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w',encoding='utf-8') as f:
            f.write(content); f.flush(); os.fsync(f.fileno())
    info=dict(timestamp=stamp.isoformat(),database=args.dbname,schema=args.schema,manifest_sha256=manifest.digest,step=step.number,ddl=step.sql,reason=reason,edges=edges,views=nodes)
    save('views.json',json.dumps(info,ensure_ascii=False,indent=2)+'\n')
    if reason or any(n['issues'] for n in nodes):
        save('LEIA-ME.txt','EXPORTAÇÃO DE DIAGNÓSTICO. Não é backup completo nem script de restauração. Materialized views: dados não exportados. Use pg_dump e resolução manual.\n')
    else:
        script=['-- Restauração apenas de views ausentes, na ordem de dependência. Revisar antes de executar.','BEGIN;','SET LOCAL search_path TO pg_catalog;','SET LOCAL standard_conforming_strings = on;']
        for n in nodes: script.extend(c.as_string(conn)+';' for c in statements(conn,n))
        script.append('COMMIT;')
        save('restore-views.sql','\n'.join(script)+'\n')
    # POSIX: fsync directory entries before DROP; Windows does not support
    # os.O_DIRECTORY/dir fsync via Python. File contents were flushed above.
    for p in (directory,root):
        platform_paths.sync_directory(p)
    LOG.info('BACKUP DE VIEWS: %s',directory)
    return str(directory)


def _approved_varchar_bound(a, b, approved_columns):
    """Only the explicit varchar-without-typmod -> varchar(N) transition.

    Even with approval, no other attribute (including base type, collation,
    position, name, default or comment) may change.
    """
    return (a[1] in approved_columns and a[2] == b[2] == 1043
            and a[3] == -1 and b[3] >= 5)


def interface_ok(old, new, approved_columns=()):
    # Strict by default; existing widening of bounded varchar stays allowed.
    # Optional exception MUST be scoped by the caller to a qualified view/column.
    if len(old) != len(new): return False
    for a, b in zip(old, new):
        if a[:3] != b[:3] or a[4] != b[4] or a[6:] != b[6:]: return False
        widened = (a[2] == b[2] == 1043 and a[3] >= 4
                   and (b[3] >= a[3] or b[3] == -1))
        if a[3] != b[3] and not widened and not _approved_varchar_bound(a, b, approved_columns):
            return False
    return True



def validation_differences(original, recreated, approved_columns=()):
    """Classify differences without relaxing the existing safety predicate."""
    from hashlib import sha256
    issues=[]
    if recreated['issues']:
        issues.append('novas restrições de metadados: ' + ', '.join(recreated['issues']))
    if original.get('kind','v') != recreated.get('kind','v'):
        issues.append('tipo de objeto alterado')
    if original.get('kind','v')=='m':
        if original['populated'] != recreated['populated']:
            issues.append('estado de população da MATERIALIZED VIEW alterado')
        if original.get('materialized_storage') != recreated.get('materialized_storage'):
            issues.append('armazenamento da MATERIALIZED VIEW alterado')
        if original['indexes'] != recreated['indexes']:
            issues.append('índices da MATERIALIZED VIEW alterados')
    if not interface_ok(original['columns'], recreated['columns'], approved_columns):
        old_cols=original['columns']; new_cols=recreated['columns']
        changes=[]
        for pos in range(max(len(old_cols),len(new_cols))):
            if pos>=len(old_cols) or pos>=len(new_cols):
                changes.append(f'quantidade de colunas {len(old_cols)} -> {len(new_cols)}');break
            a,b=old_cols[pos],new_cols[pos]
            if a[:3]!=b[:3] or a[3]!=b[3] or a[4]!=b[4] or a[6:]!=b[6:]:
                changes.append(f'{a[1]}: {a[5]} [typmod={a[3]}] -> {b[5]} [typmod={b[3]}]')
        issues.append('interface: ' + '; '.join(changes[:10]))
    if original['acl']!=recreated['acl']:
        from collections import Counter
        a=Counter(map(tuple,original['acl'])); b=Counter(map(tuple,recreated['acl']))
        missing=list((a-b).elements()); extra=list((b-a).elements())
        issues.append(f'ACL: faltantes={missing[:8]!r}; adicionais={extra[:8]!r}; totais={sum((a-b).values())}/{sum((b-a).values())}')
    if sorted(original['options'])!=sorted(recreated['options']):
        issues.append(f'options: {original["options"]!r} -> {recreated["options"]!r}')
    if original['comment']!=recreated['comment']:
        issues.append('comentário da view alterado')
    if original['definition']!=recreated['definition']:
        a=original['definition'].encode('utf-8'); b=recreated['definition'].encode('utf-8')
        issues.append(f'definição: SHA256 antigo={sha256(a).hexdigest()[:16]}, novo={sha256(b).hexdigest()[:16]} (SQL não exposto no log)')
    return issues


def write_validation_diagnostic(directory, step, view_number, old, new, reasons):
    """Write private evidence OUTSIDE the rolled-back transaction, as view backup already does."""
    import difflib
    base=Path(directory)
    record={
      'step':step.number, 'view':old['schema']+'.'+old['name'],
      'reasons':reasons,
      'old_columns':[dict(position=c[0],name=c[1],type=c[5],type_oid=c[2],typmod=c[3],collation=c[4],comment=c[6],has_default=c[7]) for c in old['columns']],
      'new_columns':[dict(position=c[0],name=c[1],type=c[5],type_oid=c[2],typmod=c[3],collation=c[4],comment=c[6],has_default=c[7]) for c in new['columns']],
      'old_acl':old['acl'],'new_acl':new['acl'],
      'old_options':old['options'],'new_options':new['options'],
      'old_issues':old['issues'],'new_issues':new['issues'],
      'definition_diff_first_200_lines':list(difflib.islice(difflib.unified_diff(
          old['definition'].splitlines(),new['definition'].splitlines(),
          fromfile='before',tofile='after',lineterm=''),200)) if old['definition'] != new['definition'] else [],
    }
    name=f'validation-step-{step.number:04d}-view-{view_number:03d}.json'
    target=base/name
    with os.fdopen(os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w',encoding='utf-8') as f:
        json.dump(record,f,ensure_ascii=False,indent=2,default=str)
        f.write('\n'); f.flush(); os.fsync(f.fileno())
    platform_paths.sync_directory(base)
    return str(target)

def process(conn, nodes, edges, args, step, manifest, rebuild=False):
    """Called inside caller's transaction; checkpoint remains in that transaction."""
    from psycopg import sql
    if not nodes: return None
    report(nodes,step.number)
    before_path=conn.execute("SELECT current_setting('search_path')").fetchone()[0]
    conn.execute('SET LOCAL search_path TO pg_catalog')
    reason=None
    if any(n['kind']=='m' and n['populated'] for n in nodes):
        reason='MATERIALIZED VIEW populada: não é seguro recalcular/descartar os dados materializados automaticamente.'
        LOG.error('[%04d] MATERIALIZED VIEW POPULADA: operação bloqueada ANTES do DROP. '
                  'A recriação exigiria reexecutar a consulta e poderia alterar os dados; '
                  'use diagnóstico e procedimento específico.',step.number)
    if rebuild and not reason:
        role_ok=conn.execute('SELECT session_user=current_user AND r.rolsuper FROM pg_catalog.pg_roles r WHERE r.rolname=current_user').fetchone()[0]
        if not role_ok: reason='Reconstrução automática exige superusuário sem SET ROLE prévio.'
        elif args._hierarchy: reason='Tabela com herança/partições: reconstrução automática desabilitada.'
    if rebuild and not reason:
        if args.lock_timeout <= 0:
            reason='Reconstrução exige --lock-timeout positivo.'
        else:
            # LOCK TABLE on views recursively locks underlying relations and checks
            # their privileges as the view owner. Do not use it here (0.4.1).
            # The caller holds the base table prelock; DROP VIEW takes its own locks.
            LOG.info('Pré-lock somente na tabela alvo; DROP VIEW com lock_timeout=%ss. Não execute DDL concorrente nas views.',args.lock_timeout)
            check_nodes, check_edges=args._rediscover()
            if check_nodes!=nodes or check_edges!=edges: raise DependencyError('Grafo de views mudou; nenhuma alteração aplicada.')
    captured=[snapshot(conn,n) for n in nodes]
    for n in captured:
        if rebuild and getattr(args, 'view_interface_policy', 'strict') == 'verified-union' and n['kind'] == 'v':
            try:
                branches = union_validator.parse_simple_union_all(n['definition'])
            except union_validator.UnionProofError:
                pass  # Not a supported simple UNION ALL: normal strict validation.
            else:
                LOG.info('VIEW UNION ALL CANDIDATA %s.%s: %d ramos, %d colunas; comprovação final somente após DDL',
                         n['schema'], n['name'], len(branches), len(branches[0].columns))
        if n['kind']=='m':
            LOG.warning('MATERIALIZED VIEW %s.%s: populada=%s, índices=%d; '
                        'recriação automática permitida APENAS com WITH NO DATA, sem índices nem metadados não suportados.',
                        n['schema'],n['name'],n['populated'],len(n['indexes']))
        if n['issues']: LOG.warning('VIEW %s.%s: %s',n['schema'],n['name'],', '.join(n['issues']))
    path=write_backup(conn,captured,edges,args,step,manifest,reason)
    if not rebuild:
        conn.execute("SELECT set_config('search_path',%s,true)",(before_path,))
        return path
    if reason or any(n['issues'] for n in captured): raise DependencyError(f'Reconstrução recusada: {reason or "metadados não suportados"} | backup={path}')
    # Recheck after local I/O. This detects visible changes, not a full guard
    # against concurrent external DDL: a maintenance window is required.
    check_nodes, check_edges=args._rediscover()
    if check_nodes!=nodes or check_edges!=edges: raise DependencyError(f'Grafo de views mudou após backup={path}; nenhuma alteração aplicada.')
    if [snapshot(conn,n) for n in nodes]!=captured:
        raise DependencyError(f'Metadados mudaram após backup={path}; nenhuma alteração aplicada.')
    # Auto-rebuild is the default only for proved-supported objects. RESTRICT
    # never deletes objects outside the captured dependency graph.
    LOG.warning('[%04d] RECONSTRUÇÃO TRANSACIONAL: %d views comuns, %d materializadas sem dados. '
                'Aguarde; qualquer falha reverte o DDL e a recriação.',step.number,
                sum(n['kind']=='v' for n in captured),sum(n['kind']=='m' for n in captured))
    for n in reversed(captured):
        obj='MATERIALIZED VIEW' if n['kind']=='m' else 'VIEW'
        LOG.info('VIEW BEGIN DROP %s RESTRICT %s.%s',obj,n['schema'],n['name'])
        command=sql.SQL('DROP {} {} RESTRICT').format(sql.SQL(obj),qname(n))
        if n['kind']=='m':
            with progress_notice(n,phase='DROP RESTRICT transacional'):
                conn.execute(command)
        else:
            conn.execute(command)
        LOG.info('VIEW OK DROP %s RESTRICT %s.%s',obj,n['schema'],n['name'])
    conn.execute("SELECT set_config('search_path',%s,true)",(before_path,))
    LOG.info('VIEW BEGIN DDL ORIGINAL passo=%04d',step.number)
    conn.execute(step.sql,prepare=True)
    LOG.info('VIEW OK DDL ORIGINAL passo=%04d',step.number)
    conn.execute('SET LOCAL search_path TO pg_catalog')
    for n in captured:
        for command in statements(conn,n):
            # Log the operation label, not the full view definition or comments.
            words=command.as_string(conn).split()
            label=' '.join(words[:2]) if words[0] not in ('DO','GRANT') else words[0]
            LOG.info('VIEW BEGIN %s %s.%s',label,n['schema'],n['name'])
            if n['kind']=='m' and words[:3]==['CREATE','MATERIALIZED','VIEW']:
                with progress_notice(n,phase='CREATE WITH NO DATA'):
                    conn.execute(command)
            else:
                conn.execute(command)
            LOG.info('VIEW OK %s %s.%s',label,n['schema'],n['name'])
        LOG.info('VIEW BEGIN VALIDATE %s.%s',n['schema'],n['name'])
        oid=conn.execute('SELECT c.oid FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace ns ON ns.oid=c.relnamespace WHERE ns.nspname=%s AND c.relname=%s',(n['schema'],n['name'])).fetchone()[0]
        new=snapshot(conn,dict(n,oid=oid))
        # Exact qualified approvals. The default is empty, thus strict.
        approvals=set()
        for qualified in getattr(args, 'allow_view_varchar_bound', ()):
            schema, view, column = qualified.split('.')
            if (schema, view) == (n['schema'], n['name']):
                approvals.add(column)
        # The optional auto-policy is restricted to a complete, deparsed,
        # schema-qualified UNION ALL of direct column references. Every branch
        # is verified in pg_catalog AFTER the DDL and BEFORE commit.
        auto_sources={}
        auto_failures=[]
        if getattr(args,'view_interface_policy','strict') == 'verified-union':
            for a,b in zip(n['columns'],new['columns']):
                if a[3] == -1 and b[3] >= 5 and a[2] == b[2] == 1043 and a[1] not in approvals:
                    try:
                        origins=union_validator.prove_uniform_varchar(
                            conn,n,new,a,b,
                            changed_table_oid=getattr(args,'_changed_table_oid',None),
                            changed_column=getattr(args,'_changed_column',None),
                            requested_type=getattr(args,'_changed_request_type',None))
                    except union_validator.UnionProofError as exc:
                        auto_failures.append(f'{a[1]}: {exc}')
                    else:
                        approvals.add(a[1])
                        auto_sources[a[1]]=origins
        differences=validation_differences(n,new,approvals)
        if differences and auto_failures:
            differences.append('análise UNION ALL: ' + '; '.join(auto_failures[:8]))
        if differences:
            try:
                report_path=write_validation_diagnostic(path,step,captured.index(n)+1,n,new,differences)
            except OSError as exc:
                report_path='indisponível'
                LOG.warning('Não foi possível gravar o diagnóstico local da view: %s',exc)
            LOG.error('VIEW DIVERGÊNCIAS %s.%s: %s',n['schema'],n['name'],' | '.join(differences))
            LOG.error('VIEW DIAGNÓSTICO (arquivo privado, fora do rollback): %s',report_path)
            raise DependencyError(f'Validação de view divergente: {n["schema"]}.{n["name"]}; diagnóstico={report_path}; rollback obrigatório.')
        authorized=[]
        for a,b in zip(n['columns'],new['columns']):
            if _approved_varchar_bound(a,b,approvals):
                mode = 'verified-union' if a[1] in auto_sources else 'manual'
                record=dict(column=a[1],before=a[5],after=b[5],
                            before_typmod=a[3],after_typmod=b[3],authorization=mode)
                if mode == 'verified-union':
                    record['verified_sources']=auto_sources[a[1]]
                authorized.append(record)
                LOG.warning('VIEW INTERFACE: restrição VARCHAR %s %s.%s.%s: %s -> %s; verifique consumidores',
                            'AUTOMATICAMENTE COMPROVADA (UNION ALL)' if mode == 'verified-union' else 'EXPLICITAMENTE AUTORIZADA',
                            n['schema'],n['name'],a[1],a[5],b[5])
            elif a[5]!=b[5]:
                LOG.warning('INTERFACE VIEW %s.%s.%s: %s -> %s',n['schema'],n['name'],a[1],a[5],b[5])
        if authorized:
            # Durable audit independent of the transaction; the view backup is
            # already outside PostgreSQL. Do not silently accept a failed write.
            audit_file=Path(path)/f'approved-view-interface-step-{step.number:04d}-view-{captured.index(n)+1:03d}.json'
            audit_record=dict(step=step.number, view=n['schema']+'.'+n['name'], manifest_sha256=manifest.digest,
                              changes=authorized, note='Alteração de contrato de metadados: autorizada por CLI ou por prova conservadora de UNION ALL; verifique consumidores externos')
            with os.fdopen(os.open(audit_file,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w',encoding='utf-8') as af:
                json.dump(audit_record,af,ensure_ascii=False,indent=2)
                af.write('\n');af.flush();os.fsync(af.fileno())
            platform_paths.sync_directory(audit_file.parent)
            LOG.warning('AUDITORIA DE ALTERAÇÃO AUTORIZADA: %s',audit_file)
        LOG.info('%s RECRIADA E VALIDADA %s.%s (populada=%s)',
                 'MATERIALIZED VIEW' if n['kind']=='m' else 'VIEW',
                 n['schema'],n['name'],n['populated'] if n['kind']=='m' else 'n/a')
    conn.execute("SELECT set_config('search_path',%s,true)",(before_path,))
    return path
