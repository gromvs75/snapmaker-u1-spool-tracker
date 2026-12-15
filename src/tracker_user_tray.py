"""Published 1.3.3 tray artwork, fed by the 2.0 read-only forecast model.

Artwork helpers ported from fdeb1aa; never import legacy spool_tracker/Store.
"""
import logging
from datetime import datetime
LOGGER = logging.getLogger('tracker20')


from tracker_tray_locale import grams, labels, normalize


def tray_model(snapshot, language="ru"):
    language = normalize(language)
    text = labels(language)
    from tracker_forecast_labels import TEXT
    split = TEXT[language]
    def weight(value, digits=1):
        return grams(value, digits, language)
    printer=snapshot.get('printers',{}).get(snapshot.get('selected_printer'),{})
    entry=next((e for e in printer.get('entries',snapshot.get('entries',[])) if e['source']==printer.get('latest', snapshot.get('latest'))),None)
    materials = entry['materials'] if entry and not snapshot.get('error') else []
    label = text['waiting']
    mapping = ''
    status = entry['status'] if materials else 'unknown'
    if materials:
        estimate = {'ok': text['enough'], 'shortage': text['shortage'],
                    'unknown': text['unknown']}[status]
        label = estimate + ' · ' + text['usage'] + ' ' + weight(sum(m['grams'] for m in materials), 2)
        mapping = (text['pending'] if entry.get('mapping_source') == 'orca_pending'
                   else text['mapping'] if entry['requires_mapping']
                   else text['active_unknown'] if entry.get('active_print_unknown')
                   else text['active'] if entry.get('includes_active_print')
                   else text['orca'] if entry.get('mapping_source') == 'orca'
                   else text['slice'])
    if entry:
        if not materials:label=text['no_usage']
        label+=' · '+(text['plate'] + ' '+str(entry['plate']) if entry.get('plate') else text['no_plate'])+' · '+datetime.fromtimestamp(entry['completed_at_ns']/1e9).strftime('%d.%m %H:%M')
    rows = {row['channel']: row for row in entry['rows']} if materials else {}
    context=printer.get('current_print',{})
    active=context.get('active',False)
    current_rows={r['channel']:r for r in context.get('rows',[])}
    inventory_heads=[]
    heads=[]
    for i in range(4):
        head=printer.get('heads',[{}]*4)[i];spool=head.get('spool')
        title=f'T{i} · '+(spool['name']+' — '+weight(spool['remaining_mg']/1000) if spool else text['unassigned'])
        current = current_rows.get(str(i))
        inventory_title=title
        if active and current:
            if current.get('live_remaining') is not None:
                inventory_title=f'T{i} · '+spool['name']+' · '+split['now' if current.get('live_state') in ('live','paused') else 'last']+' '+weight(current['live_remaining'],2)
            inventory_title+=' · '+(split['current_after']+' '+weight(current['after'],2) if current.get('after') is not None else split['unknown'])
        inventory_heads.append(dict(title=inventory_title,color=(spool.get('details',{}).get('color') or None) if spool else None,status=None))
        row = rows.get(str(i))
        if row and active:
            title=f'T{i} · '+(spool['name'] if spool else text['unassigned'])
        if row:
            title += ' · ' + (split['needed'] if active else text['needed']) + ' ' + weight(row['used'], 2)
            if row['unknown']:
                title += ' · ' + (split['unknown'] if row.get('reason')=='active_usage_unknown' else split['balance'])
            elif row['enough']:
                title += ' · ' + (split['next_after'] if active else text['after']) + ' ' + weight(row['after'], 2)
            else:
                title += ' · ' + text['deficit'] + ' ' + weight(row['deficit'], 2)
        if row and row.get('provisional'):title+=' · '+split['saved']
        head_item = dict(title=title, color=(spool.get('details', {}).get('color') or None) if spool else None,
                         status=row['status'] if row else None)
        if row and row.get('replacements'):
            best = row['replacements'][0]
            caption = {'ru': 'Замена', 'en': 'Replacement', 'de': 'Ersatz',
                       'uk': 'Заміна', 'es': 'Repuesto'}[language]
            parts = [f"T{i} · {caption}", best['name'], weight(best['remaining'], 2),
                     text['after'] + ' ' + weight(best['after'], 2), best['storage_location']]
            head_item['replacement'] = dict(title=' · '.join(p for p in parts if p), color=best['color'])
        heads.append(head_item)
    # Keep the ordinary slice event independent of the open Orca dialog.
    event = entry
    if printer.get('orca_source'):
        event = next((e for e in snapshot['entries'] if e['source'] == snapshot.get('latest')), None)
    orca_event = None
    if materials and entry.get('mapping_source') == 'orca' and printer.get('orca_dialog') is not None:
        key = (snapshot['selected_printer'], printer['orca_dialog'], entry['source'], entry['sha256'])
        orca_event = (key, tuple((material['number'], material['channel']) for material in materials))
    return dict(title=(printer.get('name') or 'Snapmaker U1')+' ('+text['heads']+')',language=language,status=status,
                forecast=label,mapping=mapping,materials=materials,heads=heads,
                inventory_heads=inventory_heads,active=active,current_title=split['current'],
                next_title=split['next'] if active else split['idle'],
                next_heads=[heads[int(ch)] for ch in rows],
                event=(event['source'],event['completed_at_ns'],event.get('sha256')) if event else None,
                orca_event=orca_event, orca_permission_required=snapshot.get('orca_permission_required', False))


