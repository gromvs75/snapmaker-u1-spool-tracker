from pathlib import Path
import pytest
from tracker_orca_preprint import PreprintSelection
from dev.observer_fixture import payload
from tracker_uid_forecast import SliceForecast
from tracker_uid_forecast import forecast_entry, enrich
from tracker_uid_session import Session


def test_before_upload_reslice_removal_and_restart(tmp_path):
    session=Session(tmp_path/'data',allowed_urls=[])
    folder=tmp_path/'slices'/'project'/'Metadata';folder.mkdir(parents=True)
    path=folder/'.42.0.gcode';path.write_bytes(payload('25.1234, 0, 0, 0'))
    forecast=SliceForecast(session,tmp_path/'slices')
    try:
        assert forecast.poll()['entries'][0]['state']=='pending'
        forecast.observer.settle=0
        ready=forecast.poll();assert ready['entries'][0]['weights'][0]==25.1234
        assert not session.connected and session.call('inspect')['jobs']==[]
        Path(str(path)+'.tmp').write_bytes(payload('30, 0, 0, 0'))
        pending=forecast.poll()['entries'][0]
        assert pending['state']=='pending' and 'weights' not in pending
        Path(str(path)+'.tmp').replace(path);forecast.poll()
        assert forecast.poll()['entries'][0]['weights'][0]==30
        restarted=SliceForecast(session,tmp_path/'slices')
        assert restarted.poll()['entries'][0]['state']=='pending'
        path.unlink()
        assert forecast.poll()['entries'][0]['state']=='removed'
        assert forecast.snapshot()['latest'] is None
    finally:session.close()


def heads(remaining=30000, usable=True):
    return [dict(channel=str(i),spool=dict(spool_id=str(i),remaining_mg=remaining,
                name='PLA '+str(i),details={'color':'#abcdef'}),usable=usable,reason='') for i in range(4)]


def entry(weights, **extra):
    return dict(source='project/Metadata/.42.0.gcode',state='ready',weights=weights,
                completed_at_ns=100000000000,observed_at=100,sha256='a'*64,**extra)


def test_two_materials_cannot_claim_physical_heads():
    preview = forecast_entry(entry([15.08, 2.36, 0, 0], colors=['#FD8008', '#000000']))
    assert preview['materials'] == [
        dict(number=1, grams=15.08, color='#FD8008'),
        dict(number=2, grams=2.36, color='#000000'),
    ]
    assert preview['status'] == 'unknown' and preview['requires_mapping']
    assert preview['rows'] == [] and not preview['mapping_assumed']
    assert forecast_entry(entry([0, 0, 0, 0]))['materials'] == []
    assert forecast_entry(dict(source='x', state='pending'))['rows'] == []


@pytest.mark.parametrize('slice_color,spool_color', [
    ('#000000', '#000000'), ('#1267ab', '#999999'), ('#FFFFFF', '#121212'),
    (None, None), ('#ff8811', None), (None, '#33ff66'),
])
def test_colors_never_change_initial_or_remapped_heads(slice_color, spool_color):
    h = heads()
    for head in h:
        head['spool']['details'] = dict(material='PETG', color=spool_color)
    e = entry([0, 9.31, 0, 0], colors=[None, slice_color], filament_types=['PLA', 'PETG'])
    unassigned = forecast_entry(e, h, 5)
    assert unassigned['status'] == 'ok' and not unassigned['requires_mapping']
    assert unassigned['mapping_source'] == 'slice' and unassigned['mapping_assumed']
    assert [(r['channel'], r['used']) for r in unassigned['rows']] == [('1', 9.31)]
    assert unassigned['rows'][0]['after'] == pytest.approx(20.69)
    assert 'choices' not in unassigned['materials'][0]
    selection = PreprintSelection('u1', e['source'], e['sha256'], {2: '3'})
    shown = forecast_entry(e, h, 5, selection=selection)
    assert shown['mapping_source'] == 'orca'
    assert [(r['channel'], r['used']) for r in shown['rows']] == [('3', 9.31)]
    assert not shown['mapping_assumed']
    assert shown['rows'][0]['after'] == pytest.approx(20.69)
    assert shown['materials'][0]['color'] == slice_color


def test_orca_head_mapping_checks_balance_and_reserve_without_color():
    h = heads()
    h[2]['spool']['remaining_mg'] = 833600
    e = entry([15.08, 2.36, 0, 0])
    selection = PreprintSelection('u1', e['source'], e['sha256'], {1: '2', 2: '0'})
    preview = forecast_entry(e, h, 5, selection=selection)
    assert preview['status'] == 'ok' and not preview['requires_mapping']
    assert [(r['channel'], r['used'], round(r['after'], 2)) for r in preview['rows']] == [
        ('2', 15.08, 818.52), ('0', 2.36, 27.64)]
    h[2]['spool']['remaining_mg'] = 15000
    preview = forecast_entry(e, h, 5, selection=selection)
    assert preview['status'] == 'shortage' and round(preview['rows'][0]['deficit'], 2) == 5.08
    h[2]['forecast_usable'] = False
    assert forecast_entry(e, h, 5, selection=selection)['rows'][0]['remaining'] is None


