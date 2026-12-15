"""Read-only pre-upload forecasts. Never supplies plans to accounting."""
import copy
import logging
import re
from collections import defaultdict
from pathlib import Path
import threading
import time
from slice_identity import bed_identity
from slice_observer import SliceObserver


def _match_key(material, color):
    if not isinstance(material, str) or not material.strip():
        return None
    if not isinstance(color, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
        return None
    return material.strip().casefold(), color.lower()


def _suggest_replacements(rows, materials, types, reserve, available):
    """Match the slice requirements after routing. Never alter the mapping."""
    shortages = [r for r in rows if r['status'] == 'shortage']
    if not shortages:
        return
    stock = defaultdict(list)
    for spool in available:
        details = spool['details']
        key = _match_key(details.get('material'), details.get('color'))
        if key:
            stock[key].append(spool)
    # Satisfy larger requests first so one physical spool isn't suggested twice.
    chosen = set()
    for row in sorted(shortages, key=lambda r: -r['used']):
        needs = {_match_key(types[m['number'] - 1] if m['number'] <= len(types) else None, m['color'])
                 for m in materials if m['channel'] == row['channel']}
        if len(needs) != 1 or None in needs:
            continue
        options = []
        for spool in stock[needs.pop()]:
            remaining = spool['remaining_mg'] / 1000
            after = round(remaining - row['used'], 9)
            if after >= reserve and spool['spool_id'] not in chosen:
                options.append(dict(spool_id=spool['spool_id'], name=spool['name'],
                                    material=spool['details']['material'], color=spool['details']['color'],
                                    storage_location=spool['details'].get('storage_location', ''),
                                    remaining=remaining, after=after))
        options.sort(key=lambda s: (s['after'], s['name'].casefold(), s['spool_id']))
        if options:
            chosen.add(options[0]['spool_id'])
        row['replacements'] = options
    for row in shortages:
        if row.get('replacements'):
            first, *others = row['replacements']
            row['replacements'] = [first] + [s for s in others if s['spool_id'] not in chosen]


def forecast_entry(entry, heads=(), reserve=0, *, selection=None, available_spools=()):
    """Estimate pre-print head usage from the slice and saved spool assignments."""
    colors = entry.get('colors', [])
    materials = [
        dict(number=i + 1, grams=weight, color=colors[i] if i < len(colors) else None)
        for i, weight in enumerate(entry.get('weights', [])) if weight > 0
    ]
    result = dict(entry, plate=entry.get('plate'), materials=materials, rows=[], status='unknown',
                  mapping_assumed=False, requires_mapping=bool(materials))
    if not heads or not materials:
        return result
    # Color and material labels are display data, never a physical head mapping.
    if selection is None:
        # Before Orca's send-time override, use the original logical T0-T3.
        # This is a preview, not evidence for accounting or physical routing.
        if any(m['number'] > 4 for m in materials):
            return result
        channels = {m['number']: str(m['number'] - 1) for m in materials}
        result.update(mapping_source='slice', mapping_assumed=True)
    else:
        # An open but unresolved selection must not silently revert to defaults.
        result['mapping_source'] = 'orca_pending'
        channels = selection.channels
    if (not isinstance(channels, dict)
            or set(channels) != {m['number'] for m in materials}
            or any(ch not in ('0', '1', '2', '3') for ch in channels.values())):
        return result
    if selection is not None:
        result['mapping_source'] = 'orca'
    spools = {head['channel']: head['spool'] for head in heads if head['spool']}
    available = {head['channel']: head.get('forecast_usable', head['usable']) for head in heads}
    active_usage = {head['channel']: head.get('active_print_mg', 0) for head in heads}
    for material in materials:
        material['channel'] = channels[material['number']]

    used_spools = defaultdict(float)
    for material in materials:
        spool = spools.get(material['channel'])
        if spool:
            used_spools[spool['spool_id']] += material['grams']

    def estimate(channel, used, total):
        spool = spools.get(channel)
        current = active_usage.get(channel, 0)
        remaining = (max(0, spool['remaining_mg'] - current) / 1000
                     if spool and available[channel] and current is not None else None)
        after = remaining - total if remaining is not None else None
        deficit = max(0, round(reserve - after, 9)) if after is not None else None
        return dict(channel=channel, spool=spool, used=used, remaining=remaining, after=after,
                    deficit=deficit, unknown=remaining is None, enough=(deficit == 0),
                    active_print_g=current / 1000 if current is not None else None,
                    reason='active_usage_unknown' if current is None else 'balance_unknown' if remaining is None else '',
                    provisional=bool(spool and available[channel] and not next((h['usable'] for h in heads if h['channel']==channel), False)),
                    status='unknown' if remaining is None else 'shortage' if deficit else 'ok')

    usage_by_head = defaultdict(float)
    for material in materials:
        channel = material['channel']
        if channel is not None:
            usage_by_head[channel] += material['grams']
    rows = []
    for channel, usage in usage_by_head.items():
        spool = spools.get(channel)
        total = used_spools[spool['spool_id']] if spool else usage
        rows.append(estimate(channel, usage, total))
    _suggest_replacements(rows, materials, entry.get('filament_types', []), reserve, available_spools)
    mapping_needed = any(material['channel'] is None for material in materials)
    status = ('shortage' if any(row['status'] == 'shortage' for row in rows)
              else 'unknown' if mapping_needed or any(row['unknown'] for row in rows)
              else 'ok')
    return dict(result, rows=rows, status=status, requires_mapping=mapping_needed,
                includes_active_print=any((row['active_print_g'] or 0) > 0 for row in rows),
                active_print_unknown=any(row['active_print_g'] is None for row in rows))


def project_entries(entries, source, accounted, *, keep=None):
    project = str(Path(source).parent.parent) if source else None
    current = [
        entry for entry in entries
        if (project is None or str(Path(entry['source']).parent.parent) == project)
        and (entry['source'] == keep
             or entry.get('completed_at_ns', 0) / 1e9 > accounted.get(entry.get('sha256'), -1))
    ]
    ready = [entry for entry in current if entry['state'] == 'ready']
    latest = keep or (max(ready, key=lambda entry: entry['completed_at_ns'])['source'] if ready else None)
    return current, latest, project


def enrich(snapshot, inventory, selection=None):
    """Shared overview/tray view model. A live mapping is scoped to one printer and slice."""
    entries = snapshot['entries']
    accounted = inventory['accounted']
    current, latest, project = project_entries(entries, snapshot['latest'], accounted)
    printers = {}
    for pid, printer in inventory['printers'].items():
        live = selection if selection and pid == selection.printer_id else None
        visible, chosen, folder = current, latest, project
        if live and live.dialog_open:
            visible, chosen, folder = project_entries(entries, live.source, accounted, keep=live.source)
        forecasts = [
            forecast_entry(entry, printer['heads'], inventory['safety_margin_g'],
                           available_spools=inventory.get('available', ()),
                           selection=live if live and entry['source'] == live.source
                           and entry.get('sha256') == live.sha256 else None)
            for entry in visible
        ]
        printers[pid] = dict(printer, entries=forecasts, latest=chosen, project=folder,
                             orca_source=live.source if live else None,
                             orca_dialog=live.dialog_number if live and live.dialog_open else None)
    selected = inventory['selected_printer']
    if selected not in printers:
        selected = next(iter(printers), '')
    return dict(snapshot, entries=[forecast_entry(entry) for entry in current], latest=latest,
                project=project, printers=printers, selected_printer=selected,
                safety_margin_g=inventory['safety_margin_g'])


class SliceForecast:
    def __init__(self, session, default_root, *, orca=None):
        self.session=session; self.default_root=Path(default_root)
        self.observer=None; self.root=None; self.lock=threading.Lock()
        self.orca = orca
        self.value={'entries':[], 'latest':None, 'checked_at':None, 'error':''}
        self.stopped=threading.Event(); self.thread=None

    def poll(self):
        root=Path(self.session.call('settings')['values'].get('slice_root') or self.default_root).expanduser()
        if self.root!=root:
            self.root=root; self.observer=None
        if not root.is_dir():
            result=dict(entries=[],latest=None,watch_root=str(root),checked_at=time.time(),error='Каталог нарезки пока не найден.')
        else:
            if self.observer is None:self.observer=SliceObserver(root, allow_extra_profiles=True)
            self.observer.poll()
            entries=copy.deepcopy(list(self.observer.entries.values()))
            for entry in entries:
                if entry['state']=='ready' and entry.get('plate_identity', 'absent')=='absent':
                    entry['plate']=bed_identity(root/entry['source'],entry['completed_at_ns'])
                    entry['plate_identity']='project_metadata' if entry['plate'] else 'absent'
            ready=[e for e in entries if e['state']=='ready']
            latest=max(ready,key=lambda e:e['completed_at_ns'])['source'] if ready else None
            result=dict(entries=entries,latest=latest,watch_root=str(root),checked_at=time.time(),error='')
        inventory = self.session.call('forecast_inventory')
        selection = None
        if self.orca and any(entry['state'] == 'ready' for entry in result['entries']):
            selection = self.orca.read(root, result['entries'], inventory['printers'])
            result['orca_permission_required'] = getattr(self.orca, 'permission_required', False)
        result = enrich(result, inventory, selection)
        with self.lock:
            old=[(e['source'],e['state'],e.get('sha256')) for e in self.value['entries']]
            new=[(e['source'],e['state'],e.get('sha256')) for e in result['entries']]
            self.value=result
        if old!=new:logging.getLogger('tracker20').info('Slice observation states=%s',new)
        return result

    def snapshot(self):
        with self.lock:return copy.deepcopy(self.value)

    def start(self):
        def run():
            while not self.stopped.is_set():
                try:self.poll()
                except Exception:
                    logging.getLogger('tracker20').exception('Slice observation failed')
                    with self.lock:self.value=dict(entries=[],latest=None,error='Наблюдение нарезки недоступно.',checked_at=time.time())
                self.stopped.wait(1)
        self.thread=threading.Thread(target=run,name='tracker20-slices');self.thread.start()

    def stop(self):
        self.stopped.set()
        if self.thread:self.thread.join()
