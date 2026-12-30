"""Connects the devices of a house from the installer's screen, by walking Home Assistant's own setup forms: what the integration asks is what the person sees,
with Home Assistant's own Hebrew texts. What the person types (passwords, keys, SMS codes) goes straight to Home Assistant: it is never written or logged here."""
import json
import re
from pathlib import Path

FLOWS = '/core/api/config/config_entries/flow'
TIMEOUT = 180   # pairing waits for a person in front of a television
SECRET_NAME = re.compile(r'pass|secret|token|key|otp|pin|code', re.I)


def kinds_file():
    """the app's one list of the kinds of devices (www/app-device-kinds.js): beside this file in the published add-on, in www/ of a checkout"""
    here = Path(__file__).resolve()
    beside = here.with_name('app-device-kinds.js')
    return beside if beside.is_file() else here.parent.parent / 'www' / 'app-device-kinds.js'


def offered():
    """domain -> (Hebrew name, what the person needs before starting, proposals for fields; the person can change them), of the kinds the installer offers"""
    text = kinds_file().read_text(encoding='utf-8')
    kinds = json.loads(text[text.index('{'):text.rindex('}') + 1])['kinds']
    return {k['domain']: (k['name'], k.get('needs', ''), k.get('propose', {})) for k in kinds if k.get('installer')}


DOMAINS = offered()


class Refused(Exception):
    """a request that must not reach Home Assistant; the message is for the owner"""


def plain(value):
    """the names Home Assistant puts in a text, filled in"""
    return str(value or '')


def texts(api, domain):
    """the Hebrew texts of the integration's forms (Home Assistant gives English where there is none)"""
    try:
        return api.ws('frontend/get_translations', language='he', category='config', integration=[domain]).get('resources', {})
    except Exception:   # the form still works with the field names
        return {}


def filled(text, placeholders):
    for key, value in (placeholders or {}).items():
        text = text.replace('{%s}' % key, plain(value))
    return text


def options_of(item, selector):
    """[[value, label]] of a choice field, None for any other"""
    found = item.get('options') or (selector.get('select') or {}).get('options')
    if found is None:
        return None
    if isinstance(found, dict):
        return [[k, v] for k, v in found.items()]
    return [[o['value'], o.get('label', o['value'])] if isinstance(o, dict) else list(o) if isinstance(o, (list, tuple)) else [o, o] for o in found]


def field_of(item):
    """one entry of data_schema, whichever of the two ways Home Assistant describes it"""
    selector = item.get('selector') or {}
    name = item['name']
    options = options_of(item, selector)
    if options is not None:
        kind = 'multi' if item.get('type') == 'multi_select' or (selector.get('select') or {}).get('multiple') else 'select'
    elif item.get('type') == 'boolean' or 'boolean' in selector:
        kind = 'boolean'
    elif item.get('type') in ('integer', 'float') or 'number' in selector:
        kind = 'float' if item.get('type') == 'float' else 'integer'
    else:
        kind = 'text'
    secret = kind == 'text' and ((selector.get('text') or {}).get('type') == 'password' or bool(SECRET_NAME.search(name)))
    default = item.get('default', (item.get('description') or {}).get('suggested_value'))
    return {'name': name, 'kind': kind, 'options': options, 'secret': secret, 'required': bool(item.get('required')), 'default': None if secret else default}


def schema_defaults(schema):
    """what the form proposes by itself; a group of fields is sent whole, with its own proposals"""
    values = {}
    for item in schema or []:
        if item.get('type') == 'expandable':
            values[item['name']] = schema_defaults(item.get('schema'))
        elif 'default' in item:
            values[item['name']] = item['default']
        elif (item.get('description') or {}).get('suggested_value') is not None:
            values[item['name']] = item['description']['suggested_value']
    return values


def converted(field, value):
    if field['kind'] in ('integer', 'float'):
        try:
            return (int if field['kind'] == 'integer' else float)(value)
        except (TypeError, ValueError):
            raise Refused('בשדה %s צריך מספר' % field['name'])
    if field['kind'] == 'boolean':
        return bool(value)
    if field['kind'] == 'multi':
        return value if isinstance(value, list) else [value]
    return str(value).strip() if not field['secret'] else str(value)


def body_of(step, values):
    """what is sent for a form: the form's own proposals, and over them only fields the form has"""
    body = schema_defaults(step.get('data_schema'))
    for item in step.get('data_schema') or []:
        if item.get('type') != 'expandable':
            value = values.get(item['name'])
            if value not in (None, ''):
                body[item['name']] = converted(field_of(item), value)
    return body


