"""Persistent incomplete library cards. No printer or Spoolman writes.

Unknown balance deliberately stays outside uid_spools (whose accounting contract
requires integer milligrams). Completion promotes the same card ID atomically.
Only UID identifies a spool; tag product names and colours are descriptive.
"""
import json
import math
import re
import uuid

from tracker_uid_client import canonical_uid
from tracker_uid_accounting import mg
from tracker_rfid_metadata import validate_tag


class Discovery:
    def __init__(self, library, *, auto_complete=True, enabled=True):
        self.library = library
        self.db = library.db
        self.catalog = library.catalog
        self.auto_complete = auto_complete
        self.enabled = enabled
        from tracker_uid_feeding import initialize
        if enabled:
            initialize(self.catalog)
        self.db.execute('''CREATE TABLE IF NOT EXISTS uid_discovered_spools (
            uid TEXT PRIMARY KEY, spool_id TEXT NOT NULL UNIQUE,
            revision TEXT NOT NULL, metadata TEXT NOT NULL,
            completed INTEGER NOT NULL DEFAULT 0 CHECK(completed IN (0,1)))''')
        self.db.commit()

    @staticmethod
    def observations(fleet):
        found = {}
        for pid, snapshot in fleet.items():
            if snapshot.get('state') != 'ready' or snapshot.get('printer_connected') is not True:
                continue
            for channel, row in snapshot.get('channels', {}).items():
                age = row.get('age_seconds')
                if (channel not in ('0', '1', '2', '3') or row.get('state') != 'present'
                        or type(age) not in (int, float) or not math.isfinite(age) or not 0 <= age <= 300):
                    continue
                try:
                    uid = canonical_uid(row.get('uid'))
                except (ValueError, TypeError):
                    continue
                found.setdefault(uid, []).append((pid, channel, row))
        return found

    @staticmethod
    def metadata(row, uid):
        if not row.get('tag') or row.get('tag_error'):
            return {}
        try:
            tag = validate_tag(row['tag'], uid)
        except (ValueError, KeyError, TypeError, OverflowError):
            return {}
        keys = ['manufacturer', 'material', 'variant_id', 'color', 'nominal_weight_g', 'diameter_mm', 'format']
        if tag['format'] == 'snapmaker-native':
            keys += ['actual_manufacturer', 'metadata_source']
        return {key: tag.get(key) for key in keys}

    def refresh(self, fleet):
        if not self.enabled:
            return []
        with self.library.accounting.transaction():
            for uid, locations in self.observations(fleet).items():
                if self.catalog.spool(uid):
                    # Previously completed or externally registered identities are never reset.
                    self.db.execute('UPDATE uid_discovered_spools SET completed=1 WHERE uid=?', (uid,))
                    continue
                old = self.db.execute('SELECT * FROM uid_discovered_spools WHERE uid=?', (uid,)).fetchone()
                if old and old['completed']:
                    continue  # deletion/archiving is not undone by a subsequent poll
                metadata = self.metadata(locations[0][2], uid) if len(locations) == 1 else {}
                if not old:
                    self.db.execute('INSERT INTO uid_discovered_spools VALUES(?,?,?,?,0)',
                        (uid, uuid.uuid4().hex, uuid.uuid4().hex, json.dumps(metadata)))
                elif not json.loads(old['metadata']) and metadata:
                    self.db.execute('UPDATE uid_discovered_spools SET metadata=?,revision=? WHERE uid=?',
                        (json.dumps(metadata), uuid.uuid4().hex, uid))
        if self.auto_complete:
            for card in self.snapshot(fleet):
                meta = card['metadata']
                if (meta.get('material') and meta.get('manufacturer') and meta.get('color')
                        and meta.get('nominal_weight_g') is not None and not card['duplicate_uid']):
                    try:
                        self.complete(uid=card['uid'], revision=card['revision'], fleet=fleet,
                            details=dict(manufacturer=meta['manufacturer'], material=meta['material'],
                                variant=meta.get('variant_id') or '', color=meta['color'],
                                remaining_g=meta['nominal_weight_g']), balance_source='tag_initial')
                    except ValueError:
                        # Ambiguous, stale or busy observations remain incomplete, never reset.
                        continue
        return self.snapshot(fleet)

    def snapshot(self, fleet):
        if not self.enabled:
            return []
        observed = self.observations(fleet)
        cards = []
        for row in self.db.execute('SELECT * FROM uid_discovered_spools WHERE completed=0 ORDER BY rowid'):
            if self.catalog.spool(row['uid']):
                continue
            meta = json.loads(row['metadata'])
            locations = []
            for pid, ch, _ in observed.get(row['uid'], []):
                assignment = self.db.execute('SELECT s.spool_id,s.name FROM manual_assignments m '
                    'JOIN uid_spools s USING(spool_id) WHERE printer_id=? AND channel=?', (pid, ch)).fetchone()
                locations.append(dict(printer_id=pid, channel=ch,
                    manual_assignment=dict(assignment) if assignment else None))
            cards.append(dict(uid=row['uid'], spool_id=row['spool_id'], revision=row['revision'],
                name=' '.join(filter(None, (meta.get('manufacturer'), meta.get('material'), meta.get('variant_id')))),
                metadata=meta, remaining_g=None, needs_details=True, locations=locations,
                duplicate_uid=len(locations) > 1))
        return cards

    def complete(self, *, uid, revision, details, fleet, balance_source='user'):
        if not self.enabled:
            raise ValueError('Automatic RFID trial is disabled')
        uid = canonical_uid(uid)
        with self.library.accounting.transaction():
            row = self.db.execute('SELECT * FROM uid_discovered_spools WHERE uid=?', (uid,)).fetchone()
            if not row:
                raise ValueError('Метка не обнаружена / Tag has not been discovered')
            existing = self.catalog.spool(uid)
            if existing:
                return dict(status='already_completed', spool_id=existing['spool_id'])
            if row['completed'] or row['revision'] != revision:
                raise ValueError('Карточка изменилась. Обновите список / Reload the changed card')
            if not isinstance(details, dict) or set(details) != {'manufacturer', 'material', 'variant', 'color', 'remaining_g'}:
                raise ValueError('Неверные поля / Invalid fields')
            for key in ('manufacturer', 'material', 'variant', 'color'):
                value = details[key]
                if not isinstance(value, str) or len(value) > 64 or any(ord(c) < 32 for c in value):
                    raise ValueError('Неверный текст / Invalid text')
            material = details['material'].strip()
            if not material:
                raise ValueError('Укажите материал / Material is required')
            color = details['color'].strip().lstrip('#').upper()
            if color and not re.fullmatch('[0-9A-F]{6}', color):
                raise ValueError('Неверный цвет / Invalid color')
            amount = details['remaining_g']
            if amount is None or isinstance(amount, bool) or str(amount).strip() == '':
                raise ValueError('Укажите фактический остаток / Actual remaining weight is required')
            try:
                numeric = float(amount)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError('Неверный остаток / Invalid balance') from exc
            if not math.isfinite(numeric) or not 0 <= numeric <= 100000:
                raise ValueError('Неверный остаток / Invalid balance')
            amount = mg(amount)
            if amount > 100_000_000:
                raise ValueError('Слишком большой остаток / Balance is too large')
            # Registration can change eligibility. Never change this during an active capture.
            locations = self.observations(fleet).get(uid, [])
            if len(locations) != 1:
                raise ValueError('Нужна одна свежая метка / One fresh tag observation is required')
            pid = locations[0][0]
            if (fleet[pid].get('print_state') not in ('standby', 'complete', 'cancelled')
                    or self.db.execute("SELECT 1 FROM uid_jobs WHERE state='active' AND printer_id=?", (pid,)).fetchone()):
                raise ValueError('Дождитесь свободного принтера / Wait until the printer is idle')
            manufacturer = details['manufacturer'].strip()
            variant = details['variant'].strip()
            name = ' '.join(filter(None, (manufacturer, material, variant)))
            meta = json.loads(row['metadata'])
            payload = dict(material=material, color='#'+color if color else '',
                manufacturer=manufacturer, variant=variant, nominal_weight_g=meta.get('nominal_weight_g'),
                rfid_source=meta, actual_balance_source=balance_source,
                calibration=dict(uid=uid, identity_mode='tag'))
            self.db.execute('INSERT INTO uid_spools VALUES(?,?,?,?)', (row['spool_id'], uid, name, amount))
            self.db.execute('INSERT INTO spool_details VALUES(?,?)', (row['spool_id'], json.dumps(payload)))
            self.db.execute('UPDATE uid_discovered_spools SET completed=1 WHERE uid=?', (uid,))
            return dict(status='completed', spool_id=row['spool_id'], remaining_mg=amount)