def test_forecast_printer_isolation_and_accounted_file_exclusion():
    e=entry([25,0,0,0]);snap=dict(entries=[e],latest=e['source'])
    inv=dict(printers={'a':dict(heads=heads(30000)),'b':dict(heads=heads(29000))},
             selected_printer='b',safety_margin_g=5,accounted={})
    f=enrich(snap,inv)
    a_material = f['printers']['a']['entries'][0]['materials'][0]
    b_material = f['printers']['b']['entries'][0]['materials'][0]
    assert a_material['grams'] == b_material['grams'] == 25
    assert 'choices' not in a_material and 'choices' not in b_material
    mapped = enrich(snap, inv, PreprintSelection('b', e['source'], e['sha256'], {1: '0'}))
    assert mapped['printers']['a']['entries'][0]['mapping_source'] == 'slice'
    assert mapped['printers']['a']['entries'][0]['rows'][0]['remaining'] == 30
    assert mapped['printers']['b']['entries'][0]['rows'][0]['deficit'] == 1
    assert f['printers']['a']['heads'][0]['spool']['remaining_mg'] == 30000
    assert f['printers']['b']['heads'][0]['spool']['remaining_mg'] == 29000
    assert f['selected_printer']=='b'
    inv['accounted']={e['sha256']:101}
    assert enrich(snap,inv)['latest'] is None
    e['completed_at_ns']=102000000000
    assert enrich(snap,inv)['latest']==e['source']


def test_used_fifth_profile_keeps_grams_but_never_assumes_a_head():
    from tracker_desktop_model import forecast_view

    e = entry([32.85, 0, 31.01, 8.42, 21.91], plate=3)
    snapshot = enrich(dict(entries=[e], latest=e['source']), dict(
        printers={'u1': dict(heads=heads(100000))}, selected_printer='u1',
        safety_margin_g=5, accounted={},
    ))
    shown = forecast_view(snapshot, 'u1')['entries'][0]
    assert shown['weights'] == e['weights'] and shown['requires_mapping']
    assert shown['unknown'] and not shown['mapping_assumed'] and shown['rows'] == []


def test_reserve_and_selected_printer_survive_restart(tmp_path):
    s=Session(tmp_path,allowed_urls=[])
    try:
        s.call('save_settings',values={'printers':[dict(id='a',name='A',url='http://127.0.0.1:19811')],
                    'selected_printer':'a','safety_margin_g':'10.123'},expected_revision=s.call('settings')['revision'])
    finally:s.close()
    s=Session(tmp_path,allowed_urls=[])
    try:
        value=s.call('forecast_inventory')
        assert value['selected_printer']=='a' and value['safety_margin_g']==10.123
        assert s.call('inspect')['debits']==[] and not s.connected
    finally:s.close()


def test_replacements_follow_slice_and_reserve_without_changing_assignments():
    h = heads(43000)
    e = entry([78], colors=['#FFFFFF'], filament_types=[' PLA '])
    def spare(sid, grams, material='pla', color='#ffffff'):
        return dict(spool_id=sid, name=sid, remaining_mg=round(grams * 1000),
                    details=dict(material=material, color=color))
    stock = [spare('large', 500), spare('best', 96), spare('too little', 87.999),
             spare('other', 89, 'PETG'), spare('black', 89, color='#000000')]
    row = forecast_entry(e, h, 10, available_spools=stock)['rows'][0]
    assert row['status'] == 'shortage' and row['deficit'] == 45
    assert row['spool'] == h[0]['spool'] and row['remaining'] == 43
    assert [(s['name'], s['after']) for s in row['replacements']] == [('best', 18), ('large', 422)]
    stock.append(spare('exact', 88))
    assert forecast_entry(e, h, 10, available_spools=stock)['rows'][0]['replacements'][0]['after'] == 10
    for change in (dict(colors=[]), dict(filament_types=[]), dict(weights=[33])):
        assert 'replacements' not in forecast_entry(dict(e, **change), h, 10, available_spools=stock)['rows'][0]
    e = entry([30, 48], colors=['#ffffff']*2, filament_types=['PLA']*2)
    orca = PreprintSelection('u1', e['source'], e['sha256'], {1:'3', 2:'3'})
    row, = forecast_entry(e, h, 10, selection=orca, available_spools=stock)['rows']
    assert row['channel'] == '3' and row['replacements'][0]['after'] == 10
    e['colors'][1] = '#000000'
    assert 'replacements' not in forecast_entry(e, h, 10, selection=orca, available_spools=stock)['rows'][0]
    e['colors'][1] = '#ffffff'
    rows = forecast_entry(e, heads(1000), 10, available_spools=stock)['rows']
    assert [r['replacements'][0]['name'] for r in rows] == ['exact', 'too little']
