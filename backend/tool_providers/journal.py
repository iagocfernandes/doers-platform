"""Private, durable receipts and metadata-only audit for provider calls."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import time
from uuid import NAMESPACE_URL, uuid5

from backend.tool_providers.base import (
    ProviderConflict, ProviderNotConnected, ProviderPermissionDenied, ProviderUnavailable,
)


# These errors describe a rejected operation. A timeout or an unexpected failure
# may have applied it, so its receipt stays pending across process restarts.
REJECTIONS = {
    'conflict': (ProviderConflict, 'O item mudou. Consulte a revisão atual antes de editar.'),
    'not_connected': (ProviderNotConnected, 'Finalize a conexão em Configurações da organização.'),
    'permission_denied': (ProviderPermissionDenied, 'Esta operação não está autorizada.'),
}


class OperationJournal:
    def __init__(self, database):
        from backend.integration_configuration_service import private_database

        path = Path(database)
        self.database = private_database(path.parent.resolve() / path.name)
        with closing(self._connect()) as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS tool_provider_receipts (
                  organization TEXT NOT NULL, agent TEXT NOT NULL, profile TEXT NOT NULL, actor TEXT NOT NULL,
                  key TEXT NOT NULL, operation TEXT NOT NULL, provider TEXT NOT NULL, digest TEXT NOT NULL,
                  state TEXT NOT NULL, result TEXT, created REAL NOT NULL,
                  PRIMARY KEY (organization,agent,profile,actor,key));
                CREATE TABLE IF NOT EXISTS tool_provider_audit (
                  organization TEXT NOT NULL, agent TEXT, profile TEXT, actor TEXT NOT NULL, role TEXT NOT NULL,
                  operation TEXT NOT NULL, provider TEXT, outcome TEXT NOT NULL, created REAL NOT NULL);
            ''')

    def _connect(self):
        return sqlite3.connect(self.database, timeout=3, isolation_level=None)

    @staticmethod
    def _scope(ctx):
        return ctx.organization_id, ctx.agent_id, ctx.profile_id, ctx.actor_id

    def record(self, ctx, operation, provider, outcome):
        try:
            with closing(self._connect()) as db:
                db.execute('INSERT INTO tool_provider_audit VALUES(?,?,?,?,?,?,?,?,?)',
                           (*self._scope(ctx), ctx.role, operation, provider, outcome, time.time()))
        except sqlite3.Error:
            raise ProviderUnavailable('Não foi possível registrar esta operação.') from None

    def mutate(self, ctx, preference, operation, key, digest, invoke):
        scope = (*self._scope(ctx), key)
        try:
            with closing(self._connect()) as db:
                reservation = db.execute('''INSERT INTO tool_provider_receipts
                    VALUES(?,?,?,?,?,?,?,?, 'pending',NULL,?)
                    ON CONFLICT(organization,agent,profile,actor,key) DO NOTHING''',
                    (*scope, operation, preference.provider, digest, time.time()))
                if reservation.rowcount == 0:
                    previous_digest, state, result = db.execute('''SELECT digest,state,result
                        FROM tool_provider_receipts
                        WHERE organization=? AND agent=? AND profile=? AND actor=? AND key=?''', scope).fetchone()
                    if previous_digest != digest:
                        raise ProviderConflict('Esta chave já foi usada para outra operação.')
                    if state == 'pending':
                        raise ProviderUnavailable('Confira o destino antes de repetir esta operação pendente.')
                    if state in REJECTIONS:
                        error, message = REJECTIONS[state]
                        raise error(message)
                    if state != 'complete':
                        raise ProviderUnavailable('Não foi possível consultar o recibo desta operação.')
                    return json.loads(result)

                downstream_key = str(uuid5(NAMESPACE_URL, 'doers:tool:' + json.dumps(scope)))
                try:
                    result = invoke(downstream_key)
                except (ProviderConflict, ProviderNotConnected, ProviderPermissionDenied) as error:
                    state = next(code for code, (kind, _) in REJECTIONS.items() if isinstance(error, kind))
                    self._finish(db, scope, state, None)
                    raise
                self._finish(db, scope, 'complete', json.dumps(result, ensure_ascii=False, allow_nan=False))
                return result
        except (sqlite3.Error, ValueError):
            raise ProviderUnavailable('Não foi possível confirmar o recibo desta operação.') from None

    @staticmethod
    def _finish(db, scope, state, result):
        db.execute('''UPDATE tool_provider_receipts SET state=?, result=?
                      WHERE organization=? AND agent=? AND profile=? AND actor=? AND key=?''',
                   (state, result, *scope))
