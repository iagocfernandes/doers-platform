"""Anonymized, in-memory comparison of inventory identities and states."""
import hashlib
import hmac


def compare_rows(source, candidate, secret):
    """Rows are (identifier, state); reject duplicate/invalid identifiers.

    The ephemeral key is caller-controlled and must never be persisted. A match
    proves only the rows and state supplied by the two callers, not completeness
    of either upstream source.
    """
    if not isinstance(secret, bytes) or len(secret) < 32:
        raise ValueError('invalid key')
    def index(rows):
        result = {}
        for identifier, state in rows:
            if not isinstance(identifier, str) or not identifier or identifier in result:
                raise ValueError('invalid inventory')
            result[identifier] = state
        return result
    left, right = index(source), index(candidate)
    def label(identifier):
        return hmac.new(secret, identifier.encode('utf-8'), hashlib.sha256).hexdigest()[:20]
    return {'source_count': len(left), 'candidate_count': len(right),
            'only_source': sorted(label(x) for x in left.keys() - right.keys()),
            'only_candidate': sorted(label(x) for x in right.keys() - left.keys()),
            'state_mismatch': sorted(label(x) for x in left.keys() & right.keys() if left[x] != right[x])}
