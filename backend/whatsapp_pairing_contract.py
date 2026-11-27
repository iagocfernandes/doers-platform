"""Private operations for the original gateway's single pairing executor."""

STATUS = 'whatsapp_native_pairing_status'
START = 'whatsapp_native_pairing_start'
CANCEL = 'whatsapp_native_pairing_cancel'
OPERATIONS = frozenset((STATUS, START, CANCEL))
MAX_BODY_BYTES = 1024
REASONS = frozenset((
    'native_maintenance_required', 'native_session_preserved', 'native_session_metadata_required', 'native_activation_pending',
    'native_qr_refreshing', 'native_pairing_confirming', 'native_pairing_cancelling', 'native_pairing_recovery',
    'native_passkey_required', 'native_pairing_number_mismatch', 'pending_command', 'qr_expired', 'connection_failed',
    'service_unavailable',
))
STATES = frozenset(('disconnected', 'connecting', 'qr_pending', 'expired', 'error'))
