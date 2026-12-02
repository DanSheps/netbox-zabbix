"""
Re-evaluate rules when the objects they apply to change.

Changes are collected per transaction and evaluated by a single ApplyZabbixRules job once the transaction commits.
"""
import threading
from functools import lru_cache

from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_delete
from django.dispatch import receiver

from netbox_zabbix.jobs.common import is_pulling
from netbox_zabbix.models import ZabbixHost, ZabbixRule, ZabbixServer
from netbox_zabbix.models.zabbix.rules import get_rule_models

__all__ = (
    'handle_host_saved',
    'handle_object_changed',
    'handle_object_tags_changed',
    'handle_rule_deleted',
    'handle_rule_saved',
    'queue_object',
)

_local = threading.local()


@lru_cache(maxsize=None)
def _rule_models():
    return tuple(get_rule_models())


@lru_cache(maxsize=None)
def _relevant_type_ids(model):
    """
    Return the content type IDs of the rules which must be re-evaluated when an object of `model` changes: rules for
    the model itself and for objects leading to it (e.g. interface rules for a device).
    """
    from netbox_zabbix.jobs.rules import get_child_lookups

    models = {model} | {rule_model for rule_model, _ in get_child_lookups(model, _rule_models())}
    return tuple(ContentType.objects.get_for_model(m).pk for m in models)


def _has_rules(model):
    return ZabbixRule.objects.filter(enabled=True, object_type_id__in=_relevant_type_ids(model)).exists()


class _Batch:

    def __init__(self):
        self.objects = set()

    def flush(self):
        if getattr(_local, 'batch', None) is self:
            _local.batch = None
        if self.objects:
            _enqueue(self.objects)


def _enqueue(objects):
    from netbox_zabbix.jobs.rules import ApplyZabbixRules

    ApplyZabbixRules.enqueue(objects=[list(key) for key in sorted(objects)])


def _is_registered(connection, batch):
    return any(entry[1] == batch.flush for entry in connection.run_on_commit)


def queue_object(content_type_id, object_id):
    """
    Queue an object for rule evaluation once the current transaction commits (or immediately outside one).
    """
    key = (content_type_id, object_id)
    connection = transaction.get_connection()
    if not connection.in_atomic_block:
        _enqueue({key})
        return

    batch = getattr(_local, 'batch', None)
    # A rolled back transaction discards its on-commit callbacks, and with them the batch
    if batch is not None and _is_registered(connection, batch):
        batch.objects.add(key)
        return
    batch = _Batch()
    batch.objects.add(key)
    _local.batch = batch
    transaction.on_commit(batch.flush)


def _queue_instance(instance):
    if is_pulling() or instance.pk is None:
        return
    model = type(instance)
    if not _has_rules(model):
        return
    queue_object(ContentType.objects.get_for_model(model).pk, instance.pk)


def handle_object_changed(sender, instance, **kwargs):
    if kwargs.get('raw'):
        return
    _queue_instance(instance)


def handle_object_tags_changed(sender, instance, action, **kwargs):
    if action not in ('post_add', 'post_remove', 'post_clear'):
        return
    if not isinstance(instance, _rule_models()):
        return
    _queue_instance(instance)


for _model in _rule_models():
    post_save.connect(handle_object_changed, sender=_model, dispatch_uid=f'netbox_zabbix_rules_save_{_model._meta.label_lower}')
    post_delete.connect(handle_object_changed, sender=_model, dispatch_uid=f'netbox_zabbix_rules_delete_{_model._meta.label_lower}')
m2m_changed.connect(handle_object_tags_changed, dispatch_uid='netbox_zabbix_rules_m2m')


@receiver(post_save, sender=ZabbixHost)
def handle_host_saved(sender, instance, created, **kwargs):
    # Apply rules to new hosts right away
    if not created or is_pulling() or kwargs.get('raw') or instance.assigned_object_type_id is None:
        return
    model = instance.assigned_object_type.model_class()
    if model is None or not _has_rules(model):
        return
    queue_object(instance.assigned_object_type_id, instance.assigned_object_id)


@receiver(post_save, sender=ZabbixRule)
def handle_rule_saved(sender, instance, **kwargs):
    if kwargs.get('raw'):
        return
    from netbox_zabbix.jobs.rules import ApplyZabbixRules

    transaction.on_commit(lambda: ApplyZabbixRules.enqueue(instance=instance))


@receiver(pre_delete, sender=ZabbixRule)
def handle_rule_deleted(sender, instance, origin=None, **kwargs):
    # When the rule is removed along with its Zabbix server, there is nothing to clean up in Zabbix
    if isinstance(origin, ZabbixServer) or getattr(origin, 'model', None) is ZabbixServer:
        return
    from netbox_zabbix.jobs.rules import ApplyZabbixRulesMixin
    from netbox_zabbix.jobs.sync_push import ManualPushZabbixHosts

    engine = ApplyZabbixRulesMixin()
    affected = set()
    for match in engine.get_rule_matches(rule=instance):
        affected |= engine.retire_match(match)
    if affected:
        transaction.on_commit(ManualPushZabbixHosts.enqueue)
