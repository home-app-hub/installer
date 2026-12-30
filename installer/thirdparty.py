"""The integrations of other people that a house may need for its devices, put in custom_components from one exact commit each.
Such an integration runs inside Home Assistant with all its rights, so nothing of it is taken on trust: the archive is read from GitHub at a pinned commit,
only custom_components/<domain> is taken from it, and it is written only when the checksum of its files is the pinned one (thirdparty-pins.txt). Raising a version is a change
of the version here and of the commit and checksum there, reviewed like any code. A copy the house put there by itself (HACS, by hand) is never touched."""
import hashlib
import io
import json
import shutil
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

ARCHIVE = 'https://codeload.github.com/%s/zip/%s'
MARKER = '.home-app-pin.json'   # inside the folder: says that the installer put it there, and which files
MAX_ARCHIVE = 150 * 1024 * 1024
MAX_FILES_SIZE = 100 * 1024 * 1024
MAX_FILES = 2000
TIMEOUT = 600


def catalog():
    pins = {}
    for line in (Path(__file__).resolve().parent / 'thirdparty-pins.txt').read_text(encoding='utf-8').splitlines():
        if line and not line.startswith('#'):
            domain, commit, sha256 = line.split()
            pins[domain] = {'commit': commit, 'sha256': sha256}
    return {domain: dict(entry, **pins[domain]) for domain, entry in SOURCES.items()}


SOURCES = {
    'tuya_smart_ir_ac': {'name': 'מזגנים בשלט אינפרה-אדום (Tuya)', 'repo': 'EnzoD86/tuya-smart-ir-ac', 'version': '2026.12.0'},
    'dreame_vacuum': {'name': 'שואב רובוטי Dreame', 'repo': 'Tasshack/dreame-vacuum', 'version': 'v2.0.5'},
    'tadiran': {'name': 'מזגני תדיראן', 'repo': 'rluvaton/ha-my-tadiran', 'version': '0.1.4'},
}
CATALOG = catalog()


class Refused(Exception):
    """nothing was written; the message is for the owner"""


def folder_of(house, domain):
    return Path(house) / 'custom_components' / domain


def tree_digest(files):
    """one number for a set of files, whatever order or archive they came in"""
    lines = ''.join('%s %s\n' % (name, hashlib.sha256(files[name]).hexdigest()) for name in sorted(files))
    return hashlib.sha256(lines.encode('utf-8')).hexdigest()


def state_of(house, domain):
    """'absent', 'pinned' (ours, current), 'outdated' (ours, another pin) or 'own' (the house put it there)"""
    folder = folder_of(house, domain)
    if not folder.is_dir():
        return 'absent'
    try:
        marker = json.loads((folder / MARKER).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return 'own'
    return 'pinned' if marker.get('sha256') == CATALOG[domain]['sha256'] else 'outdated'


def listing(house):
    return [{'domain': d, 'name': e['name'], 'version': e['version'], 'state': state_of(house, d)} for d, e in CATALOG.items()]


def download(url):
    request = urllib.request.Request(url, headers={'User-Agent': 'home-app-core-update'})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
        data = answer.read(MAX_ARCHIVE + 1)
    if len(data) > MAX_ARCHIVE:
        raise Refused('הקובץ להורדה גדול מהצפוי')
    return data


def component_files(archive, domain):
    """{path inside the integration: bytes} of <top folder>/custom_components/<domain>/ and nothing else"""
    files, total = {}, 0
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        for item in bundle.infolist():
            path = PurePosixPath(item.filename)
            if item.is_dir() or path.parts[1:3] != ('custom_components', domain) or len(path.parts) < 4:
                continue
            inside = path.parts[3:]
            if '..' in inside or any('\\' in part or ':' in part for part in inside) or inside == (MARKER,):
                raise Refused('שם קובץ לא תקין בתוך האינטגרציה')
            total += item.file_size
            if total > MAX_FILES_SIZE or len(files) >= MAX_FILES:
                raise Refused('האינטגרציה גדולה מהצפוי')
            files['/'.join(inside)] = bundle.read(item)
    return files


def fetch(domain, get=download):
    """the files of the pinned version, only when they are exactly the reviewed ones"""
    entry = CATALOG[domain]
    files = component_files(get(ARCHIVE % (entry['repo'], entry['commit'])), domain)
    if tree_digest(files) != entry['sha256']:
        raise Refused('%s: הקבצים שהגיעו שונים ממה שנבדק, לא מתקינים' % entry['name'])
    return files


def write(house, domain, files):
    """the folder of the integration becomes exactly these files and the marker"""
    folder = folder_of(house, domain)
    shutil.rmtree(folder, ignore_errors=True)
    for name, data in files.items():
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    entry = CATALOG[domain]
    (folder / MARKER).write_text(json.dumps({k: entry[k] for k in ('repo', 'commit', 'version', 'sha256')}), encoding='utf-8')