def build_menu(model, show, forecast, quit):
    import pystray
    language = model.get('language', 'ru')
    text = labels(language)
    if model.get('simple'):
        return pystray.Menu(pystray.MenuItem(text['open'], show, default=True),
                            pystray.MenuItem(text['quit'], quit))
    items=[pystray.MenuItem(model['title'],show),pystray.Menu.SEPARATOR]
    if model['active']:items.append(pystray.MenuItem(model['current_title'],forecast))
    for head in model['inventory_heads']:
        item=pystray.MenuItem(head['title'],forecast)
        item._tracker_toolhead=True;item._tracker_color=head['color'];item._tracker_status=None
        items.append(item)
    items.extend([pystray.Menu.SEPARATOR,pystray.MenuItem(model['next_title'],forecast),pystray.MenuItem(model['forecast'],forecast)])
    for material in model['materials']:
        item = pystray.MenuItem(f"{text['material']} {material['number']} · {grams(material['grams'], 2, language)}", forecast)
        item._tracker_material_color = material['color']
        items.append(item)
    if model['mapping']:
        items.append(pystray.MenuItem(model['mapping'],forecast))
    if model['orca_permission_required']:
        from tracker_forecast_labels import TEXT
        for line in TEXT[language]['orca_access']:
            items.append(pystray.MenuItem(line, forecast))
    items.append(pystray.Menu.SEPARATOR)
    for head in model['next_heads']:
        item=pystray.MenuItem(head['title'],forecast)
        item._tracker_toolhead=True;item._tracker_color=head['color'];item._tracker_status=head['status']
        items.append(item)
        if head.get('replacement'):
            hint = pystray.MenuItem(head['replacement']['title'], forecast)
            hint._tracker_material_color = head['replacement']['color']
            items.append(hint)
    items.extend([pystray.Menu.SEPARATOR,pystray.MenuItem(text['open'],show,default=True),
                  pystray.MenuItem(text['configure'],show),pystray.MenuItem(text['quit'],quit)])
    return pystray.Menu(*items)

def create_tray_icon(status=None):
    from PIL import Image, ImageDraw
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    dc = ImageDraw.Draw(image)
    for box, color in zip([(6, 6, 26, 26), (36, 6, 56, 26), (6, 36, 26, 56), (36, 36, 56, 56)],
                          [(240, 80, 80), (80, 160, 240), (80, 210, 120), (250, 190, 50)]):
        dc.ellipse(box, fill=color)
    if status in ('ok', 'shortage'):
        dc.ellipse((24, 24, 63, 63), fill='#258a47' if status == 'ok' else '#c93636')
        if status == 'ok':
            dc.line([(32, 43), (40, 51), (55, 35)], fill='white', width=6)
        else:
            dc.line([(35, 35), (53, 53)], fill='white', width=6)
            dc.line([(53, 35), (35, 53)], fill='white', width=6)
    return image


def create_toolhead_menu_icon(color=None, status=None):
    """Small neutral toolhead with the user's selected filament color."""
    from PIL import Image, ImageDraw
    image = Image.new('RGBA', (60, 72), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rectangle((24, 1, 36, 10), fill='#aab6c0')
    draw.rounded_rectangle((8, 8, 52, 60), radius=9, fill='#d9dee3', outline='#7c8995', width=2)
    draw.polygon([(23, 60), (37, 60), (30, 70)], fill='#aab6c0')
    draw.ellipse((19, 18, 41, 40), fill=color or '#8595a3', outline='#5e6b77', width=2)
    draw.rounded_rectangle((15, 46, 45, 51), radius=2, fill='#88949e')
    if status in ('ok', 'shortage'):
        badge = create_tray_icon(status).crop((24, 24, 64, 64)).resize((28, 28))
        image.alpha_composite(badge, (32, 0))
    return png_bytes(image)


def create_material_menu_icon(color):
    from PIL import Image, ImageDraw
    image = Image.new('RGBA', (32, 32))
    ImageDraw.Draw(image).ellipse((3, 3, 29, 29), fill=color, outline='#a4abb7', width=2)
    return png_bytes(image)


def png_bytes(image):
    from io import BytesIO
    output = BytesIO()
    image.save(output, format='PNG')
    return output.getvalue()


def install_macos_toolhead_icons(icon):
    """Add images to pystray's native items while preserving its callbacks."""
    import AppKit
    import Foundation
    original = icon._create_menu_item
    def create_item(descriptor, callbacks):
        item = original(descriptor, callbacks)
        toolhead = getattr(descriptor, '_tracker_toolhead', False)
        material_color = getattr(descriptor, '_tracker_material_color', None)
        if toolhead or material_color:
            try:
                if toolhead:
                    payload = create_toolhead_menu_icon(getattr(descriptor, '_tracker_color', None), getattr(descriptor, '_tracker_status', None))
                    size = (18, 22)
                else:
                    payload = create_material_menu_icon(material_color)
                    size = (16, 16)
                data = Foundation.NSData.dataWithBytes_length_(payload, len(payload))
                picture = AppKit.NSImage.alloc().initWithData_(data)
                picture.setSize_(size)
                picture.setTemplate_(False)
                item.setImage_(picture)
            except Exception:
                LOGGER.exception('Could not render forecast menu icon')
        return item
    icon._create_menu_item = create_item
