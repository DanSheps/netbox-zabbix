import contextlib
import contextvars
import uuid

from zabbix_utils import ZabbixAPI

from core.choices import ObjectChangeActionChoices
from netbox.context import current_request
from netbox.context_managers import event_tracking
from utilities.request import NetBoxFakeRequest

__all__ = (
    'defer_deletion',
    'deferred_deletions',
    'get_request_user',
    'get_zabbix_api',
    'has_changes',
    'is_pulling',
    'job_event_tracking',
    'pop_deferred_deletions',
    'pulling',
)


_pulling = contextvars.ContextVar('netbox_zabbix_pulling', default=False)
_deferred_deletions = contextvars.ContextVar('netbox_zabbix_deferred_deletions', default=None)


@contextlib.contextmanager
def pulling():
    """
    Mark changes made within this block as originating from Zabbix, so they are not pushed back to Zabbix.
    """
    token = _pulling.set(True)
    try:
        yield
    finally:
        _pulling.reset(token)


def is_pulling():
    return _pulling.get()


def get_request_user():
    """
    Return the authenticated user of the current request (a web/API request, or the request a job runs under), so
    that jobs queued on their behalf record their changes against that user. Returns None outside a request.
    """
    user = getattr(current_request.get(), 'user', None)
    if user is None or not getattr(user, 'is_authenticated', False):
        return None
    return user


@contextlib.contextmanager
def deferred_deletions():
    """
    Collect deletions of Zabbix objects made within this block rather than queuing a job for each, so that a job can
    apply them itself (see PushZabbixHostsMixin.push_hosts) before pulling from Zabbix again. Deletions which have not
    been applied by the end of the block are queued as usual.
    """
    token = _deferred_deletions.set([])
    try:
        yield
    finally:
        pending = _deferred_deletions.get()
        _deferred_deletions.reset(token)
        if pending:
            from netbox_zabbix.jobs.sync_push import DeleteZabbixObject

            user = get_request_user()
            for server_id, api_name, zid in pending:
                DeleteZabbixObject.enqueue(user=user, server_id=server_id, api_name=api_name, zid=zid)


def defer_deletion(server_id, api_name, zid):
    """
    Record a deletion within a deferred_deletions() block. Returns False if no such block is active.
    """
    pending = _deferred_deletions.get()
    if pending is None:
        return False
    pending.append((server_id, api_name, zid))
    return True


def pop_deferred_deletions():
    pending = _deferred_deletions.get()
    if not pending:
        return []
    items = list(pending)
    pending.clear()
    return items


def has_changes(instance):
    """
    True if the instance is unsaved or differs from its pre-change snapshot.
    """
    if not getattr(instance, 'pk', None):
        return True
    return instance.to_objectchange(ObjectChangeActionChoices.ACTION_UPDATE).has_changes


def get_zabbix_api(server):
    return ZabbixAPI(
        url=server.api_url,
        token=server.api_token,
        validate_certs=server.validate_certificates,
    )


def job_event_tracking(job):
    """
    Enable change logging and event processing for a background job. NetBox core requires a user to record changes;
    jobs without a user (e.g. system jobs) fall back to the plugin's own change logging handler.
    """
    user = getattr(job, 'user', None)
    if user is None:
        return event_tracking(request=None)
    return event_tracking(
        NetBoxFakeRequest(
            {'id': getattr(job, 'job_id', None) or uuid.uuid4(), 'user': user, 'META': {}, 'GET': {}, 'POST': {}}
        )
    )
