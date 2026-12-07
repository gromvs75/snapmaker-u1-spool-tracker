"""Join stock U1 metadata to a current RFID observation by channel AND UID.

filament_detect.info is a retained printer record, not proof of tag presence.
Only a full, same-response tracker_uid observation supplies that proof. Nothing
is sent to the printer. Existing decoder metadata always takes precedence.
"""
import math
import re


def _text(value, required=False):
    if not isinstance(value, str) or len(value) > 64 or any(ord(c) < 32 for c in value):
        raise ValueError('Invalid native RFID text')
    value = value.strip()
    if required and (not value or value.upper() in ('NONE', 'UNKNOWN')):
        raise ValueError('Missing native RFID text')
    return value


def _number(value, low, high, scale=1):
    if value is None or value == 0 and type(value) is int:
        return None
    if type(value) is not int or not low <= value / scale <= high:
        raise ValueError('Invalid native RFID number')
    return value / scale


def decode(info, uid):
    if not isinstance(info, dict) or info.get('OFFICIAL') is not True:
        raise ValueError('Not an official RFID record')
    raw_uid = info.get('CARD_UID')
    if (not isinstance(raw_uid, list) or len(raw_uid) not in (4, 7, 10)
            or any(type(n) is not int or not 0 <= n <= 255 for n in raw_uid)
            or bytes(raw_uid).hex().upper() != uid):
        raise ValueError('Native record belongs to another UID')
    brand = _text(info.get('VENDOR'), required=True)
    material = _text(info.get('MAIN_TYPE'), required=True)
    variant = _text(info.get('SUB_TYPE', ''))
    maker = _text(info.get('MANUFACTURER', ''))
    count = info.get('COLOR_NUMS')
    if type(count) is not int or not 1 <= count <= 5:
        raise ValueError('Invalid native RFID color count')
    colors = []
    for index in range(1, count + 1):
        rgb = info.get('RGB_' + str(index))
        if type(rgb) is not int or not 0 <= rgb <= 0xFFFFFF:
            raise ValueError('Invalid native RFID color')
        colors.append('%06X' % rgb)
    alpha = info.get('ALPHA')
    if type(alpha) is not int or not 0 <= alpha <= 255:
        raise ValueError('Invalid native RFID alpha')
    result = dict(schema=1, format='snapmaker-native', uid=uid,
        identity='snapmaker-native:chip:' + uid, manufacturer=brand,
        actual_manufacturer=maker, material=material, variant_id=variant,
        material_id='snapmaker-native:' + material, name=' '.join(filter(None, (material, variant))),
        color=colors[0], colors=colors, alpha=alpha,
        diameter_mm=_number(info.get('DIAMETER'), .5, 4, 100),
        nominal_weight_g=_number(info.get('WEIGHT'), 1, 10000),
        metadata_source='filament_detect.info', native_record=dict(info))
    return result


def validate(value, uid):
    if (value.get('format') != 'snapmaker-native' or type(value.get('schema')) is not int
            or value['schema'] != 1 or not isinstance(uid, str)
            or not re.fullmatch(r'(?:[0-9A-F]{8}|[0-9A-F]{14}|[0-9A-F]{20})', uid)):
        raise ValueError('Invalid native RFID identity')
    decoded = decode(value.get('native_record'), uid)
    if decoded != value:
        raise ValueError('Native metadata disagrees with its source')
    return decoded


def enrich(validated_uid_status, printer_status, max_age):
    """Modify only a newly validated full snapshot; never merge older records."""
    native = printer_status.get('filament_detect') if isinstance(printer_status, dict) else None
    info = native.get('info') if isinstance(native, dict) else None
    if validated_uid_status.get('state') != 'ready' or not isinstance(info, list) or len(info) != 4:
        return
    for channel, row in validated_uid_status['channels'].items():
        age = row.get('age_seconds')
        if (row.get('state') != 'present' or row.get('tag') is not None
                or type(age) not in (int, float) or not math.isfinite(age) or not 0 <= age <= max_age):
            continue
        try:
            tag = decode(info[int(channel)], row['uid'])
        except (ValueError, KeyError, TypeError, OverflowError):
            continue
        row['tag'] = tag
        row.pop('tag_error', None)
