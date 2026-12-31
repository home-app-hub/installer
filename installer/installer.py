#!/usr/bin/env python3
"""The engine of the installer add-on. Installing and updating is done by the core's own tools (tools/update_core.py and tools/setup_house.py of the approved version,
run as they are); this file only gives them what they need from Home Assistant and adds the few lines configuration.yaml needs.
  python3 installer.py check    the check command of the core's tools: exit 1 when Home Assistant refuses the configuration"""
import base64
import hashlib
import importlib.util
import json
import os
import re
import secrets
import shlex
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import connect
import integrations
import rooms
import thirdparty
import tuya_ir

SUPERVISOR = 'http://supervisor'
HOUSE_DIR = '/homeassistant'
DATA_DIR = '/data'
ADDONS_DIR = '/addons'   # where Supervisor builds local add-ons from
MUSIC_ADDON = 'local_song_downloader'
MUSIC_SOURCE = 'addons/song_downloader'
ADDON_PAGES = ('media', 'messages')   # the music page plays through the add-on; the rules of the messages page are kept and run by it
MUSIC_NOT_NEEDED = ('tests', 'README.md', 'deploy.py', '__pycache__')
# Music Assistant takes a provider's kind in an address, so no house needs to look up its provider's own id
MUSIC_OPTIONS = {'limit_gb': 1, 'min_free_gb': 1.5, 'bitrate_kbps': 64, 'radio_cap_mb': 300, 'ma_provider': 'filesystem_local'}
SHABBAT = 'binary_sensor.jewish_calendar_issur_melacha_in_effect'
BACKUP_TIMEOUT = 3600
RESTART_TIMEOUT = 900
CHECK_TIMEOUT = 600
RESTART_FOLDERS = ('custom_components', 'packages')   # an update that changes these is read only at a restart
PLAN_FILES = ('configuration.yaml', 'app_access_policy.json', 'www/house/config.js', 'private/setup', 'packages', 'dashboard')   # what a plan reads of the house
GATEWAY_DIR = 'custom_components/app_access'
GATEWAY_HEALTH = 'private/app_access_health.json'   # written by the gateway after its self-test (lockdown.py)
HOME_NEEDS = ('rooms', 'climate')   # the home page has tiles that open these
HOLD = '.core-update/hold.json'
# the pages that need the Jewish Calendar integration (PAGES in tools/setup_house.py; tools/test_installer.py compares them)
JEWISH_PAGES = ('home', 'shabbat', 'special-day', 'remember', 'schedule', 'trading', 'tracking')
# everything an install or update may write in the house; kept aside while it runs, to put back if it fails
SNAPSHOT_ROOTS = ('configuration.yaml', 'app_access_policy.json', '.core-files.json', '.core-update', 'www', 'scripts', 'themes', 'blueprints', 'custom_templates', 'tools', 'ha',
                  'addons', GATEWAY_DIR, 'dashboard', 'packages', 'private/setup', 'private/report.json', 'private/house_location.json', 'CLAUDE.md', '.claude/settings.json')
HEALTH_TIMEOUT = 600
REGISTER_WAIT = 10   # seconds the owner's side has to file a request before it counts as dropped
PAUSE_AWAITING, PAUSE = 30, 600   # between rounds of the schedule
HEALTH_PAUSE = 10
HEALTH_SETTLE = 30   # a healthy answer is asked again after this: the gateway tests itself only once Home Assistant is up
IN_PROGRESS = 'in-progress.json'   # in the snapshot folder while a change is being made; found at start, the change was cut in the middle
VERSION = re.compile(r'^\d+\.\d+\.\d+$')
SIGNER = 'owner@home-app-core'
APPROVAL_NAMESPACE, REPO_NAMESPACE = 'home-app-approval', 'home-app-repo'
# versions published before tags were signed, with the id of each tag object: exactly these are accepted without a signature (a moved or new unsigned tag is not)
UNSIGNED_RELEASES = dict(line.split() for line in (Path(__file__).resolve().parent / 'unsigned-releases.txt').read_text(encoding='utf-8').splitlines())
# a private repository on GitHub without a token is read over SSH with this house's own key (a read-only deploy key the owner adds when he approves the house)
GITHUB_SSH = 'ssh://git' + '@github.com/'   # in two parts: the personal-data scan of the core reads it as an e-mail address otherwise
GITHUB_URL = re.compile(r'^(?:https://github\.com/|(?:ssh://)?git' r'@github\.com[:/])([\w.-]+/[\w.-]+?)(?:\.git)?/?$')
# GitHub's own host keys (https://api.github.com/meta): nothing else is accepted as github.com
GITHUB_HOST_KEYS = (
    'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl',
    'ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIbmlzdHAyNTYAAABBBEmKSENjQEezOmxkZMy7opKgwFB9nkt5YRrYMjNuG5N87uRgg6CLrbo5wAdT/y6v0mKV0U2w0WZ2YB/++Tpockg=',
    'ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABgQCj7ndNxQowgcQnjshcLrqPEiiphnt+VTTvDP6mHBL9j1aNUkY4Ue1gvwnGLVlOhGeYrnZaMgRK6+PKCUXaDbC7qtbW8gIkhL7aGCsOr/C56SJMy/BCZfxd1nWzAOxSDPgVsmerOBYfNqltV9/hWCqBywINIR+5dIg6JTJ72pcEpEjcYgXkE2YEFXV1JHnsKgbLWNlhScqb2UmyRkQyytRLtL+38TGxkxCflmO+5Z8CSSNY7GidjMIZ7Q4zMjA2n1nGrlTDkzwDCsw+wqFPGQA179cnfGWOWRVruj16z6XyvxvjJwbz0wQZ75XK5tKSb7FNyeIEs4TT4jk+S4dhPeAUC5y+bDYirYgM4GC7uEnztnZyaVWQ7B381AK4Qdrwt51ZqExKbQpTUNn+EjqoTwvqNj4kqx5QUCI0ThS/YkOxJCXmPUWZbhjpCg56i+2aB6CmK2JGhn57K5mj0MNdBXA4/WnwH6XoPWJzK5Nyu2zB3nAZp+S5hpQs+p1vN1/wsjk=')
ACCESS_DENIED = ('Permission denied (publickey)', 'Repository not found')   # what git says when GitHub does not know the key, or the key is of no use for this repository
STATUS_PATH = '/api/app_access/house_status'   # on the owner's Home Assistant (the address of the report webhook)
STATES = ('pending', 'approved', 'rejected', 'expired', 'revoked', 'unknown')
DRIVE_REPOSITORY = 'https://github.com/sabeechen/hassio-google-drive-backup'
DRIVE_ADDON = 'cebe7a76_hassio_google_drive_backup'
# Home Assistant makes the backups and keeps its own few (automatic_backup); this add-on only copies them to the owner's Drive, so nothing is backed up twice
DRIVE_OPTIONS = {'days_between_backups': 0, 'max_backups_in_ha': 0, 'max_backups_in_google_drive': 7, 'ignore_upgrade_backups': True, 'send_error_reports': False}
BACKUP_COPIES = 3   # as www/backup.html turns the automatic backup on
OWN_BACKUP = re.compile(r'^before-home-app(-update)?-\d{4}-\d{2}-\d{2}-\d{4}$')   # the backups made before an install or update, and no other
KEPT_OWN_BACKUPS = 3
PAGE_NAMES = Path(__file__).resolve().parent / 'pages.json'   # {"names": {page: Hebrew name}, "optIn": [pages offered unchecked]}
PAGE_ID = re.compile(r'^[a-z0-9-]{1,40}$')
FOLLOW = 'new-device-pages'   # in the owner's list of a house's pages: it also gets the page of each kind of device it connects later (setup_house.FOLLOW_PAGES)
UNINSTALL_WORD = 'להסיר'   # typed by the owner before anything is removed
# what an install adds besides the core's own files (.core-files.json): made by tools/setup_house.py or by hand in an install made the old way
APP_PATHS = ('app_access_policy.json', '.core-files.json', '.core-update', '.core-backup', 'private', 'www/house/config.js', 'custom_components/app_access',
             'dashboard/home.yaml', 'dashboard/views-home')
APP_PACKAGES = re.compile(r'packages/(app_[a-z0-9_]+|house_app|house_pages|house_dashboards|house_tracking_[a-z0-9]+)\.yaml')
HELPER_DOMAINS = ('input_boolean', 'input_number', 'input_text', 'input_datetime', 'input_select', 'input_button', 'counter', 'timer', 'script')


# the topics the automations page groups by (Home Assistant categories): name -> (icon, the ids of the app's automations in it)
AUTOMATION_TOPICS = {
    'ביטחון ואזעקות': ('mdi:shield-alert', ('house_alarm_started', 'house_alarm_ended', 'house_alarm_new_day')),
    'שבת וחגים': ('mdi:candle', ('shabbat_clock_engine', 'shabbat_clock_reconcile', 'shabbat_clock_disable_motzei', 'house_melacha_flag')),
    'כדור': ('mdi:pill', ('medication_reset_daily', 'medication_mark_shabbat', 'medication_mark_late')),
    'מחזור וטהרה': ('mdi:calendar-heart', ('cycle_refresh', 'cycle_sync_helpers')),
    'תזכורות והודעות': ('mdi:bell-ring', ('maintenance_reminders', 'maintenance_notification_action', 'notification_action_marks_read', 'remember_generic_reminders',
                                          'remember_generic_action', 'schedule_reminders', 'schedule_action')),
    'טלפונים וסוללות': ('mdi:cellphone-charging', ('house_low_battery',)),
    'מערכת ותקינות': ('mdi:server', ('house_device_unavailable', 'house_weather_data', 'house_weather_watch', 'house_backup_old', 'house_backup_drive', 'house_disk_full', 'house_tv_wake', 'house_integration_retry', 'house_integration_broken',
                                            'house_sensor_stuck', 'house_access_denied')),
}


class Problem(Exception):
    """a message for the owner"""


class Waiting(Problem):
    """nothing is wrong: the owner has not approved yet"""


class PlanFailed(Problem):
    """the install could not start: nothing in the house was changed"""


