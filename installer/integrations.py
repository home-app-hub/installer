"""Sets up by itself the integrations the app stands on, through Home Assistant's own setup forms, before the house is read.
Every step stands alone: it has a time limit, a failure never stops the install or the steps after it, and it ends in a result that
says what happened and, when it did not work, what to do by hand. A step whose integration is there already does nothing, so running
again is safe and only completes what is missing."""

ENTRIES = '/core/api/config/config_entries/entry'
FLOWS = '/core/api/config/config_entries/flow'
STEP_TIMEOUT = 120   # seconds for one request; a form that hangs is given up, not waited for
MAX_FORMS = 4        # a setup that keeps asking needs a person

DONE, THERE, FAILED = 'done', 'there', 'failed'

# (domain, Hebrew name, the answers a person would type (None: ask the options of the install), how to do it by hand)
STEPS = [
    ('jewish_calendar', 'לוח שנה יהודי', {}, 'בהגדרות, מכשירים ושירותים, "הוספת אינטגרציה", מחפשים Jewish Calendar'),
    ('cast', 'רמקולים ו-Chromecast', {}, 'בהגדרות, מכשירים ושירותים, "הוספת אינטגרציה", מחפשים Google Cast'),
    ('met', 'מזג אוויר', {}, 'בהגדרות, מכשירים ושירותים, "הוספת אינטגרציה", מחפשים Met.no'),
]


def configured(api):
    """the domains that have a config entry"""
    return {entry['domain'] for entry in api.http('GET', ENTRIES, None, STEP_TIMEOUT)}


def defaults(form):
    """what the form proposes by itself, for the fields the step did not answer"""
    return {f['name']: f['default'] for f in form.get('data_schema') or [] if 'default' in f}


def run_flow(api, domain, answers):
    """None when the integration was added, else why not; a form that could not be finished is taken down"""
    step = api.http('POST', FLOWS, {'handler': domain}, STEP_TIMEOUT)
    for _ in range(MAX_FORMS):
        if step.get('type') == 'create_entry':
            return None
        if step.get('type') == 'abort':
            return step.get('reason') or 'abort'
        if step.get('type') != 'form' or step.get('errors'):
            break
        step = api.http('POST', '%s/%s' % (FLOWS, step['flow_id']), dict(defaults(step), **answers), STEP_TIMEOUT)
    if step.get('type') == 'create_entry':
        return None
    if step.get('flow_id'):
        api.http('DELETE', '%s/%s' % (FLOWS, step['flow_id']), None, STEP_TIMEOUT)
    return str(step.get('errors') or 'the setup asks for more than the installer knows')


def set_up(api, say, steps=STEPS):
    """[{domain, name, state, reason, by_hand}] of every step; never raises"""
    results = []
    for domain, name, answers, by_hand in steps:
        result = {'domain': domain, 'name': name, 'state': THERE, 'reason': '', 'by_hand': by_hand}
        try:
            if domain not in configured(api):
                say('מגדיר: %s' % name)
                reason = run_flow(api, domain, answers)
                result.update(state=FAILED if reason else DONE, reason=reason or '')
        except Exception as error:   # one step must never take the install down
            result.update(state=FAILED, reason=str(error)[:200])
        if result['state'] == FAILED:
            say('%s לא הוגדר (%s). להשלמה ביד: %s' % (name, result['reason'], by_hand))
        results.append(result)
    return results
