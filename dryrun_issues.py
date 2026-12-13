"""Resumo conservador dos impedimentos observáveis pelo dry-run.

Apenas evidências de colisões de CREATE/ADD são bloqueios certos na fotografia
atual. Dependências ausentes, duplicações no arquivo e locks são previsões,
nunca garantias de resultado do apply.
"""
from collections import Counter
from dataclasses import dataclass


LABELS = {
    'CREATE_ADD_EXISTENTE_EQUIVALENTE': 'CREATE/ADD: objeto já existe (equivalente)',
    'CREATE_ADD_EXISTENTE_DIVERGENTE': 'CREATE/ADD: objeto já existe (divergente)',
    'CREATE_ADD_EXISTENTE_REVISAO_MANUAL': 'CREATE: objeto já existe (revisão manual)',
    'CREATE_ADD_EXISTENTE_NAO_COMPROVAVEL': 'CREATE/ADD: equivalência não comprovável',
    'ALVO_AUSENTE': 'Alvo necessário ausente',
    'TIPO_INESPERADO': 'Tipo de objeto incompatível',
    'LOCK_POTENCIAL': 'Possível bloqueio por lock',
    'CREATE_REPETIDO_NO_ARQUIVO': 'CREATE repetido no mesmo DDL',
    'COLUNA_REPETIDA_NO_ARQUIVO': 'ADD COLUMN repetido no mesmo DDL',
    'NOME_INDICE_REPETIDO_NO_ARQUIVO': 'Nome de índice repetido no DDL',
    'COLUNA_ALVO_AUSENTE': 'ALTER com coluna ausente',
    'COLUNA_INDICE_AUSENTE': 'Índice referencia coluna ausente',
    'MATERIALIZADA_POPULADA': 'Materialized view populada bloqueia rebuild',
}


@dataclass(frozen=True)
class Issue:
    step: int
    source_line: int
    category: str
    object_name: str
    reason: str
    certain: bool


class Collector:
    def __init__(self):
        self.issues = []
        self._seen = set()

    def add(self, step, category, object_name, reason, certain=False):
        key = (step.number, category, str(object_name))
        if key not in self._seen:
            self._seen.add(key)
            self.issues.append(Issue(step.number, step.line, category,
                                     str(object_name), str(reason), certain))

    def render(self, log, verbose=False, limit=20):
        certain = sorted((i for i in self.issues if i.certain), key=lambda x:(x.step, x.category))
        possible = sorted((i for i in self.issues if not i.certain), key=lambda x:(x.step, x.category))
        log.warning('========== DRY RUN: IMPEDIMENTOS PARA APPLY ==========') if self.issues else log.info('========== DRY RUN: IMPEDIMENTOS PARA APPLY ==========')
        if not self.issues:
            log.info('Nenhum impedimento identificável no catálogo nesta fotografia. Isso NÃO garante sucesso do apply nem valida os dados.')
            log.info('======================================================')
            return
        log.warning('BLOQUEIOS POR CREATE/ADD JÁ EXISTENTE: %d | OUTROS IMPEDIMENTOS POTENCIAIS: %d',len(certain),len(possible))
        count = Counter(i.category for i in self.issues)
        log.warning('POR MOTIVO: %s', ' | '.join(f'{LABELS.get(k,k)}={v}' for k,v in sorted(count.items())))
        # Reserve entries for both groups so one large group does not hide the other.
        if verbose:
            shown_certain, shown_possible = certain, possible
        elif certain and possible:
            certain_cap = max(1,limit-5)
            shown_certain, shown_possible = certain[:certain_cap], possible[:max(1,limit-len(certain[:certain_cap]))]
        else:
            shown_certain, shown_possible = certain[:limit], possible[:limit]
        if certain:
            log.warning('BLOQUEIOS CONFIRMADOS NESTA FOTOGRAFIA (CREATE/ADD):')
            for i in shown_certain:
                detail = i.reason if verbose else i.reason.replace('\n',' ')[:180]
                log.warning('  [%04d] linha %d | %s | %s | %s', i.step,i.source_line,LABELS.get(i.category,i.category),i.object_name,detail)
            hidden = len(certain)-len(shown_certain)
            if hidden:
                log.warning('  ... mais %d bloqueio(s) omitido(s); use dry-run --verbose.',hidden)
        if possible:
            log.warning('OUTROS IMPEDIMENTOS POTENCIAIS (REVALIDAR NO APPLY):')
            for i in shown_possible:
                detail = i.reason if verbose else i.reason.replace('\n',' ')[:180]
                log.warning('  [%04d] linha %d | %s | %s | %s',i.step,i.source_line,LABELS.get(i.category,i.category),i.object_name,detail)
            hidden = len(possible)-len(shown_possible)
            if hidden:
                log.warning('  ... mais %d alerta(s) omitido(s); use dry-run --verbose.',hidden)
        log.warning('AÇÃO: revise a base/DDL antes do apply; não faça DROP, ALTER ou ACK apenas para silenciar esses avisos.')
        log.info('NOTA: diagnóstico somente leitura; não simula passos anteriores, mudanças concorrentes, dados nem locks futuros.')
        log.warning('======================================================')
