#!/usr/bin/env python3
"""The page of the installer, reachable only through Home Assistant ingress and only by an administrator. Also runs the daily update."""
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import rooms
import tuya_ir
from installer import DATA_DIR, HaApi, Installer, is_admin

PORT = 8099
INGRESS_ADDRESS = '172.30.32.2'   # the Supervisor's ingress gateway, the only caller allowed
# a request of the devices and rooms part of the screen -> what it does (installer, form)
SETUP_STEPS = {
    '/api/connect/start': lambda i, f: i.connector.start(f.get('domain')),
    '/api/connect/step': lambda i, f: i.connector.answer(f.get('flow_id'), f.get('values'), f.get('choice')),
    '/api/connect/open': lambda i, f: i.connector.read(f.get('flow_id')),
    '/api/connect/all': lambda i, f: {'results': i.connector.answer_all(f.get('domain'), f.get('values'))},
    '/api/connect/tuya': lambda i, f: {'results': tuya_ir.add_all(i.api, str(f.get('access_id', '')).strip(), str(f.get('access_secret', '')).strip(), f.get('country'))},
    '/api/rooms': lambda i, f: rooms.apply(i.api, f.get('create'), f.get('assign')),
}
BUSY_WAIT = 120   # reading the core waits for another reading of it, never for an install
PAGE = Path(__file__).resolve().parent / 'ui.html'
MAX_BODY = 100_000


class Busy(Exception):
    pass


def alone(installer, work):
    """overview and plan check the core out: never while a job or another reading does"""
    if installer.status == 'running' or not installer.lock.acquire(timeout=BUSY_WAIT):
        raise Busy('פעולה אחרת רצה עכשיו')
    try:
        return work()
    finally:
        installer.lock.release()


def make_handler(installer, allowed=INGRESS_ADDRESS):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass   # nothing of a request goes to the log

        def send(self, code, body, kind='application/json'):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', kind + '; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(data)

        def admin(self):
            user = self.headers.get('X-Remote-User-Id')   # set by the Supervisor from the Home Assistant session
            try:
                if self.client_address[0] == allowed and user and is_admin(installer.api, user):
                    return True
            except Exception:   # Home Assistant is restarting: not a refusal, the screen asks again
                self.send(503, {'error': 'Home Assistant עוד לא זמין, נסה שוב בעוד רגע'})
                return False
            self.send(403, {'error': 'רק מנהל, דרך Home Assistant'})
            return False

        def do_GET(self):
            if not self.admin():
                return
            path = self.path.split('?')[0]
            try:
                if path == '/':
                    self.send(200, PAGE.read_bytes(), 'text/html')
                elif path == '/api/state':
                    self.send(200, alone(installer, installer.overview))
                elif path == '/api/setup':
                    self.send(200, installer.setup_overview())
                elif path == '/api/progress':
                    self.send(200, {'status': installer.status, 'log': installer.log})
                else:
                    self.send(404, {'error': 'אין'})
            except Busy as busy:
                self.send(409, {'error': str(busy)})
            except Exception as error:
                self.send(500, {'error': installer.redact(str(error))})

        def do_POST(self):
            if not self.admin():
                return
            size = int(self.headers.get('Content-Length') or 0)
            if self.headers.get('Content-Type') != 'application/json' or not 0 < size <= MAX_BODY:
                return self.send(400, {'error': 'בקשה לא תקינה'})
            try:
                form = json.loads(self.rfile.read(size))
                if self.path == '/api/plan':
                    return self.send(200, alone(installer, lambda: installer.plan(form)))
                if self.path == '/api/register':
                    return self.send(200, installer.register(form))
                if self.path in SETUP_STEPS:
                    return self.send(200, installer.setup_step(lambda: SETUP_STEPS[self.path](installer, form)))
                jobs = {'/api/install': (installer.install, (form,)), '/api/update': (installer.update, (False,)), '/api/extras': (installer.install_extras, (form.get('domains'),)),
                        '/api/uninstall': (installer.uninstall, (form.get('confirm'), form.get('reinstall')))}
                if self.path not in jobs:
                    return self.send(404, {'error': 'אין'})
                if installer.status == 'running' or not installer.lock.acquire(timeout=BUSY_WAIT):   # a reading of the core is waited out
                    return self.send(409, {'error': 'פעולה אחרת רצה עכשיו'})
                installer.lock.release()
                installer.status, installer.log = 'running', []
                job, args = jobs[self.path]
                threading.Thread(target=installer.run, args=(job, *args), daemon=True).start()
                return self.send(200, {'started': True})
            except Busy as busy:
                return self.send(409, {'error': str(busy)})
            except Exception as error:
                return self.send(500, {'error': installer.redact(str(error))})

    return Handler


def due(options, now, last_day):
    return bool(options.get('auto_update', True)) and now.tm_hour == int(options.get('update_hour', 4)) and now.tm_yday != last_day


def schedule(installer):
    last_day = None
    while True:
        try:
            now = time.localtime()
            if installer.interrupted():
                installer.run(lambda: None)   # run() recovers first
            if installer.waiting_to_install():   # looks for the owner's approval every round, not once a day
                installer.run(installer.install_enrolled)
            if due(installer.options, now, last_day) and installer.run(installer.update, True):
                last_day = now.tm_yday
        except Exception as error:   # a file that cannot be read must not end the updates
            print(installer.redact('%s: %s' % (type(error).__name__, error)), flush=True)
        installer.wake.wait(installer.pause())
        installer.wake.clear()


def main():
    options = json.loads((Path(DATA_DIR) / 'options.json').read_text(encoding='utf-8'))
    installer = Installer(HaApi(os.environ['SUPERVISOR_TOKEN']), options)
    installer.deploy_key()   # made on the first start
    threading.Thread(target=schedule, args=(installer,), daemon=True).start()
    ThreadingHTTPServer(('0.0.0.0', PORT), make_handler(installer)).serve_forever()


if __name__ == '__main__':
    main()
