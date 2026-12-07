"""Track RFID observations as evidence; a missing tag is not a spool ID."""
from spool_identity import tag_uid


_UNKNOWN = object()


def known_on_head(evidence, head):
    """Check one channel, including evidence saved before channel-level reporting."""
    if 'known_channels' not in evidence:
        return evidence.get('known') is True
    known = evidence['known_channels']
    return (isinstance(known, list) and len(known) == 4
            and all(type(value) is bool for value in known) and known[head])


class TagEvidence:
    def __init__(self):
        self.info = None
        self.state = None
        self.initial = (_UNKNOWN,) * 4
        self.observed_nonzero = [set() for _ in range(4)]
        self.invalid = False

    def apply(self, status):
        data = status.get('filament_detect') if isinstance(status, dict) else None
        if data is None:
            return
        if not isinstance(data, dict):
            self.invalid = True
            return
        if 'info' in data:
            self.info = data['info']
        if 'state' in data:
            self.state = data['state']
        self._record_uids(self._channels())

    def _record_uids(self, channels):
        for i, uid in enumerate(channels):
            if isinstance(uid, str):
                self.observed_nonzero[i].add(uid)

    def _channels(self):
        if (self.invalid or not isinstance(self.info, list) or len(self.info) != 4
                or not isinstance(self.state, list) or len(self.state) != 4):
            return (_UNKNOWN,) * 4
        # The U1 reports scan state separately for each holder. A busy reader
        # supplies no proof for that holder while the other readers stay valid.
        result = []
        for state, entry in zip(self.state, self.info):
            value = _UNKNOWN
            if type(state) is int and state == 0 and isinstance(entry, dict):
                uid = entry.get('CARD_UID')
                if type(uid) is int and uid == 0:
                    value = None
                elif isinstance(uid, list):
                    try:
                        value = tag_uid(uid) or _UNKNOWN
                    except ValueError:
                        pass
            result.append(value)
        return tuple(result)

    def snapshot(self):
        return self._full_snapshot(self._channels())

    @staticmethod
    def _full_snapshot(channels):
        return None if _UNKNOWN in channels else list(channels)

    def for_new_job(self):
        new = TagEvidence()
        new.info, new.state, new.invalid = self.info, self.state, self.invalid
        new.initial = new._channels()
        new._record_uids(new.initial)
        return new

    def report(self, feed):
        final = self._channels()
        known = [old is not _UNKNOWN and new is not _UNKNOWN for old, new in zip(self.initial, final)]
        same = [False] * 4
        for i, (old, new) in enumerate(zip(self.initial, final)):
            if not known[i]:
                continue
            # A tagged source can disappear after observed runout. A new
            # UID or insertion cannot be silently charged to the old spool.
            same[i] = len(self.observed_nonzero[i]) <= 1 and (
                old == new or (old is not None and new is None and feed['runouts'][i]))
        return {'known': all(known), 'known_channels': known, 'unchanged': same,
                'initial': self._full_snapshot(self.initial), 'final': self._full_snapshot(final)}
