"""The rooms of the house and which device is in which: proposes a room for a device whose name says it, and writes only what the person confirmed."""
import re

# the kinds of things that stand in a room; a phone, an add-on or a sensor of the system does not
ROOM_DOMAINS = ('light', 'switch', 'climate', 'cover', 'camera', 'vacuum', 'media_player', 'fan', 'lock', 'binary_sensor', 'remote')
NOT_ROOM_PLATFORMS = ('mobile_app', 'hassio', 'sun', 'backup')
ROOM_WORD = re.compile(r'^(חדר|ה)\s+|\s+(room)$', re.I)
PREFIXES = '[בלמהוש]?'   # the one-letter words Hebrew writes together with the next one
MAX_ROOMS, MAX_NAME = 60, 40


class Refused(Exception):
    pass


def said_in(word, name):
    return re.search(r'(?<!\w)%s%s(?!\w)' % (PREFIXES, re.escape(word)), name, re.I) is not None


def suggest(name, areas):
    """the area_id the device's name points at, None when it names none or two equally"""
    found = {}
    for area in areas:
        for word in {area['name'].strip(), ROOM_WORD.sub('', area['name'].strip()).strip()}:
            if len(word) > 1 and said_in(word, name):
                found[area['area_id']] = max(found.get(area['area_id'], 0), len(word))
    best = sorted(found.items(), key=lambda item: -item[1])
    return best[0][0] if best and (len(best) == 1 or best[0][1] > best[1][1]) else None


def read(api):
    """{areas: [{area_id, name}], devices: [{id, name, area, suggested}]}: the devices that belong in a room, the ones without a room first"""
    areas = [{'area_id': a['area_id'], 'name': a['name']} for a in api.ws('config/area_registry/list')]
    wanted = {e.get('device_id') for e in api.ws('config/entity_registry/list')
              if e['entity_id'].split('.')[0] in ROOM_DOMAINS and e.get('platform') not in NOT_ROOM_PLATFORMS and not e.get('disabled_by') and not e.get('hidden_by')}
    devices = []
    for device in api.ws('config/device_registry/list'):
        name = device.get('name_by_user') or device.get('name')
        if device['id'] in wanted and name and not device.get('disabled_by') and device.get('entry_type') != 'service':
            area = device.get('area_id')
            devices.append({'id': device['id'], 'name': name, 'area': area, 'suggested': None if area else suggest(name, areas)})
    return {'areas': areas, 'devices': sorted(devices, key=lambda d: (bool(d['area']), d['name']))}


def apply(api, create, assign):
    """create: names of new rooms; assign: {device id: area id, or 'new:<name>' of a room created here}. -> {created, assigned}"""
    create = [str(n).strip() for n in create or [] if str(n).strip()]
    if len(create) > MAX_ROOMS or any(len(n) > MAX_NAME for n in create):
        raise Refused('יותר מדי חדרים, או שם חדר ארוך מדי')
    now = read(api)
    by_name = {a['name']: a['area_id'] for a in now['areas']}
    devices = {d['id'] for d in now['devices']}
    created = 0
    for name in create:
        if name not in by_name:
            by_name[name] = api.ws('config/area_registry/create', name=name)['area_id']
            created += 1
    known = set(by_name.values())
    changes = []
    for device, area in (assign or {}).items():
        area = by_name.get(area[4:]) if str(area).startswith('new:') else area
        if device not in devices or area not in known:
            raise Refused('המכשירים או החדרים השתנו בינתיים, לפתוח את הרשימה מחדש')
        changes.append((device, area))
    for device, area in changes:
        api.ws('config/device_registry/update', device_id=device, area_id=area)
    return {'created': created, 'assigned': len(changes)}
