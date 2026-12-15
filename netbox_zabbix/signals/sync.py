"""
Propagate deletions of hosts, host interfaces and host macros in NetBox to Zabbix. Of discovered hosts, which are
managed by Zabbix low-level discovery, only deletions of macros are propagated.
"""
from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from netbox_zabbix.jobs.common import defer_deletion, get_request_user, is_pulling
from netbox_zabbix.models import ZabbixHost, ZabbixHostInterface, ZabbixHostMacro, ZabbixServer

__all__ = (
    'handle_host_deleted',
    'handle_interface_deleted',
    'handle_macro_deleted',
)


def _enqueue_delete(server_id, api_name, zid, user=None):
    if defer_deletion(server_id, api_name, zid):
        return
    from netbox_zabbix.jobs.sync_push import DeleteZabbixObject

    DeleteZabbixObject.enqueue(user=user, server_id=server_id, api_name=api_name, zid=zid)


def _enqueue_host_child_delete(host_id, api_name, zid, discovered=False):
    """
    Queue the deletion of an interface or macro from Zabbix. `discovered` permits deletions from discovered hosts.
    """
    user = get_request_user()

    def enqueue():
        # Skip when the object was removed along with its host; deleting the host removes its interfaces and macros
        host = ZabbixHost.objects.filter(pk=host_id, server__enabled=True).first()
        if host is not None and host.zid is not None and (discovered or not host.discovered):
            _enqueue_delete(host.server_id, api_name, zid, user)

    transaction.on_commit(enqueue)


@receiver(post_delete, sender=ZabbixHost)
def handle_host_deleted(sender, instance, **kwargs):
    # Discovered hosts are managed by Zabbix low-level discovery and are never pushed
    if is_pulling() or instance.zid is None or instance.discovered:
        return
    server_id, zid = instance.server_id, instance.zid
    user = get_request_user()

    def enqueue():
        # Skip when the host was removed because its Zabbix server was deleted
        if ZabbixServer.objects.filter(pk=server_id, enabled=True).exists():
            _enqueue_delete(server_id, 'host', zid, user)

    transaction.on_commit(enqueue)


@receiver(post_delete, sender=ZabbixHostInterface)
def handle_interface_deleted(sender, instance, **kwargs):
    if is_pulling() or instance.zid is None:
        return
    _enqueue_host_child_delete(instance.host_id, 'hostinterface', instance.zid)


@receiver(post_delete, sender=ZabbixHostMacro)
def handle_macro_deleted(sender, instance, **kwargs):
    if is_pulling() or instance.zid is None:
        return
    # Zabbix permits removing the macros of discovered hosts
    _enqueue_host_child_delete(instance.host_id, 'usermacro', instance.zid, discovered=True)