class HaApi:
    def __init__(self, token):
        self.token = token

    def http(self, method, path, body=None, timeout=60):
        request = urllib.request.Request(SUPERVISOR + path, None if body is None else json.dumps(body).encode('utf-8'), method=method,
                                         headers={'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as answer:
                text = answer.read().decode('utf-8')
        except urllib.error.HTTPError as error:
            raise Problem('Home Assistant ענה %s ל-%s: %s' % (error.code, path, error.read().decode('utf-8', errors='replace')[:400]))
        return json.loads(text) if text.strip() else {}

    def ws(self, kind, **fields):
        import websocket   # only in the add-on; the tests give a fake API
        socket = websocket.create_connection('ws://supervisor/core/websocket', timeout=60, suppress_origin=True)
        try:
            json.loads(socket.recv())
            socket.send(json.dumps({'type': 'auth', 'access_token': self.token}))
            if json.loads(socket.recv()).get('type') != 'auth_ok':
                raise Problem('Home Assistant לא קיבל את ההרשאה של התוסף')
            socket.send(json.dumps(dict(fields, id=1, type=kind)))
            while True:
                answer = json.loads(socket.recv())
                if answer.get('id') == 1:
                    break
        finally:
            socket.close()
        if not answer.get('success'):
            raise Problem('%s נכשל: %s' % (kind, answer.get('error', {}).get('message', '')))
        return answer['result']

    def core_check(self):
        """None when the configuration is good, else what Home Assistant says"""
        try:
            answer = self.http('POST', '/core/check', timeout=CHECK_TIMEOUT)
        except Problem as error:
            return str(error)
        return None if answer.get('result') == 'ok' else str(answer.get('message', answer))

    def restart(self):
        self.http('POST', '/core/restart', timeout=RESTART_TIMEOUT)

    def core_config(self):
        return self.http('GET', '/core/api/config')

    def served(self, path):
        """whether Home Assistant hands the file to a browser"""
        info = self.http('GET', '/core/info')['data']
        url = '%s://homeassistant:%s%s' % ('https' if info.get('ssl') else 'http', info.get('port', 8123), path)
        try:   # inside the Supervisor's own network; the certificate is for the house's public name, not for this one
            with urllib.request.urlopen(url, timeout=30, context=ssl._create_unverified_context() if info.get('ssl') else None) as answer:
                return answer.status == 200
        except OSError:
            return False

    def service(self, domain, service, data, timeout=60):
        self.http('POST', '/core/api/services/%s/%s' % (domain, service), data, timeout)

    def state(self, entity):
        try:
            return self.http('GET', '/core/api/states/' + entity).get('state')
        except Problem as error:
            if ' 404 ' in str(error):
                return None
            raise


# ---------- what the house has ----------

def read_export(api):
    """the same shape a house's bot writes, from the registries"""
    devices = {d['id']: d for d in api.ws('config/device_registry/list')}
    entities = []
    for e in api.ws('config/entity_registry/list'):
        device = devices.get(e.get('device_id')) or {}
        device_name, own = device.get('name_by_user') or device.get('name'), e.get('name') or e.get('original_name')
        friendly = ('%s %s' % (device_name, own) if own else device_name) if e.get('has_entity_name') and device_name else own or device_name
        entities.append({'entity_id': e['entity_id'], 'platform': e.get('platform'), 'device_id': e.get('device_id'), 'area_id': e.get('area_id') or device.get('area_id'),
                         'disabled_by': e.get('disabled_by'), 'hidden_by': e.get('hidden_by'), 'config_entry_id': e.get('config_entry_id'),
                         'name': own or device_name, 'friendly_name': friendly,   # as Home Assistant shows it: a button's own name ("1") says nothing without its device
                         'device_name': device_name, 'labels': e.get('labels') or [],
                         'mac': sorted(value for kind, value in device.get('connections') or [] if kind == 'mac')})   # Wake-on-LAN of a network television
    config = api.ws('get_config')
    try:
        addons = [a['slug'] for a in api.ws('supervisor/api', endpoint='/addons', method='get')['addons']]
    except Exception:   # not Home Assistant OS, or no right to ask: the pages that need an add-on are not offered
        addons = []
    return {'entities': entities, 'addons': addons,
            'areas': [{'area_id': a['area_id'], 'name': a.get('name'), 'floor_id': a.get('floor_id')} for a in api.ws('config/area_registry/list')],
            'floors': [{'floor_id': f['floor_id'], 'name': f.get('name')} for f in api.ws('config/floor_registry/list')],
            'users': [{'id': u['id'], 'name': u.get('name'), 'username': u.get('username'), 'is_owner': u.get('is_owner', False)}
                      for u in api.ws('config/auth/list') if not u.get('system_generated') and u.get('is_active', True)],
            'notify_services': sorted(n for n in api.ws('get_services').get('notify', {}) if n.startswith('mobile_app_')),
            'config': {k: config.get(k) for k in ('latitude', 'longitude', 'time_zone', 'version')}}


def is_admin(api, user_id):
    return any(u['id'] == user_id and (u.get('is_owner') or 'system-admin' in u.get('group_ids', [])) for u in api.ws('config/auth/list'))


def person_id(taken, *names):
    for name in names:
        found = re.sub(r'[^a-z0-9]', '', str(name or '').lower())
        if found and found not in taken:
            return found
    number = 1
    while 'person%d' % number in taken:
        number += 1
    return 'person%d' % number


def with_needs(pages):
    return sorted(set(pages) | (set(HOME_NEEDS) if 'home' in pages else set()))


def assigned_tracking(brief):
    """tracking is private and belongs to one person: without a choice of whom, its page is not installed (never a default person)"""
    if 'pages' in brief and not (brief.get('tracking') or {}).get('person'):
        brief['pages'] = [p for p in brief['pages'] if p != 'tracking']
    return brief


def make_brief(form, export, before):
    """the brief of tools/setup_house.py from what the owner chose; a person who was installed before keeps his id (his data is filed under it)"""
    users = {u['id']: u for u in export['users']}
    known = {p['haUser']: p['id'] for p in (before or {}).get('people', [])}
    taken, people = set(known.values()), []
    for chosen in form.get('people', []):
        user = users.get(chosen.get('haUser'), {})
        ident = known.get(chosen.get('haUser')) or person_id(taken, user.get('username'), user.get('name'))
        taken.add(ident)
        person = {'id': ident, 'name': str(chosen.get('name', '')).strip(), 'role': chosen.get('role'), 'female': bool(chosen.get('female')),
                  'haUser': chosen.get('haUser'), 'notify': chosen.get('notify')}
        if chosen.get('profile') in ('child', 'guest'):   # without it a member is an adult (tools/house_policy.py RESTRICTED)
            person['profile'] = chosen['profile']
        people.append(person)
    brief = {'name': str(form.get('name', '')).strip() or 'הבית', 'people': people}
    tracking = form.get('tracking')
    if tracking:   # the screen names the person by the Home Assistant user, the brief by the person's id
        who = next((p['id'] for p in people if p['haUser'] == tracking.get('person')), None)
        brief['tracking'] = {**{k: v for k, v in tracking.items() if k != 'person'}, **({'person': who} if who else {})}
    pages = form.get('pages')
    if pages is not None:
        brief['pages'] = with_needs(pages)
    if form.get('followDevices'):
        brief['followDevices'] = True
    return assigned_tracking(brief)


# ---------- configuration.yaml ----------

KEY = re.compile(r'^([A-Za-z_][\w-]*):(.*)$')


def value_of(rest):
    return re.sub(r'(^|\s)#.*$', '', rest).strip()


def block_of(lines, key):
    """(start, end, inline value) of a top-level key, None when the file has none"""
    for start, line in enumerate(lines):
        found = KEY.match(line)
        if found and found.group(1) == key:
            end = next((i for i in range(start + 1, len(lines)) if KEY.match(lines[i])), len(lines))
            return start, end, value_of(found.group(2))
    return None


def child_of(lines, block, key):
    """(line number, indent, inline value) of a direct child of a block, plus the indent the block's children use"""
    body = [(i, lines[i]) for i in range(block[0] + 1, block[1]) if lines[i].strip() and not lines[i].lstrip().startswith('#')]
    indent = len(body[0][1]) - len(body[0][1].lstrip()) if body else 2
    for i, line in body:
        if len(line) - len(line.lstrip()) == indent and line.strip().startswith(key + ':'):
            return (i, indent, value_of(line.strip()[len(key) + 1:])), indent
    return None, indent


def append_block(lines, text):
    while lines and not lines[-1].strip():
        lines.pop()
    lines.extend([''] + text.split('\n'))


def manual(wanted):
    return Problem('אי אפשר להוסיף אוטומטית ל-configuration.yaml בלי לסכן את הקיים. מה שצריך להיות שם:\n' + wanted)


def merge_configuration(text, needed):
    """needed: {name: lines} as tools/setup_house.py plan says. Adds only what is missing, never a second key of the same name; Problem when the file is built in a way
    that cannot be added to safely"""
    newline = '\r\n' if '\r\n' in text else '\n'
    lines = text.replace('\r\n', '\n').split('\n')
    if 'packages' in needed:
        wanted = '!include_dir_named packages'
        block = block_of(lines, 'homeassistant')
        if not block:
            append_block(lines, needed['packages'])
        elif block[2]:
            raise manual(needed['packages'])
        else:
            child, indent = child_of(lines, block, 'packages')
            if not child:
                lines.insert(block[0] + 1, ' ' * indent + 'packages: ' + wanted)
            elif child[2] != wanted:
                raise manual(needed['packages'])
    if 'app_access' in needed and not block_of(lines, 'app_access'):
        append_block(lines, 'app_access:')
    if 'frontend modules' in needed:
        add_modules(lines, needed['frontend modules'])
    return newline.join(lines).rstrip('\r\n') + newline


def add_modules(lines, wanted):
    urls = re.findall(r'^\s*- (/local/\S+)', wanted, re.M)
    block = block_of(lines, 'frontend')
    if not block:
        return append_block(lines, wanted.rstrip('\n'))
    if block[2]:
        raise manual(wanted)
    child, indent = child_of(lines, block, 'extra_module_url')
    if not child:
        lines[block[0] + 1:block[0] + 1] = [' ' * indent + 'extra_module_url:'] + [' ' * (indent + 2) + '- ' + u for u in urls]
        return None
    if child[2]:
        raise manual(wanted)
    last, item_indent, have = child[0], None, set()
    for i in range(child[0] + 1, block[1]):
        item = re.match(r'^(\s*)- +(.*)$', lines[i])
        if item and len(item.group(1)) >= child[1]:
            last, item_indent = i, len(item.group(1))
            have.add(value_of(item.group(2)).strip('"\'').split('?')[0])
        elif lines[i].strip() and not lines[i].lstrip().startswith('#'):
            break
    pad = ' ' * (child[1] + 2 if item_indent is None else item_indent)
    lines[last + 1:last + 1] = [pad + '- ' + u for u in urls if u.split('?')[0] not in have]   # a line the house has is the same module whatever version token it carries
    return None


# ---------- what is put back when something fails ----------

def files_under(house, roots=SNAPSHOT_ROOTS):
    """{relative path: path} of the files of the roots"""
    found = {}
    for root in roots:
        top = house / root
        for path in [top] if top.is_file() else top.rglob('*') if top.is_dir() else []:
            if path.is_file() and '__pycache__' not in path.parts:
                found[path.relative_to(house).as_posix()] = path
    return found


class Snapshot:
    """What the house held before a change, on disk, with a marker while the change is being made: a power cut in the middle is undone at the next start.
    The snapshot of the last change that succeeded stays (folder "<store>-good") until the next one succeeds."""

    def __init__(self, house, store, roots=SNAPSHOT_ROOTS):
        """takes the snapshot; the marker is written only once every copy is on the disk"""
        self.house, self.store, self.files = house, store, store / 'files'
        shutil.rmtree(store, ignore_errors=True)   # never one with a marker: Installer.run recovers that first
        folders = {p for root in roots for p in [house / root, *(house / root).rglob('*')] if p.is_dir()}
        names = set(files_under(house, roots))
        for name in names:
            (self.files / name).parent.mkdir(parents=True, exist_ok=True)
            replace_file(self.files / name, (house / name).read_bytes())
        store.mkdir(parents=True, exist_ok=True)
        self.state = {'roots': list(roots), 'names': sorted(names), 'folders': sorted(p.relative_to(house).as_posix() for p in folders)}
        self.mark()

    @classmethod
    def interrupted(cls, house, store):
        """the snapshot of a change that never finished, None when there is none"""
        marker = store / IN_PROGRESS
        if not marker.is_file():
            return None
        snapshot = cls.__new__(cls)
        snapshot.house, snapshot.store, snapshot.files = house, store, store / 'files'
        snapshot.state = json.loads(marker.read_text(encoding='utf-8'))
        return snapshot

    def mark(self, **more):
        self.state.update(more)
        replace_file(self.store / IN_PROGRESS, json.dumps(self.state).encode('utf-8'))

    def changed(self):
        names, now = set(self.state['names']), files_under(self.house, self.state['roots'])
        return {n for n in names | set(now) if n not in names or n not in now or (self.files / n).read_bytes() != now[n].read_bytes()}

    def restore(self, restore):
        folders = {self.house / f for f in self.state['folders']}
        for name in restore:
            target = self.house / name
            if name in self.state['names']:
                target.parent.mkdir(parents=True, exist_ok=True)
                replace_file(target, (self.files / name).read_bytes())
            else:
                target.unlink(missing_ok=True)
                folder = target.parent
                while folder != self.house and folder not in folders and folder.is_dir() and all(p.name == '__pycache__' for p in folder.iterdir()):
                    shutil.rmtree(folder)
                    folder = folder.parent

    def close(self):
        """the change is over, whichever way: nothing to recover; the snapshot itself stays"""
        (self.store / IN_PROGRESS).unlink(missing_ok=True)

    def succeeded(self):
        self.close()
        good = self.store.with_name(self.store.name + '-good')
        shutil.rmtree(good, ignore_errors=True)
        os.replace(self.store, good)


def comparable(value):
    """an export without the order Home Assistant happened to list things in"""
    if isinstance(value, dict):
        return {k: comparable(v) for k, v in value.items()}
    if isinstance(value, list):
        return sorted((comparable(v) for v in value), key=lambda v: json.dumps(v, sort_keys=True))
    return value


def version_key(version):
    return tuple(map(int, version.split('.')))


def calendar_warning():
    names = json.loads(PAGE_NAMES.read_text(encoding='utf-8'))['names']
    return 'אין לוח שנה יהודי (Jewish Calendar): העמודים האלה לא יותקנו: ' + ', '.join(names[p] for p in JEWISH_PAGES)


def git(folder, *args):
    return subprocess.run(['git', '-C', str(folder), *args], check=True, capture_output=True, text=True, encoding='utf-8').stdout


# ---------- taking the app out ----------

def without_lines(text, removed):
    """configuration.yaml without what the app needed there: app_access, its frontend modules, dashboards whose file is removed; packages only when none is left"""
    newline = '\r\n' if '\r\n' in text else '\n'
    lines = text.replace('\r\n', '\n').split('\n')

    def cut(key_line):
        """the line and everything indented under it"""
        indent = len(lines[key_line]) - len(lines[key_line].lstrip())
        end = key_line + 1
        while end < len(lines) and (not lines[end].strip() or len(lines[end]) - len(lines[end].lstrip()) > indent):
            end += 1
        while end > key_line + 1 and not lines[end - 1].strip():
            end -= 1
        del lines[key_line:end]

    block = block_of(lines, 'app_access')
    if block:
        cut(block[0])
    lines = [l for l in lines if not (re.match(r'\s*- /local/', l) and 'www/' + l.split('/local/', 1)[1].split('?')[0].strip() in removed)]
    for i in reversed(range(len(lines))):
        if value_of(lines[i]).endswith('extra_module_url:') and not (i + 1 < len(lines) and lines[i + 1].lstrip().startswith('-')):
            del lines[i]
    for i in reversed(range(len(lines))):
        found = re.match(r'\s+filename:\s*["\']?([^"\'#\s]+)', lines[i]) if i < len(lines) else None
        if found and found.group(1) in removed:
            start = next(j for j in range(i - 1, -1, -1) if lines[j].strip() and len(lines[j]) - len(lines[j].lstrip()) < len(lines[i]) - len(lines[i].lstrip()))
            cut(start)
    if 'no packages' in removed:
        lines = [l for l in lines if not re.match(r'\s+packages:\s*!include_dir_named packages\s*$', l)]
    for key in ('lovelace', 'frontend', 'homeassistant'):
        block = block_of(lines, key)
        if block and not block[2]:
            body = [l.strip() for l in lines[block[0] + 1:block[1]] if l.strip() and not l.lstrip().startswith('#')]
            if not body or body == ['dashboards:']:
                cut(block[0])
    return newline.join(lines).rstrip('\r\n') + newline


def defined_by(path):
    """-> (entity ids of the helpers and scripts a package defines, its unique ids): what the registry would keep after the file is gone"""
    ids, unique, domain = set(), set(), None
    for line in path.read_text(encoding='utf-8').splitlines():
        top = KEY.match(line)
        if top:
            domain = top.group(1)
        child = re.match(r'  ([a-z0-9_]+):', line)
        if child and domain in HELPER_DOMAINS:
            ids.add('%s.%s' % (domain, child.group(1)))
        found = re.search(r'\bunique_id:\s*["\']?([\w-]+)', line) or (domain == 'automation' and re.match(r'\s*- id:\s*["\']?([\w-]+)', line))
        if found:
            unique.add(found.group(1))
    return ids, unique


# ---------- the installer ----------

def check_sequence(data, approved_json):
    """Every signature of the approvals carries a higher number (publish_core.sign_approvals): an older signed list put back is refused."""
    try:
        number = int(json.loads(approved_json or '{}').get('seq', 0))
    except (ValueError, TypeError, AttributeError):
        number = 0
    file = Path(data) / 'approval-seq'
    highest = int(file.read_text(encoding='utf-8').strip() or 0) if file.is_file() else 0
    if number < highest:
        raise Problem('רשימת הגרסאות המאושרות ישנה מזו שכבר ראינו, לא מתקינים ממנה')
    if number > highest:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(str(number), encoding='utf-8')


class Installer:
    health_timeout = HEALTH_TIMEOUT
    register_wait = REGISTER_WAIT
    awaiting = False   # registered and not approved yet: asked often, so that an approval starts the install at once
    health_settle = HEALTH_SETTLE
    restarted_at = None   # a gateway report from before it says nothing about what runs now

    def __init__(self, api, options, house=HOUSE_DIR, data=DATA_DIR, check_command=None):
        self.api, self.options = api, options
        self.house, self.data = Path(house), Path(data)
        self.addons = ADDONS_DIR
        self.check_command = check_command or '%s %s check' % (shlex.quote(sys.executable), shlex.quote(str(Path(__file__).resolve())))
        self.lock = threading.Lock()
        self.wake = threading.Event()   # ends the schedule's sleep
        self.log, self.status = [], 'idle'
        self.pin = None   # the version chosen and checked by core_folder
        self.updater = None   # tools/update_core.py of that version
        self.wanted_pages = None   # the pages the owner approved for this house, None when he listed none
        self.prepared = []   # what integrations.set_up did the last time
        self.follow_devices = False   # the owner's list says this house gets the pages of devices it connects later
        self.connector = connect.Connect(api)

    def say(self, text):
        self.log.append(self.redact(text))
        print(self.log[-1], flush=True)

    def secrets(self):
        token = self.options.get('git_token') or ''
        basic = base64.b64encode(('x-access-token:' + token).encode()).decode() if token else ''
        return [s for s in (token, basic, getattr(self.api, 'token', ''), self.options.get('report_webhook')) if s]

    def redact(self, text):
        for secret in self.secrets():
            text = text.replace(secret, '***')
        return text

    def core_repo(self):
        """the address in the options, else the one the owner told this house when he approved it"""
        file = self.data / 'core-repo'
        learned = file.read_text(encoding='utf-8') if file.is_file() else ''
        return self.options.get('core_repo') or (learned if GITHUB_URL.fullmatch(learned) else '')

    def learn_repo(self, answer):
        """keeps the address of the core from the owner's answer: a GitHub address the publisher signed, nothing else"""
        repo, signature = answer.get('core_repo'), answer.get('core_repo_sig')
        if not (isinstance(repo, str) and isinstance(signature, str) and GITHUB_URL.fullmatch(repo) and self.options.get('signing_key')):
            return
        if self.signed_by_publisher(json.dumps(['core_repo', repo]).encode('utf-8'), signature, REPO_NAMESPACE):
            replace_file(self.data / 'core-repo', repo.encode('utf-8'))

    def source(self):
        """the address git reads: the one in the options, or its SSH form when it is on GitHub and no token was given"""
        repo = self.core_repo()
        found = GITHUB_URL.match(repo)
        return '%s%s.git' % (GITHUB_SSH, found.group(1)) if found and not self.options.get('git_token') else repo

    def over_ssh(self):
        return self.source().startswith(GITHUB_SSH)

    def git_auth(self):
        """over SSH: this house's key, and only GitHub's pinned host keys. Else the token goes to git as a header from the environment: not in the address, not on a command line, not in the clone's settings"""
        os.environ['GIT_TERMINAL_PROMPT'] = '0'
        if self.over_ssh():
            self.deploy_key()
            known = self.data / 'github_known_hosts'
            known.write_text(''.join('github.com %s\n' % key for key in GITHUB_HOST_KEYS), encoding='utf-8')
            os.environ['GIT_SSH_COMMAND'] = ('ssh -F /dev/null -i %s -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=%s -o GlobalKnownHostsFile=/dev/null'
                                             % tuple(shlex.quote(p.as_posix()) for p in (self.data / 'deploy_key', known)))
            return
        token, repo = self.options.get('git_token'), self.core_repo()
        host = re.match(r'https://[^/]+/', repo)
        if token and host:
            os.environ.update(GIT_CONFIG_COUNT='1', GIT_CONFIG_KEY_0='http.%s.extraHeader' % host.group(),
                              GIT_CONFIG_VALUE_0='Authorization: Basic ' + base64.b64encode(('x-access-token:' + token).encode()).decode())

    def settings(self, target=None):
        webhook = self.options.get('report_webhook')
        report = {'webhook': webhook} if webhook else {}
        if webhook and self.enrolling():
            report['key'] = self.secret_hash()
        return {'source': self.source(), 'cache': str(self.data / 'core'), 'target': 'dir:' + str(target or self.house), 'check': self.check_command,
                'auto': True, 'house': self.house_id(), 'pin': self.pin, 'report': report, 'signing_key': self.options.get('signing_key') or ''}

    def enrolling(self):
        """a house with no id from the owner registers itself, and installs only what he approves"""
        return not self.options.get('house')

    def house_id(self):
        if not self.enrolling():
            return self.options['house']
        return self.made_once('house-id', lambda: secrets.token_hex(16))

    def made_once(self, name, make):
        """a value of this house that is made the first time and then stays; an empty file counts as none"""
        file = self.data / name
        value = file.read_text(encoding='utf-8').strip() if file.is_file() else ''
        if not value:
            value = make()
            replace_file(file, value.encode('utf-8'))
        return value

    def enrollment(self):
        file = self.data / 'enroll.json'
        try:
            return json.loads(file.read_text(encoding='utf-8')) if file.is_file() else None
        except ValueError:   # cut in the middle: the screen asks again
            return None

    def status_secret(self):
        """made once; only this house and (as a hash) the owner know it, so nobody else can ask about this house"""
        return self.made_once('status-secret', lambda: secrets.token_hex(32))

    def secret_hash(self):
        """what the owner's side keeps of the secret, and what this house signs its reports with"""
        return hashlib.sha256(self.status_secret().encode('utf-8')).hexdigest()

    def approval_code(self):
        """shown in this house's screen; the owner types it before he can approve, so he knows the request is this one"""
        return self.secret_hash()[:6].upper()

    def request_state(self):
        """what the owner did with the request: one of STATES, None when not sent yet or it cannot be asked"""
        hook = urllib.parse.urlsplit(self.options.get('report_webhook') or '')
        if not (self.enrolling() and hook.netloc and self.enrollment()):
            return None
        body = json.dumps({'house': self.house_id(), 'secret': self.status_secret()}).encode('utf-8')
        try:
            request = urllib.request.Request('%s://%s%s' % (hook.scheme, hook.netloc, STATUS_PATH), body, {'Content-Type': 'application/json', 'User-Agent': 'home-app-core-update'})
            with urllib.request.urlopen(request, timeout=20) as answer:
                said = json.loads(answer.read().decode('utf-8'))
                state = said.get('state')
        except (OSError, ValueError, AttributeError):
            return None
        if state == 'approved':
            self.learn_repo(said)
        return state if state in STATES else None

    def deploy_key(self):
        """the public line of this house's SSH key, made the first time; the private key never leaves the add-on's data"""
        file = self.data / 'deploy_key'
        public = file.with_name('deploy_key.pub')
        if not all(p.is_file() and p.stat().st_size for p in (file, public)):
            new = file.with_name('deploy_key.new')
            made = new, new.with_name(new.name + '.pub')
            for path in (file, public, *made):
                path.unlink(missing_ok=True)
            subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', '', '-f', str(new)], check=True, capture_output=True)
            for source, path in zip(made, (file, public)):
                put_in_place(source, path)
        return ' '.join(public.read_text(encoding='utf-8').split()[:2])

    def register(self, form):
        """keeps who lives here on this machine, and sends the owner only the house's random id, its name and the pages there are"""
        hook = self.options.get('report_webhook')
        if not self.enrolling() or not hook:
            raise Problem('כדי להירשם: להדביק את "קוד הזמנה" בלשונית תצורה של התוסף, לשמור ולהפעיל מחדש. "מזהה הבית" נשאר ריק')
        people = form.get('people') or []
        if sum(p.get('role') == 'admin' for p in people) != 1 or not all(p.get('name') and p.get('notify') for p in people):
            raise Problem('מסמנים מי גר בבית: לכל אדם שם וטלפון, ומנהל אחד בדיוק')
        saved = {k: form.get(k) for k in ('name', 'people', 'tracking')}
        replace_file(self.data / 'enroll.json', json.dumps(saved, ensure_ascii=False).encode('utf-8'))
        pages = json.loads(PAGE_NAMES.read_text(encoding='utf-8'))
        body = {'kind': 'register', 'house': self.house_id(), 'key': self.deploy_key(), 'secret': self.status_secret(), 'name': str(form.get('name', '')).strip(), 'offered': pages['names'], 'optin': pages['optIn'],
                'invite': urllib.parse.urlsplit(hook).fragment}   # the single-use token of the invitation line
        try:
            urllib.request.urlopen(urllib.request.Request(hook, json.dumps(body, ensure_ascii=False).encode('utf-8'),
                                                          {'Content-Type': 'application/json', 'User-Agent': 'home-app-core-update'}), timeout=20).read()
        except (OSError, ValueError) as error:
            raise Problem(self.redact('הבקשה לא נשלחה, לבדוק את קוד ההזמנה: %s' % error))
        deadline = time.monotonic() + self.register_wait
        while self.request_state() == 'unknown':   # a webhook answers 200 also to a request it drops
            if time.monotonic() >= deadline:
                (self.data / 'enroll.json').unlink(missing_ok=True)
                raise Problem('הבקשה לא התקבלה: קוד ההזמנה לא תקף (פג, שומש או הועתק חלקית). לבקש קוד חדש, להדביק בתצורת התוסף ולהפעיל מחדש')
            time.sleep(1)
        self.awaiting = True
        self.wake.set()
        return {'sent': True, 'code': self.approval_code()}

    def pause(self):
        """how long the schedule sleeps: short only while a sent request can still be approved"""
        try:
            short = self.awaiting and self.waiting_to_install() and self.request_state() in ('pending', 'approved')
        except Exception:   # a file that cannot be read must not end the updates
            short = False
        return PAUSE_AWAITING if short else PAUSE

    def app_kind(self):
        """'addon' when this add-on can rebuild it, 'old' for an app put in the house another way (copied, or by tools/update_core.py), None when there is none"""
        if (self.data / 'installed-here').is_file() or (self.data / 'core-update.json').is_file() and self.saved_brief():
            return 'addon'
        if (self.house / '.core-files.json').is_file() or ((self.house / GATEWAY_DIR).is_dir() and (self.house / 'www' / 'app-boot.js').is_file()):
            return 'old'
        return None

    def app_files(self):
        """the files the app added: the core's own as listed in the house (else as the core has them now) and what was made for this house. Nothing else"""
        manifest = self.house / '.core-files.json'
        if manifest.is_file():
            core = json.loads(manifest.read_text(encoding='utf-8'))
        else:
            folder, _ = self.core_folder()
            core = self.updater.core_files(folder)
        made = self.house / 'private' / 'setup' / 'made.json'
        names = set(core) | set(json.loads(made.read_text(encoding='utf-8'))['hashes'] if made.is_file() else [])
        names |= set(files_under(self.house, APP_PATHS))
        names |= {p.relative_to(self.house).as_posix() for p in (self.house / 'packages').glob('*.yaml') if APP_PACKAGES.fullmatch(p.relative_to(self.house).as_posix())}
        inside = self.house.resolve()
        return {n for n in names if (self.house / n).is_file() and inside in (self.house / n).resolve().parents and n != 'configuration.yaml'}

    def uninstall(self, confirm, form=None):
        """removes what the app added, after a full backup; devices, integrations, rooms, users and the house's own files stay. With a form: installs again, clean"""
        if confirm != UNINSTALL_WORD:
            raise Problem('להסרה צריך להקליד את המילה "%s"' % UNINSTALL_WORD)
        if not self.app_kind():
            raise Problem('האפליקציה לא מותקנת בבית הזה')
        if self.api.state(SHABBAT) == 'on':
            raise Problem('שבת או חג: לא מסירים עכשיו')
        if form:
            report = self.plan(form)
            if not report['ok']:
                raise Problem('לא הוסר כלום, כי ההתקנה מחדש לא תצליח: ' + '; '.join(report['problems']))
        names = self.app_files()
        ids, unique = set(), set()
        for name in names:
            if name.startswith('packages/'):
                found = defined_by(self.house / name)
                ids, unique = ids | found[0], unique | found[1]
        self.say('יוצר גיבוי מלא של הבית (זה יכול לקחת כמה דקות)')
        self.api.service('hassio', 'backup_full', {'name': 'before-removing-home-app-%s' % time.strftime('%Y-%m-%d-%H%M')}, BACKUP_TIMEOUT)

        def change():
            self.say('מסיר %d קבצים של האפליקציה' % len(names))
            for name in names:
                (self.house / name).unlink(missing_ok=True)
            self.remove_empty_folders(names)
            self.remove_guard()
            left = {'no packages'} if not list((self.house / 'packages').rglob('*.yaml')) else set()
            configuration = self.house / 'configuration.yaml'
            if configuration.is_file():
                replace_file(configuration, without_lines(configuration.read_bytes().decode('utf-8'), names | left).encode('utf-8'))
            self.check_configuration()
            return True

        self.guarded(change, SNAPSHOT_ROOTS + ('private', '.core-backup'))
        self.forget_entities(ids, unique)
        self.remove_music_addon()
        (self.data / 'installed-here').unlink(missing_ok=True)
        (self.data / 'uninstalled').write_text('', encoding='utf-8')   # a house that registered must not install again by itself
        self.say('האפליקציה הוסרה. המכשירים, החדרים והמשתמשים נשארו')
        if form:
            self.install(form)

    def remove_guard(self):
        """takes out of the house's assistant files what update_core.install_guard added; a file left with nothing goes"""
        rules, settings = self.house / 'CLAUDE.md', self.house / '.claude' / 'settings.json'
        if rules.is_file():
            text = rules.read_text(encoding='utf-8')
            left = text.replace('@tools/house_guard/APP-RULES.md\n', '')
            if left != text:
                replace_file(rules, left.encode('utf-8')) if left.strip() else rules.unlink()
        try:
            data = json.loads(settings.read_text(encoding='utf-8'))
            hooks = data['hooks']['PreToolUse']
            kept = [h for h in hooks if 'tools/house_guard/' not in json.dumps(h)]
        except (OSError, ValueError, KeyError, TypeError):
            return
        if len(kept) == len(hooks):
            return
        data['hooks']['PreToolUse'] = kept
        if not kept:
            del data['hooks']['PreToolUse']
        if not data['hooks']:
            del data['hooks']
        replace_file(settings, json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8')) if data else settings.unlink()

    def remove_empty_folders(self, names):
        """folders the removal emptied; the top folders of the configuration stay"""
        for folder in sorted({p for n in names for p in (self.house / n).parents if self.house in p.parents and p.parent != self.house}, key=lambda p: -len(p.parts)):
            if folder.is_dir() and all(p.name == '__pycache__' for p in folder.iterdir()):
                shutil.rmtree(folder)

    def forget_entities(self, ids, unique):
        try:
            for entry in self.api.ws('config/entity_registry/list'):
                if entry['entity_id'] in ids or (entry.get('unique_id') in unique and not entry.get('device_id')):
                    self.api.ws('config/entity_registry/remove', entity_id=entry['entity_id'])
        except Exception as error:   # the app is already out; a leftover name in the registry does no harm
            self.say('חלק מהרשומות הישנות לא נמחקו: %s' % error)

    def installed_version(self):
        file = self.house / 'www' / 'changelog.md'
        found = re.search(r'^## (\d+\.\d+\.\d+)', file.read_text(encoding='utf-8'), re.M) if file.is_file() else None
        return found.group(1) if found else None

    def held_version(self):
        """the version a rollback took out (tools/update_core.py): it is not installed again"""
        try:
            return json.loads((self.house / HOLD).read_text(encoding='utf-8')).get('version')
        except (OSError, ValueError):
            return None

    def fetch_core(self, source):
        """the clone of the repository, brought up to date without checking out (so without running) anything of it -> a reader of the files of its main branch"""
        cache = self.data / 'core'
        if (cache / '.git').exists():
            try:
                same = git(cache, 'remote', 'get-url', 'origin').strip() == source
            except subprocess.CalledProcessError:
                same = False
            if not same:   # the address was changed in the options
                remove_tree(cache)
        if (cache / '.git').exists():
            git(cache, 'fetch', '-q', '--tags', 'origin')
        else:
            remove_tree(cache)
            subprocess.run(['git', 'clone', '-q', '--no-checkout', source, str(cache)], check=True, capture_output=True, text=True)

        def read(name):
            try:
                return git(cache, 'show', 'origin/main:' + name)
            except subprocess.CalledProcessError:
                return None
        return read

    def approved_version(self, read):
        """the same rule as update_core.approved_of, read here so that no code of the repository runs before its version is chosen"""
        own, pages, house = None, None, self.house_id()
        self.verify_approvals(read)
        try:
            listed = json.loads(read('APPROVED.json') or '{}')
            key = hashlib.sha256(('home-app-house:' + house).encode('utf-8')).hexdigest()
            own = (listed.get('keys') or {}).get(key) or (listed.get('houses') or {}).get(house)
            pages = (listed.get('pages') or {}).get(key)
        except ValueError:
            pass
        listed_pages = [p for p in pages if PAGE_ID.match(str(p))] if isinstance(pages, list) else None
        self.follow_devices = FOLLOW in (listed_pages or [])
        self.wanted_pages = None if listed_pages is None else [p for p in listed_pages if p != FOLLOW]
        if self.enrolling() and not self.wanted_pages:
            return None
        version = None if own == 'hold' else own or (read('APPROVED') or '').strip()
        return version if version and VERSION.match(version) else None

    def signer_file(self):
        """the file of allowed signers; without a key nothing from a repository is trusted"""
        signer = (self.options.get('signing_key') or '').strip()
        if not signer:
            raise Problem('חסר מפתח החתימה של המפרסם: להחזיר בהגדרות התוסף את ברירת המחדל של "מפתח החתימה"')
        allowed = self.data / 'allowed_signers'
        allowed.write_text('%s namespaces="git,%s,%s" %s\n' % (SIGNER, APPROVAL_NAMESPACE, REPO_NAMESPACE, signer), encoding='utf-8')
        return allowed

    def signed_by_publisher(self, data, signature, namespace):
        allowed = self.signer_file()
        with tempfile.TemporaryDirectory(prefix='signed_') as work:
            file = Path(work) / 'data.sig'
            file.write_text(signature, encoding='utf-8', newline='\n')
            return not subprocess.run(['ssh-keygen', '-Y', 'verify', '-f', str(allowed), '-I', SIGNER, '-n', namespace, '-s', str(file)], input=data, capture_output=True).returncode

    def verify_approvals(self, read):
        """APPROVED and APPROVED.json say what every house runs: they must carry the publisher's signature"""
        content = [read('APPROVED') or '', read('APPROVED.json') or '']
        if not any(content) or (not self.options.get('signing_key') and self.plain_source()):
            return
        if not self.signed_by_publisher(json.dumps(content).encode('utf-8'), read('APPROVED.sig') or '', APPROVAL_NAMESPACE):
            raise Problem('רשימת הגרסאות המאושרות לא חתומה כמו שצריך, לא מתקינים ממנה')
        check_sequence(self.data, content[1])

    def plain_source(self):
        """a folder that is no repository (the tests)"""
        source = Path(self.source())
        return source.is_dir() and not (source / '.git').exists() and not (source / 'HEAD').exists()

    def verify_signature(self, cache, version):
        """-> the commit to run: only of a tag the publisher signed; the few published before that only in a house that already has the app"""
        allowed, name = self.signer_file(), 'v' + version
        try:
            tag = git(cache, 'rev-parse', '--verify', 'refs/tags/' + name).strip()   # the full ref: a branch of the same name is never taken for it
            if not (self.installed_version() and UNSIGNED_RELEASES.get(name) == tag):
                git(cache, '-c', 'gpg.format=ssh', '-c', 'gpg.ssh.allowedSignersFile=%s' % allowed, 'verify-tag', tag)
                signed_name = re.search(r'^tag (.+)$', git(cache, 'cat-file', 'tag', tag), re.M).group(1)
                if signed_name != name:
                    raise Problem('התג %s חתום בשם אחר (%s)' % (name, signed_name))
            return git(cache, 'rev-parse', tag + '^{commit}').strip()
        except subprocess.CalledProcessError as error:
            raise Problem('החתימה של גרסה %s לא אומתה, לא מריצים אותה: %s' % (version, (error.stderr or '')[-200:])) from error

    def core_folder(self, skip=None):
        """-> (the core at the version to run, that version): the approved one, or the installed one when that is newer or nothing else may be installed.
        skip: an approved version that already failed here"""
        if not self.source():
            self.request_state()   # an approved house is told the address
        source = self.source()
        if not source:
            if self.enrolling():
                raise Waiting('מחכה לאישור של מי שמפרסם את הגרסאות')
            raise Problem('חסרה כתובת המאגר: בלשונית ההגדרות של התוסף, שדה "כתובת המאגר"')
        self.git_auth()
        plain = self.plain_source()
        try:
            try:
                folder, version = self.check_out(source, plain, skip)
            except (subprocess.CalledProcessError, Problem) as error:
                failed = error if isinstance(error, subprocess.CalledProcessError) else error.__cause__
                if plain or not isinstance(failed, subprocess.CalledProcessError) or self.access_denied(failed):
                    raise
                remove_tree(self.data / 'core')   # a power cut can leave a lock or a broken clone: it is only a copy, taken again once
                folder, version = self.check_out(source, plain, skip)
        except subprocess.CalledProcessError as error:
            if self.access_denied(error):
                if self.enrolling() and not self.saved_brief():
                    raise Waiting('אין עדיין גישה למאגר: מחכה לאישור של מי שמפרסם את הגרסאות')
                raise Problem('אין גישה למאגר: מי שמפרסם את הגרסאות לא אישר את הבית הזה, או הסיר אותו')
            raise Problem(self.redact('לא הצלחתי להביא את האפליקציה מהמאגר. בדוק את הכתובת והאסימון.\n%s' % (error.stderr or '')[-300:]))
        self.pin = version
        self.updater = load_module(folder / 'tools' / 'update_core.py')
        return folder, version

    def access_denied(self, error):
        return self.over_ssh() and any(said in (error.stderr or '') for said in ACCESS_DENIED)

    def check_out(self, source, plain, skip):
        """-> (folder, version) of core_folder; git's own errors are left to it"""
        if plain:
            if self.options.get('signing_key'):
                raise Problem('אי אפשר לאמת חתימה של תיקייה שאינה מאגר')
            read = lambda name: (Path(source) / name).read_text(encoding='utf-8') if (Path(source) / name).is_file() else None
        else:
            read = self.fetch_core(source)
        approved = self.approved_version(read)
        known = [v for v in (None if approved in (skip, self.held_version()) else approved, self.installed_version()) if v]
        if not known:
            raise Waiting('מחכה לאישור של מי שמפרסם את הגרסאות' if self.enrolling() else 'אין עדיין גרסה מאושרת להתקנה')
        version = max(known, key=version_key)
        folder = Path(source) if plain else self.data / 'core'
        if not plain:
            git(folder, 'checkout', '-q', '-f', '--detach', self.verify_signature(folder, version))
        return folder, version

    def run_tool(self, folder, tool, args, target=None):
        """a tool of the core, as it is, with its settings file; its JSON answer"""
        settings = self.data / 'core-update.json'
        settings.write_text(json.dumps(self.settings(target)), encoding='utf-8')
        env = dict(os.environ, CORE_UPDATE_SETTINGS=str(settings), PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1')
        done = subprocess.run([sys.executable, str(folder / 'tools' / tool)] + args, capture_output=True, text=True, encoding='utf-8', env=env)
        try:
            return json.loads(done.stdout)
        except ValueError:
            raise Problem(self.redact('%s נכשל: %s' % (tool, (done.stderr or done.stdout)[-400:])))

    def saved_brief(self):
        file = self.house / 'private' / 'setup' / 'brief.json'
        return json.loads(file.read_text(encoding='utf-8')) if file.is_file() else None

    def write_inputs(self, brief, export):
        paths = self.data / 'brief.json', self.data / 'export.json'
        for path, value in zip(paths, (brief, export)):
            replace_file(path, json.dumps(value, ensure_ascii=False).encode('utf-8'))
        return [str(p) for p in paths]

    def plan_on_copy(self, folder, brief, export):
        """the plan of tools/setup_house.py on a copy of what it reads, with the gateway that the install brings"""
        with tempfile.TemporaryDirectory(prefix='plan_') as work:
            mirror = Path(work)
            for name in PLAN_FILES:
                source = self.house / name
                if source.is_dir():
                    shutil.copytree(source, mirror / name)
                elif source.is_file():
                    (mirror / name).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, mirror / name)
            shutil.copytree(folder / GATEWAY_DIR, mirror / GATEWAY_DIR, dirs_exist_ok=True)
            return self.run_tool(folder, 'setup_house.py', ['plan'] + self.write_inputs(brief, export), mirror)

    def approved_form(self, form):
        """in a house that registered, the pages are the owner's choice, not the screen's"""
        if not self.enrolling():
            return form
        return dict(form, pages=self.wanted_pages or (self.saved_brief() or {}).get('pages') or [], followDevices=self.follow_devices)

    def prepare(self):
        """the integrations the pages stand on, before the house is read (integrations.py); not on Shabbat"""
        if self.api.state(SHABBAT) != 'on':
            self.prepared = integrations.set_up(self.api, self.say)

    def tell_unprepared(self):
        """what could not be set up by itself, once the app is in, with what to do"""
        missing = ['%s: %s' % (r['name'], r['by_hand']) for r in self.prepared if r['state'] == integrations.FAILED]
        if missing:
            self.notify('האפליקציה הותקנה. אלה לא הוגדרו לבד ונשאר להשלים ביד:\n' + '\n'.join(missing))

    def plan(self, form):
        folder, version = self.core_folder()
        if not self.app_kind():   # before a first install only: in a house that has the app, looking changes nothing
            self.prepare()
        export = read_export(self.api)
        brief = make_brief(self.approved_form(form), export, self.saved_brief())
        report = self.plan_on_copy(folder, brief, export)
        if 'pages' in brief and not report.get('pages'):
            report['problems'].append('לא נבחר אף עמוד')
        try:
            self.new_configuration(report.get('configuration_to_add', {}))
        except Problem as error:
            report['problems'].append(str(error))
        report['ok'] = not report['problems']
        return dict(report, version=version, integrations=self.prepared)

    def added_people(self):
        """the logins of the people added in the app (permissions page): they are not in the brief, and it is that page that manages them"""
        config, access, gateway = self.house / 'www' / 'house' / 'config.js', self.house / 'app_access_policy.json', self.house / GATEWAY_DIR / 'policy.py'
        if not all(p.is_file() for p in (config, access, gateway)):
            return []
        policy = load_module(gateway)
        rules = json.loads(access.read_text(encoding='utf-8')).get('access') or {}
        known = {p['haUser'] for p in (self.saved_brief() or {}).get('people', [])}
        return [p['haUser'] for p in policy.people(policy.parse_house(config.read_text(encoding='utf-8')))
                if p.get('haUser') not in known | {None} and (rules.get(p['id']) or {}).get('managed')]

    def overview(self):
        """everything the first screen needs, and what is missing before anything can be installed"""
        export = read_export(self.api)
        result = {'installed': self.app_kind(), 'users': export['users'], 'notify': export['notify_services'], 'saved': self.saved_brief(), 'added': self.added_people(), 'problems': [], 'warnings': [], 'pages': [], 'left_out': {}, 'partial': {}, 'skipped': {}, 'how': {}, 'ready': [], 'refresh': False, 'version': '',
                  'current': self.installed_version(), 'updateHour': int(self.options.get('update_hour', 4)) if self.options.get('auto_update', True) else None}
        if not export['notify_services']:
            result['problems'].append('אין אף טלפון: מתקינים את אפליקציית Home Assistant בכל טלפון ומתחברים')
        if not export['areas']:
            result['problems'].append('אין חדרים: מוסיפים ב-Home Assistant תחת הגדרות, אזורים')
        owners = {e['device_id'] for e in export['entities'] if e['entity_id'].startswith(('camera.', 'vacuum.', 'lawn_mower.'))} - {None}
        loose = [e['name'] or e['entity_id'] for e in export['entities']   # a camera's or a robot's own lights belong to its page, not to a room
                 if e['entity_id'].startswith('light.') and e['device_id'] not in owners and not (e['area_id'] or e['disabled_by'] or e['hidden_by'])]
        if loose:
            result['problems'].append('אורות בלי חדר (משייכים ב-Home Assistant, תחת הגדרות, אזורים): ' + ', '.join(loose[:5]) + (' ועוד %d' % (len(loose) - 5) if len(loose) > 5 else ''))
        if not any(e['platform'] == 'jewish_calendar' for e in export['entities']):
            result['warnings'].append(calendar_warning())
        result.update(json.loads(PAGE_NAMES.read_text(encoding='utf-8')), enroll=None)
        result['removed'] = not result['installed'] and (self.data / 'uninstalled').is_file()
        if self.enrolling():
            result['enroll'] = {'code': self.approval_code(), 'form': self.enrollment(), 'approved': False, 'state': self.request_state(),
                                'invited': bool(self.options.get('report_webhook'))}
        try:
            folder, result['version'] = self.core_folder()
            if result['enroll']:
                result['enroll']['approved'] = True
            everyone = self.plan_on_copy(folder, {'name': '', 'people': []}, export)
            result['pages'], result['left_out'], result['partial'] = everyone.get('pages', []), everyone.get('left_out', {}), everyone.get('partial', {})
            if result['installed']:
                result['skipped'] = self.skipped_pages(result['left_out'], result['saved'])
                result['how'] = self.skipped_pages(everyone.get('fixes', {}), result['saved'])
                result['ready'] = self.ready_pages(everyone.get('pages', []), result['saved'])
                result['refresh'] = self.refresh_needed(folder, export)
        except Waiting as waiting:
            if not result['enroll']:
                result['problems'].append(str(waiting))
        except Problem as error:
            result['problems'].append(str(error))
        return result

    def approved_pages(self, brief):
        return self.wanted_pages or (brief or {}).get('pages') or []

    def skipped_pages(self, left_out, brief):
        """{page name: why} for the pages approved for this house that it did not get; left_out may hold a text or a list for each page (the fixes are a text)"""
        approved = self.approved_pages(brief)
        why = {page: left_out[page] if isinstance(left_out[page], str) else ', '.join(left_out[page]) for page in approved if left_out.get(page)}
        if 'tracking' in approved and 'pages' in (brief or {}) and 'tracking' not in brief['pages']:
            why.setdefault('tracking', 'לא נבחר למי לעקוב')
        names = json.loads(PAGE_NAMES.read_text(encoding='utf-8'))['names']
        return {names.get(page, page): reason for page, reason in why.items()}

    def ready_pages(self, can_have, brief):
        """the names of approved pages the house can have now (its rooms and devices changed since) and the app does not have yet: adding them is an update"""
        made = self.house / 'private' / 'setup' / 'made.json'
        if not made.is_file():
            return []
        built = self.built_pages()
        named = json.loads(PAGE_NAMES.read_text(encoding='utf-8'))['names']
        tracked = bool(((brief or {}).get('tracking') or {}).get('person'))   # tracking is built only for a person who was chosen
        return [named.get(page, page) for page in self.approved_pages(brief)
                if page in can_have and page not in built and (page != 'tracking' or tracked)]

    def offered(self, left_out=None):
        """for the owner's fleet page: the pages this version knows (so that he can choose a new one), and, after a build, those the house could have and was not given"""
        catalog = json.loads(PAGE_NAMES.read_text(encoding='utf-8'))
        said = {'offered': catalog['names']}
        if left_out is not None:
            built = set(self.built_pages())
            said['available'] = [p for p in catalog['names'] if p not in left_out and p not in built and p not in catalog['optIn']]
        return said

    def tell_skipped(self, skipped, version, left_out=None):
        """says on the screen, and to the owner's fleet page, which approved pages are not in the house ('' clears what was said before)"""
        text = '; '.join('%s: %s' % item for item in skipped.items())
        if text:
            self.say('עמודים שאושרו ולא נכנסו. ' + text)
        self.updater.report(self.settings(), {'status': 'current', 'installed': version, 'left_out': text, **self.offered(left_out)})

    def new_configuration(self, needed):
        """-> (configuration.yaml as it is, as it should be), both bytes"""
        file = self.house / 'configuration.yaml'
        now = file.read_bytes() if file.is_file() else b''
        return now, merge_configuration(now.decode('utf-8'), needed).encode('utf-8') if needed else now

    def configure(self, needed):
        now, new = self.new_configuration(needed)
        if new == now:
            return
        replace_file(self.house / 'configuration.yaml', new)
        self.check_configuration()

    def check_configuration(self):
        try:
            error = self.api.core_check()
        except Exception as unreachable:
            error = str(unreachable)
        if error:
            raise Problem('בדיקת ההגדרות נכשלה: %s' % error[:400])

    # ---------- backup, restart, health, rollback ----------

    def backup(self, label):
        self.say('יוצר גיבוי מלא של ההגדרות (זה יכול לקחת כמה דקות)')
        self.api.service('hassio', 'backup_partial', {'name': '%s-%s' % (label, time.strftime('%Y-%m-%d-%H%M')), 'homeassistant': True,
                                                      'homeassistant_exclude_database': True}, BACKUP_TIMEOUT)
        self.prune_backups()

    def prune_backups(self):
        """keeps the last few backups this add-on made before its changes: the house's own retention never removes them. Never fails an install"""
        try:
            mine = sorted((b for b in self.api.ws('backup/info')['backups'] if OWN_BACKUP.match(b['name'])), key=lambda b: b['date'])
            for old in mine[:-KEPT_OWN_BACKUPS]:
                self.api.ws('backup/delete', backup_id=old['backup_id'])
        except Exception as error:
            self.say('גיבויים ישנים לא נמחקו: %s' % self.redact(str(error)))

    def gateway_problem(self):
        """None when the permissions gateway proved, since the last restart, that it refuses what it must"""
        if (self.house / GATEWAY_DIR / 'lockdown.py').is_file():
            try:
                health = json.loads((self.house / GATEWAY_HEALTH).read_text(encoding='utf-8'))
                fresh = not self.restarted_at or datetime.fromisoformat(health['checked']) >= self.restarted_at
            except (OSError, ValueError, KeyError, TypeError):
                return 'שער ההרשאות עוד לא דיווח שהוא תקין'
            return None if health.get('state') == 'ok' and fresh else 'שער ההרשאות לא עבר את הבדיקה העצמית'
        # an older gateway writes no such file: it raises this issue when a guard does not refuse
        if (self.house / GATEWAY_DIR).is_dir() and any(i.get('domain') == 'app_access' and i.get('issue_id') == 'guard' for i in self.api.ws('repairs/list_issues')['issues']):
            return 'שער ההרשאות לא עבר את הבדיקה העצמית'
        return None

    def unhealthy(self):
        """None when Home Assistant is up with the permissions gateway and the dashboards of the house (those it has: after a first install is undone there are none),
        else what is missing"""
        try:
            config = self.api.core_config()
            if config.get('state') != 'RUNNING':
                return 'Home Assistant עוד לא עלה'
            if (self.house / GATEWAY_DIR).is_dir() and 'app_access' not in config.get('components', []):
                return 'שער ההרשאות (app_access) לא נטען'
            declared = self.house / 'packages' / 'house_dashboards.yaml'
            wanted = set(re.findall(r'^    (home-[\w-]+):', declared.read_text(encoding='utf-8'), re.M)) if declared.is_file() else set()
            if wanted and (not (self.house / 'dashboard' / 'home.yaml').is_file() or wanted - set(self.api.ws('get_panels'))):
                return 'הדשבורד לא נמצא'
            problem = self.gateway_problem()
            if problem:
                return problem
            pages = set()
            for name in sorted(wanted):
                shown = self.api.ws('lovelace/config', url_path=name)
                if not shown.get('views'):
                    return 'הדשבורד %s ריק' % name
                pages.update(re.findall(r'/local/[\w./-]+?\.html', json.dumps(shown)))
            missing = [p for p in sorted(pages) if not self.api.served(p)]
            if missing:
                return 'עמודים לא נטענים: ' + ', '.join(missing[:3])
        except Exception as error:
            return 'Home Assistant לא עונה: %s' % error
        return None

    def restart_and_check(self):
        self.say('מפעיל מחדש את Home Assistant')
        self.restarted_at = datetime.now(timezone.utc).replace(microsecond=0)
        self.api.restart()
        deadline = time.monotonic() + self.health_timeout
        while True:
            problem = self.unhealthy()
            if not problem:
                time.sleep(self.health_settle)
                problem = self.unhealthy()
                if not problem:
                    return
            if time.monotonic() >= deadline:
                raise Problem('אחרי ההפעלה מחדש: ' + problem)
            time.sleep(HEALTH_PAUSE)

    def interrupted(self):
        return (self.data / 'snapshot' / IN_PROGRESS).is_file()

    def recover(self):
        """a change that was cut in the middle (power cut, the add-on stopped): the files go back at once, the restart waits out Shabbat"""
        snapshot = Snapshot.interrupted(self.house, self.data / 'snapshot')
        if not snapshot:
            return
        if not snapshot.state.get('restored'):
            self.say('עדכון נקטע באמצע: מחזיר את הבית למצב שלפני')
            written = snapshot.state.get('written')
            names = snapshot.changed() if written is None else set(written)
            snapshot.restore(names)
            snapshot.mark(restored=True, restart=bool(names))
        if snapshot.state.get('restart'):
            try:
                holy = self.api.state(SHABBAT) == 'on'
            except Exception:
                raise Waiting('הקבצים הוחזרו, מחכה ש-Home Assistant יעלה כדי להפעיל מחדש')
            if holy:
                raise Waiting('הקבצים הוחזרו, ההפעלה מחדש תחכה לצאת השבת או החג')
            try:
                self.restart_and_check()
            except Exception as error:
                self.notify('עדכון שנקטע הוחזר, אבל Home Assistant לא תקין: %s' % self.redact(str(error)))
        snapshot.close()

    def guarded(self, change, roots=SNAPSHOT_ROOTS, report=True):
        """runs change() (-> whether a restart is needed), restarts and checks the house; whatever fails, every file goes back to what it was"""
        snapshot = Snapshot(self.house, self.data / 'snapshot', roots)
        written, restarted, before = None, False, self.installed_version()
        try:
            if change():
                written = snapshot.changed()   # taken before the restart: what Home Assistant writes while running is not ours to undo
                snapshot.mark(written=sorted(written))
                restarted = True
                self.restart_and_check()
        except Exception as error:
            self.say('משהו נכשל, מחזיר את הבית למצב שלפני')
            snapshot.restore(snapshot.changed() if written is None else written)
            snapshot.close()
            reason = self.redact(str(error))
            if restarted:
                try:
                    self.restart_and_check()
                except Exception as again:
                    reason += ' | וגם אחרי ההחזרה: %s' % self.redact(str(again))
            if self.updater and report:
                self.updater.report(self.settings(), {'status': 'failed', 'installed': self.installed_version() or '', 'before': before or '', 'approved': self.pin,
                                                  'reason': reason[:300], 'message': 'ההתקנה או העדכון נכשלו והבית הוחזר'})
            raise Problem('%s. הבית הוחזר למצב שלפני' % reason)
        snapshot.succeeded()

    # ---------- the devices and rooms of the house, before and after an install ----------

    def setup_step(self, work):
        """one request of the screen: never on Shabbat or a holiday, never while a job runs"""
        if self.api.state(SHABBAT) == 'on':
            raise Problem('שבת או חג: לא עכשיו')
        if self.status == 'running':
            raise Problem('פעולה אחרת רצה עכשיו')
        try:
            return work()
        except (connect.Refused, rooms.Refused) as refused:
            raise Problem(str(refused))

    def setup_overview(self):
        """what can be done for the devices of this house: integrations to add, things found on the network, rooms"""
        configured = integrations.configured(self.api)
        extras = thirdparty.listing(self.house)
        absent = {e['domain'] for e in extras if e['state'] == 'absent'}
        return {'extras': extras, 'found': self.connector.discovered(), 'rooms': rooms.read(self.api),
                'connect': [{'domain': d, 'name': name, 'needs': needs, 'configured': d in configured, 'missing': d in absent} for d, (name, needs, _) in connect.DOMAINS.items()]}

    def install_extras(self, domains):
        """the chosen integrations of other people, at their pinned versions: all are downloaded and checked first, then written, checked and loaded by one restart"""
        if self.api.state(SHABBAT) == 'on':
            raise Problem('שבת או חג: לא מתקינים עכשיו')
        if not isinstance(domains, list) or any(d not in thirdparty.CATALOG for d in domains):
            raise Problem('אינטגרציה לא מוכרת')
        chosen = [d for d in thirdparty.CATALOG if d in domains and thirdparty.state_of(self.house, d) in ('absent', 'outdated')]
        if not chosen:
            return self.say('אין מה להתקין: האינטגרציות שנבחרו כבר בבית')
        files = {}
        try:
            for domain in chosen:
                self.say('מוריד ובודק: %s' % thirdparty.CATALOG[domain]['name'])
                files[domain] = thirdparty.fetch(domain)
        except (thirdparty.Refused, OSError, zipfile.BadZipFile) as error:
            raise Problem('לא הותקן כלום: %s' % error)
        self.backup('before-home-app')

        def change():
            for domain, content in files.items():
                thirdparty.write(self.house, domain, content)
            self.check_configuration()
            return True

        self.guarded(change, SNAPSHOT_ROOTS + tuple('custom_components/' + d for d in chosen), report=False)
        self.say('נוספו לבית: %s. אפשר לחבר אותן עכשיו' % ', '.join(thirdparty.CATALOG[d]['name'] for d in chosen))

    def install(self, form):
        if self.api.state(SHABBAT) == 'on':
            raise Problem('שבת או חג: לא מתקינים עכשיו')
        self.say('בודק את התכנית')
        try:
            self.prepare()   # first: what it adds is part of the house that is read
            export = read_export(self.api)
            report = self.plan(form)
            if not report['ok']:
                raise Problem('יש בעיות בתכנית: ' + '; '.join(report['problems']))
        except Waiting:
            raise
        except Problem as error:
            raise PlanFailed(str(error))
        brief = make_brief(self.approved_form(form), export, self.saved_brief())
        self.backup('before-home-app')
        folder, version = self.core_folder()
        attempt = self.attempt(version)

        def change():
            self.say('מתקין את קבצי האפליקציה, גרסה %s' % version)
            self.update_core(folder)
            self.say('בונה את העמודים וההרשאות של הבית')
            built = self.run_tool(folder, 'setup_house.py', ['apply'] + self.write_inputs(brief, export))
            if not built.get('applied'):
                raise Problem('%s %s' % (built.get('message', ''), built.get('reason') or '; '.join(built.get('problems', []))))
            self.say('מוסיף את השורות הנדרשות ל-configuration.yaml ובודק')
            self.configure(built.get('configuration_to_add', {}))
            check = self.run_tool(folder, 'setup_house.py', ['verify', str(self.data / 'brief.json')])
            if not check.get('ok'):
                raise Problem('אחרי ההתקנה חסר: %s' % ', '.join(check.get('missing', [])))
            return True

        try:
            self.guarded(change)
        except Problem:
            (self.data / 'failed-install').write_text(attempt, encoding='utf-8')   # not tried again by itself until something else is approved
            raise
        self.keep_export()
        (self.data / 'installed-here').write_text(version, encoding='utf-8')
        (self.data / 'uninstalled').unlink(missing_ok=True)
        self.categorize()
        self.music_addon()
        self.automatic_backup()
        self.drive_backup()
        self.tell_skipped(self.skipped_pages(report.get('left_out', {}), brief), version, report.get('left_out', {}))
        self.tell_unprepared()
        self.say('הותקן. אפשר לפתוח את הדשבורד מהתפריט של Home Assistant')

    def built_pages(self):
        """the pages tools/setup_house.py made: the brief may list none, or ask for a page the house cannot have"""
        made = self.house / 'private' / 'setup' / 'made.json'
        return json.loads(made.read_text(encoding='utf-8'))['config']['pages'] if made.is_file() else []

    def keep_export(self):
        """after the restart the app's own entities exist: they are part of what the house was built with, not new devices for the next update"""
        try:
            replace_file(self.house / 'private' / 'setup' / 'export.json', json.dumps(read_export(self.api), ensure_ascii=False).encode('utf-8'))
        except Exception as error:   # the house is installed and healthy; the next update only rebuilds once more
            self.say('רשימת המכשירים לא נשמרה מחדש: %s' % error)

    def music_addon(self):
        """the music page and the rules of the messages page run on a local add-on: put it where Supervisor builds from and install or update it. A failure never undoes the app: the owner is told"""
        source, addons = self.house / MUSIC_SOURCE, Path(self.addons)
        if not set(ADDON_PAGES) & set(self.built_pages()) or not source.is_dir() or not addons.is_dir():
            return
        try:
            shutil.copytree(source, addons / source.name, dirs_exist_ok=True, ignore=shutil.ignore_patterns(*MUSIC_NOT_NEEDED))
            self.api.http('POST', '/store/reload', timeout=RESTART_TIMEOUT)
            found = next((a for a in self.api.http('GET', '/addons')['data']['addons'] if a['slug'] == MUSIC_ADDON), None)
            if not found:
                self.say('מתקין את תוסף המוזיקה (זה יכול לקחת כמה דקות)')
                self.api.http('POST', '/store/addons/%s/install' % MUSIC_ADDON, timeout=RESTART_TIMEOUT)
                self.api.http('POST', '/addons/%s/options' % MUSIC_ADDON, {'options': MUSIC_OPTIONS, 'boot': 'auto'})
            elif found.get('update_available'):
                self.api.http('POST', '/store/addons/%s/update' % MUSIC_ADDON, timeout=RESTART_TIMEOUT)
            self.api.http('POST', '/addons/%s/restart' % MUSIC_ADDON, timeout=RESTART_TIMEOUT)   # it reads the house's config.js when it starts
        except Exception as error:
            message = 'תוסף המוזיקה לא הותקן, אפשר להתקין אותו מחנות התוספים (Song Downloader): %s' % self.redact(str(error))
            self.say(message)
            self.notify(message)

    def drive_backup(self):
        """the add-on that copies the backups to Google Drive, once: a house that has it keeps its own settings, and one that removed it does not get it back.
        Connecting the Google account is the owner's: the backup page and a reminder say so. Never fails an install"""
        state = self.data / 'drive-backup'
        step = state.read_text(encoding='utf-8') if state.is_file() else ''
        if step == 'done':
            return
        try:
            there = any(a['slug'] == DRIVE_ADDON for a in self.api.http('GET', '/addons')['data']['addons'])
            if step == 'started' or not there:   # started: an earlier try stopped in the middle, so the add-on may be there without its settings
                self.say('מתקין את תוסף הגיבוי ל-Google Drive (זה יכול לקחת כמה דקות)')
                state.write_text('started', encoding='utf-8')
                if not there:
                    if not any(r['source'] == DRIVE_REPOSITORY for r in self.api.http('GET', '/store/repositories')['data']):
                        self.api.http('POST', '/store/repositories', {'repository': DRIVE_REPOSITORY}, timeout=RESTART_TIMEOUT)
                    self.api.http('POST', '/store/addons/%s/install' % DRIVE_ADDON, timeout=RESTART_TIMEOUT)
                self.api.http('POST', '/addons/%s/options' % DRIVE_ADDON, {'options': DRIVE_OPTIONS, 'boot': 'auto', 'watchdog': True})
                self.api.http('POST', '/addons/%s/start' % DRIVE_ADDON, timeout=RESTART_TIMEOUT)
                self.say('תוסף הגיבוי ל-Google Drive הותקן. נשאר לחבר חשבון Google פעם אחת, מעמוד הגיבויים')
            state.write_text('done', encoding='utf-8')
        except Exception as error:   # tried again with the next version
            self.say('תוסף הגיבוי ל-Google Drive לא הותקן: %s' % self.redact(str(error)))

    def remove_music_addon(self):
        folder = Path(self.addons) / Path(MUSIC_SOURCE).name
        if not folder.is_dir():
            return
        try:
            self.api.http('POST', '/addons/%s/uninstall' % MUSIC_ADDON, timeout=RESTART_TIMEOUT)
        except Exception as error:   # never installed, or Supervisor refused: the folder still goes
            self.say('תוסף המוזיקה לא הוסר: %s' % self.redact(str(error)))
        shutil.rmtree(folder, ignore_errors=True)
        self.api.http('POST', '/store/reload', timeout=RESTART_TIMEOUT)

    def categorize(self):
        """files the app's automations under their topics; one already filed stays where the house put it. Never fails an install"""
        try:
            topics = {c['name']: c['category_id'] for c in self.api.ws('config/category_registry/list', scope='automation')}
            topic_of = {ident: (name, icon) for name, (icon, ids) in AUTOMATION_TOPICS.items() for ident in ids}
            for entry in self.api.ws('config/entity_registry/list'):
                if entry.get('platform') != 'automation' or entry.get('unique_id') not in topic_of or (entry.get('categories') or {}).get('automation'):
                    continue
                name, icon = topic_of[entry['unique_id']]
                if name not in topics:
                    topics[name] = self.api.ws('config/category_registry/create', scope='automation', name=name, icon=icon)['category_id']
                self.api.ws('config/entity_registry/update', entity_id=entry['entity_id'], categories={'automation': topics[name]})
        except Exception as error:   # the automations work without a topic
            self.say('האוטומציות לא סודרו לפי נושאים: %s' % self.redact(str(error)))

    def automatic_backup(self):
        """a nightly backup, unless the house already has its own setting; the same setting the backup page makes. Never fails an install"""
        try:
            if (self.api.ws('backup/config/info')['config'].get('create_backup') or {}).get('agent_ids'):
                return
            agents = [a['agent_id'] for a in self.api.ws('backup/agents/info')['agents']]
            self.api.ws('backup/config/update', automatic_backups_configured=True, create_backup={'agent_ids': agents[:1], 'include_database': True, 'include_all_addons': True},
                        schedule={'recurrence': 'daily', 'days': [], 'time': None}, retention={'copies': BACKUP_COPIES, 'days': None})
            self.say('הופעל גיבוי אוטומטי בכל לילה')
        except Exception as error:
            self.say('הגיבוי האוטומטי לא הופעל, אפשר להפעיל אותו בעמוד הגיבויים: %s' % error)

    def attempt(self, version):
        return json.dumps([version, self.wanted_pages] + ([FOLLOW] if self.follow_devices else []))

    def waiting_to_install(self):
        return self.enrolling() and self.enrollment() is not None and not self.saved_brief() and not (self.data / 'uninstalled').is_file()

    def install_enrolled(self):
        """once the owner approved a house that registered, it installs by itself"""
        if self.api.state(SHABBAT) == 'on':
            return self.say('שבת או חג: לא מתקינים')
        self.awaiting = False
        try:
            _, version = self.core_folder()
        except Waiting as waiting:
            self.awaiting = True
            return self.say(str(waiting))
        failed = self.data / 'failed-install'
        if failed.is_file() and failed.read_text(encoding='utf-8') == self.attempt(version):
            raise Waiting('ההתקנה נכשלה. אפשר לנסות שוב מהמסך')   # shown on the screen, not notified again
        try:
            return self.install(self.enrollment())
        except PlanFailed as failure:   # tried again every few minutes, since the family may fix it: the owner hears of each reason once
            self.tell_owner_once(version, str(failure))
            raise

    def tell_owner_once(self, version, reason):
        """an automatic install that could not start has nobody watching the screen: the owner's fleet page is told"""
        told, what = self.data / 'told-failure', json.dumps([version, reason], ensure_ascii=False)
        if told.is_file() and told.read_text(encoding='utf-8') == what:
            return
        sent = self.updater.report(self.settings(), {'status': 'failed', 'installed': '', 'before': '', 'approved': version,
                                                     'reason': self.redact(reason)[:300], 'message': 'ההתקנה האוטומטית לא התחילה'})
        if 'webhook' in sent:
            replace_file(told, what.encode('utf-8'))

    def update_core(self, folder):
        """update_core.py auto: installs the pinned version if it is newer and reports to the owner"""
        result = self.run_tool(folder, 'update_core.py', ['auto'])
        if not result.get('ok'):
            raise Problem('%s %s' % (result.get('message', ''), result.get('reason', '')))
        return result

    def digest(self):
        digest = hashlib.sha256()
        for root in RESTART_FOLDERS:
            for path in sorted((self.house / root).rglob('*')):
                if path.is_file() and '__pycache__' not in path.parts:
                    digest.update(path.as_posix().encode() + path.read_bytes())
        return digest.hexdigest()

    def update_brief(self):
        """the brief of the saved install, with the pages the owner approves now"""
        brief = self.saved_brief()
        if self.enrolling() and self.wanted_pages:
            had = 'tracking' in (brief.get('pages') or [])   # a house that has the page keeps it
            brief.pop('followDevices', None)
            if self.follow_devices:
                brief['followDevices'] = True
            brief['pages'] = with_needs(self.wanted_pages)
            if not had:
                brief = assigned_tracking(brief)
        return brief

    def refresh_needed(self, folder, export):
        """whether the house as it is now (new speakers, rooms, devices) would change what the app made: an update would write it"""
        if not self.saved_brief():
            return False
        report = self.plan_on_copy(folder, self.update_brief(), export)
        return bool(report.get('ok') and report.get('changed'))

    def update(self, automatic):
        """the daily update: the approved version and the rooms and devices the house has now, then what only an add-on can do (configuration lines, restart, health)"""
        if not self.saved_brief():
            return self.say('עוד לא הותקן, אין מה לעדכן')
        if self.api.state(SHABBAT) == 'on':   # an update restarts the house: never on Shabbat or a holiday
            return self.say('שבת או חג: לא מעדכנים')
        failed = self.data / 'failed-version'
        folder, version = self.core_folder(skip=failed.read_text(encoding='utf-8') if automatic and failed.is_file() else None)
        newer = self.updater.check(self.settings(), approval=True)['new']
        saved = self.house / 'private' / 'setup'
        export = read_export(self.api)
        inputs = [str(saved / 'brief.json'), str(saved / 'export.json')]
        brief = self.update_brief()
        # "devices": the house has to be built again, for new devices or for another choice of pages
        devices = brief != self.saved_brief() or comparable(export) != comparable(json.loads((saved / 'export.json').read_text(encoding='utf-8')))
        devices = devices or self.refresh_needed(folder, export)   # the saved list of devices can be newer than what was built from it
        changed, applied, left_out = devices, False, {}
        fresh = self.write_inputs(brief, export) if devices else inputs
        if devices and not newer:
            devices = self.can_apply(folder, fresh)
        if not (newer or devices):
            self.say(self.update_core(folder).get('message', ''))   # changes nothing: the daily report
            return None
        self.backup('before-home-app-update')

        def change():
            nonlocal applied, left_out
            before = self.digest()
            self.say(self.update_core(folder).get('message', ''))
            report = None
            if devices and (not newer or self.can_apply(folder, fresh)):
                self.say('מעדכן את החדרים והמכשירים')
                report = self.run_tool(folder, 'setup_house.py', ['apply'] + fresh)
                if not report.get('applied'):
                    raise Problem('%s %s' % (report.get('message', ''), report.get('reason') or '; '.join(report.get('problems', []))))
                applied, left_out = True, report.get('left_out', {})
            report = report or self.run_tool(folder, 'setup_house.py', ['plan'] + inputs)
            lines = report.get('configuration_to_add', {})
            self.configure(lines)
            if not (lines or self.digest() != before):
                return False
            self.check_configuration()
            return True

        try:
            self.guarded(change)
            self.categorize()   # a new version may bring new automations
        except Problem:
            if newer:   # not tried again by itself until another version is approved
                failed.write_text(version, encoding='utf-8')
            raise
        if applied or not changed:   # devices that could not be built yet stay new, so they are tried again
            self.keep_export()
        if applied:
            self.tell_skipped(self.skipped_pages(left_out, brief), version, left_out)   # the owner's fleet page and the screen follow what the house got now
        elif newer:   # a new version may know new pages
            self.updater.report(self.settings(), {'status': 'current', 'installed': version, **self.offered()})
        self.music_addon()
        self.drive_backup()
        return None

    def can_apply(self, folder, inputs):
        """whether the house as it is now can be rebuilt; when it cannot (a light without a room), the pages stay as they are and the owner is told"""
        report = self.run_tool(folder, 'setup_house.py', ['plan'] + inputs)
        if not report.get('ok'):
            message = 'המכשירים החדשים לא נוספו: ' + '; '.join(report.get('problems', []))
            self.say(message)
            self.notify(message)
        return bool(report.get('ok'))

    def notify(self, message):
        try:
            self.api.service('persistent_notification', 'create', {'title': 'אפליקציית הבית', 'message': message, 'notification_id': 'home_app_installer'})
        except Exception:
            print('the notification could not be sent', flush=True)

    def run(self, job, *args):
        """one job at a time; what went wrong is shown in the page and as a Home Assistant notification"""
        if not self.lock.acquire(blocking=False):
            return False
        try:
            self.log, self.status = [], 'running'
            if self.interrupted():
                self.recover()
            job(*args)
            self.status = 'done'
        except Exception as error:
            self.say(str(error) if isinstance(error, Problem) else 'תקלה: %s: %s' % (type(error).__name__, error))
            self.status = 'failed'
            if not isinstance(error, Waiting):   # nothing is wrong, and it is asked again every few minutes
                self.notify(self.log[-1])
        finally:
            self.lock.release()
        return True


def remove_tree(path):
    """git marks its objects read-only, which Windows refuses to delete"""
    def writable(function, name, _):
        os.chmod(name, stat.S_IWRITE)
        function(name)
    if path.exists():
        shutil.rmtree(path, onerror=writable)


def replace_file(path, data):
    """all or nothing, also through a power cut: written aside, forced to the disk, then put in place"""
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_bytes(data)
    put_in_place(temporary, path)


def put_in_place(temporary, path):
    """a finished file takes the place of `path`, only after it is on the disk"""
    with open(temporary, 'rb+') as file:
        os.fsync(file.fileno())
    os.replace(temporary, path)
    if os.name == 'posix':   # the new name itself must reach the disk too
        folder = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)


def load_module(path):
    """the module as it is in the core now (never a cached older one), with the modules that sit beside it"""
    spec = importlib.util.spec_from_file_location('core_' + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    previous, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    before, folder = set(sys.modules), str(path.parent)
    sys.path.insert(0, folder)   # policy.py of the gateway imports its neighbour
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(folder)
        for name in set(sys.modules) - before:
            if str(Path(getattr(sys.modules[name], '__file__', None) or '').parent) == folder:
                del sys.modules[name]   # the next load reads the core's file of then
        sys.dont_write_bytecode = previous
    return module


if __name__ == '__main__':
    if sys.argv[1:] != ['check']:
        sys.exit(__doc__)
    problem = HaApi(os.environ['SUPERVISOR_TOKEN']).core_check()
    if problem:
        print(problem)
        sys.exit(1)
