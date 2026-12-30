"""Adds every air conditioner remote of every Tuya infrared hub of the house to the tuya_smart_ir_ac integration. The integration asks for each remote's two
ids by hand; the house's own Tuya cloud project lists them, so nobody copies an id. The keys are used here for the listing and handed to the integration, which
keeps them in Home Assistant; this module keeps nothing."""
import hashlib
import hmac
import json
import time
import urllib.request

import connect

DOMAIN = 'tuya_smart_ir_ac'
ENDPOINTS = {'eu': 'https://openapi.tuyaeu.com', 'us': 'https://openapi.tuyaus.com', 'in': 'https://openapi.tuyain.com', 'cn': 'https://openapi.tuyacn.com',
             'sg': 'https://openapi-sg.iotbing.com'}   # as the integration's own list
AIR_CONDITIONER = 5   # Tuya's category of an infrared remote
HUB_CATEGORIES = ('wnykq', 'qt')
OPTIONS_FLOWS = '/core/api/config/config_entries/options/flow'
ENTRIES = '/core/api/config/config_entries/entry'
TO_ADD = ('device_management', 'climate_management', 'add_climate')
PAGES = 20


def fetch(url, headers):
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as answer:
        return json.loads(answer.read().decode('utf-8'))


def call(base, access_id, secret, path, token='', get=fetch):
    """one signed read of the Tuya cloud"""
    stamp = str(int(time.time() * 1000))
    signed = 'GET\n%s\n\n%s' % (hashlib.sha256(b'').hexdigest(), path)
    sign = hmac.new(secret.encode(), (access_id + token + stamp + signed).encode(), hashlib.sha256).hexdigest().upper()
    headers = {'client_id': access_id, 'sign': sign, 't': stamp, 'sign_method': 'HMAC-SHA256', **({'access_token': token} if token else {})}
    answer = get(base + path, headers)
    if not answer.get('success'):
        raise connect.Refused('Tuya ענה: %s. לבדוק את המפתחות, את האזור ושחשבון האפליקציה מקושר לפרויקט' % str(answer.get('msg'))[:120])
    return answer['result']


def air_conditioners(access_id, secret, region, get=fetch):
    """[{hub, remote, name}] of every air conditioner remote the project sees"""
    if region not in ENDPOINTS:
        raise connect.Refused('אזור לא מוכר')
    read = lambda path, token='': call(ENDPOINTS[region], access_id, secret, path, token, get)
    token = read('/v1.0/token?grant_type=1')['access_token']
    devices, last = [], ''
    for _ in range(PAGES):
        found = read('/v1.0/iot-01/associated-users/devices?%ssize=100' % ('last_row_key=%s&' % last if last else ''), token)
        devices += found['devices']
        last = found.get('last_row_key', '')
        if not found.get('has_more'):
            break
    remotes = []
    for device in devices:
        if device.get('category') in HUB_CATEGORIES or 'IR' in device.get('product_name', ''):
            remotes += [{'hub': device['id'], 'remote': r['remote_id'], 'name': r['remote_name']}
                        for r in read('/v2.0/infrareds/%s/remotes' % device['id'], token) or [] if str(r.get('category_id')) == str(AIR_CONDITIONER)]
    return remotes


def entry_of(api):
    return next((e['entry_id'] for e in api.http('GET', ENTRIES, None, connect.TIMEOUT) if e['domain'] == DOMAIN), None)


def ensure_entry(api, access_id, secret, region):
    """the integration's entry, made with these keys when the house has none"""
    if entry_of(api):
        return entry_of(api)
    step = api.http('POST', connect.FLOWS, {'handler': DOMAIN}, connect.TIMEOUT)
    step = api.http('POST', '%s/%s' % (connect.FLOWS, step['flow_id']),
                    connect.body_of(step, {'access_id': access_id, 'access_secret': secret, 'country': region}), connect.TIMEOUT)
    if step.get('type') != 'create_entry' or not entry_of(api):
        raise connect.Refused('האינטגרציה לא קיבלה את המפתחות: %s' % (', '.join((step.get('errors') or {}).values()) or step.get('reason') or step.get('type')))
    return entry_of(api)


def add_remote(api, entry, remote):
    """'done', 'there' or what the integration said"""
    step = api.http('POST', OPTIONS_FLOWS, {'handler': entry}, connect.TIMEOUT)
    path = '%s/%s' % (OPTIONS_FLOWS, step['flow_id'])
    try:
        for choice in TO_ADD:
            if step.get('type') != 'menu' or choice not in step.get('menu_options', []):
                return 'מסך ההגדרות של האינטגרציה השתנה'
            step = api.http('POST', path, {'next_step_id': choice}, connect.TIMEOUT)
        body = dict(connect.schema_defaults(step.get('data_schema')), infrared_id=remote['hub'], device_id=remote['remote'], name=remote['name'])
        step = api.http('POST', path, body, connect.TIMEOUT)
        if step.get('type') == 'create_entry':
            return 'done'
        errors = ', '.join((step.get('errors') or {}).values())
        return 'there' if errors.startswith('device_already_configured') else errors or 'לא נוסף'
    finally:
        if step.get('type') != 'create_entry':
            try:
                api.http('DELETE', path, None, connect.TIMEOUT)
            except Exception:   # the form expires by itself
                pass


def add_all(api, access_id, secret, region, get=fetch):
    """[{name, done, text}] of every air conditioner remote of the house"""
    remotes = air_conditioners(access_id, secret, region, get)
    if not remotes:
        raise connect.Refused('לא נמצאו שלטי מזגן. באפליקציית Smart Life מוסיפים לרכזת שלט לכל מזגן')
    entry = ensure_entry(api, access_id, secret, region)
    results = []
    for remote in remotes:
        try:
            said = add_remote(api, entry, remote)
        except Exception as error:   # one remote never stops the others
            said = connect.without(str(error), {'access_secret': secret, 'access_id': access_id})
        results.append({'name': remote['name'], 'done': said in ('done', 'there'), 'text': '' if said in ('done', 'there') else said})
    return results