def shown(api, domain, step, proposals=None, cache=None):
    """a step of a flow as the screen draws it"""
    words = cache if cache is not None else texts(api, domain)
    stem = 'component.%s.config.' % domain
    step_id, holders = step.get('step_id', ''), step.get('description_placeholders')

    def word(key, fallback=''):
        return filled(words.get(stem + key, fallback), holders)

    name = DOMAINS[domain][0]
    result = {'flow_id': step.get('flow_id'), 'domain': domain, 'name': name, 'kind': step.get('type'), 'title': word('step.%s.title' % step_id, name),
              'text': word('step.%s.description' % step_id), 'fields': [], 'choices': [], 'errors': []}
    if step.get('type') == 'abort':
        result['text'] = word('abort.%s' % step.get('reason'), step.get('reason') or '')
    result['errors'] = [word('error.%s' % e, e) for e in (step.get('errors') or {}).values()]
    for item in step.get('data_schema') or []:
        if item.get('type') == 'expandable':
            continue
        field = field_of(item)
        field['label'] = word('step.%s.data.%s' % (step_id, field['name']), field['name'])
        if not field['secret'] and field['default'] in (None, '') and proposals:
            field['default'] = proposals.get(field['name'])
        result['fields'].append(field)
    result['choices'] = [[o, word('step.%s.menu_options.%s' % (step_id, o), o)] for o in step.get('menu_options') or []]
    return result


class Connect:
    def __init__(self, api):
        self.api = api
        self.started = {}   # flow id -> domain, of the flows this screen opened

    def discovered(self):
        """what Home Assistant found on the network by itself and waits for a person"""
        found = []
        for flow in self.api.ws('config_entries/flow/progress'):
            domain = flow.get('handler')
            if domain in DOMAINS:
                holders = (flow.get('context') or {}).get('title_placeholders') or {}
                found.append({'flow_id': flow['flow_id'], 'domain': domain, 'name': DOMAINS[domain][0], 'device': plain(holders.get('name') or holders.get('host'))})
        return found

    def domain_of(self, flow_id):
        """only a flow of an allowed integration, opened here or discovered, can be read or answered"""
        domain = self.started.get(flow_id) or next((f['domain'] for f in self.discovered() if f['flow_id'] == flow_id), None)
        if not domain:
            raise Refused('ההגדרה הזאת כבר לא פתוחה, להתחיל אותה מחדש')
        return domain

    def show(self, domain, step):
        if step.get('type') == 'form' or step.get('type') == 'menu':
            self.started[step['flow_id']] = domain
        return shown(self.api, domain, step, DOMAINS[domain][2])

    def start(self, domain):
        if domain not in DOMAINS:
            raise Refused('אי אפשר להגדיר את זה מהמסך הזה')
        return self.show(domain, self.api.http('POST', FLOWS, {'handler': domain}, TIMEOUT))

    def read(self, flow_id):
        domain = self.domain_of(flow_id)
        return self.show(domain, self.api.http('GET', '%s/%s' % (FLOWS, flow_id), None, TIMEOUT))

    def answer(self, flow_id, values=None, choice=None):
        domain = self.domain_of(flow_id)
        path = '%s/%s' % (FLOWS, flow_id)
        step = self.api.http('GET', path, None, TIMEOUT)
        body = {'next_step_id': choice} if step.get('type') == 'menu' else body_of(step, values or {})
        try:
            return self.show(domain, self.api.http('POST', path, body, TIMEOUT))
        except Exception as error:   # Home Assistant may quote what it was sent
            raise Refused(without(str(error), values))

    def answer_all(self, domain, values):
        """the same answers to everything of one kind that was discovered (one password for all the cameras): [{device, done, text}]"""
        results = []
        for found in (f for f in self.discovered() if f['domain'] == domain):
            try:
                step = self.answer(found['flow_id'], values)
                if step['kind'] == 'form' and not step['errors']:   # a confirmation step and then the password
                    step = self.answer(found['flow_id'], values)
                done = step['kind'] == 'create_entry'
                results.append({'device': found['device'], 'done': done, 'text': '' if done else ' '.join(step['errors']) or step['text'] or step['title']})
            except Exception as error:   # one device never stops the others
                results.append({'device': found['device'], 'done': False, 'text': without(str(error), values)})
        return results


def without(text, values):
    """the text with no value a person typed"""
    for value in (values or {}).values():
        if isinstance(value, str) and len(value) > 2:
            text = text.replace(value, '***')
    return text[:400]
