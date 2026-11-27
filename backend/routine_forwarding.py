"""Internal guarded forwarder; no transport or scheduler is registered here.

A trusted adapter must classify ``not_sent`` only when it can prove that no
external send began. Any timeout, exception, malformed response or success
without a receipt is ``unknown``. A receipt is evidence of adapter acceptance,
not evidence that a person or device received the message.
"""
from dataclasses import dataclass
import hashlib
import hmac

from backend.routine_delivery_fence import FenceError, MAX_PAYLOAD_BYTES

MAX_RECEIPT_CHARS = 1024


@dataclass(frozen=True)
class TransportResult:
    status: str  # accepted, not_sent, unknown
    receipt: str | None = None


class GuardedRoutineForwarder:
    """Synchronously coordinate one attempt with a caller-supplied adapter.

    ``scope`` and ``source_ref`` are server-authorized inputs. ``secret`` must be
    supplied through private configuration and kept stable for the ledger's
    lifetime; key rotation requires an explicit migration. The adapter may not
    interpret a repeated occurrence_id as idempotent unless its own contract
    actually supports that guarantee.
    """
    def __init__(self, store, adapter, secret):
        if not isinstance(secret, bytes) or len(secret) < 32 or not callable(adapter):
            raise FenceError('invalid_input')
        self.store, self.adapter, self._secret = store, adapter, secret

    def _fingerprint(self, label, value):
        return hmac.new(self._secret, label + b'\x00' + value, hashlib.sha256).hexdigest()

    def forward(self, scope, origin, source_ref, scheduled_at, payload):
        if not isinstance(payload, bytes) or not 0 < len(payload) <= MAX_PAYLOAD_BYTES:
            raise FenceError('invalid_input')
        admitted = self.store.admit(scope, origin, source_ref, scheduled_at,
                                    self._fingerprint(b'payload', payload),
                                    require_legacy_claim=(origin == 'legacy'))
        occurrence_id = admitted['occurrence_id']
        if admitted['status'] != 'admitted':
            return {'occurrence_id': occurrence_id, 'status': admitted['status'], 'forwarded': False}
        try:
            self.store.begin_forward(scope, occurrence_id, admitted['token'])
        except FenceError as error:
            if error.code not in ('already_forwarding', 'admission_fenced'):
                raise
            state = self.store.receipt(scope, occurrence_id)
            return {'occurrence_id': occurrence_id, 'status': state['status'], 'forwarded': False}
        try:
            result = self.adapter(payload, occurrence_id)
        except Exception:
            result = TransportResult('unknown')
        receipt_digest = None
        outcome = 'unknown'
        if isinstance(result, TransportResult):
            if (result.status == 'accepted' and isinstance(result.receipt, str) and
                    0 < len(result.receipt) <= MAX_RECEIPT_CHARS and
                    not any(ord(char) < 32 for char in result.receipt)):
                try:
                    receipt_digest = self._fingerprint(b'receipt', result.receipt.encode('utf-8'))
                    outcome = 'accepted'
                except UnicodeError:
                    pass
            elif result.status == 'not_sent' and result.receipt is None:
                outcome = 'not_sent'
        settled = self.store.settle(scope, occurrence_id, admitted['token'], outcome, receipt_digest)
        return {'occurrence_id': occurrence_id, 'status': settled['status'], 'forwarded': True}
