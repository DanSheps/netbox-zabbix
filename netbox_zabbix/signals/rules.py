"""
Re-evaluate rules, host rules and interface rules when the objects they apply to change.

Jobs are queued directly from the signal handlers on behalf of the requesting user. Job.enqueue() records the job
within the caller's transaction and only hands it to the task queue once that transaction commits, so a rolled back
change queues nothing. Changes made within one transaction are collected into a single ApplyZabbixRules job, which
applies host and interface rules to the objects before rules.
"""
import threading
from functools import lru_cache

from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_delete
from django.dispatch import receiver

from netbox_zabbix.jobs.common import get_request_user, is_pulling
from netbox_zabbix.models import ZabbixHost, ZabbixHostRule, ZabbixInterfaceRule, ZabbixRule, ZabbixServer
from netbox_zabbix.models.zabbix.automation import HOST_RULE_OBJECT_MODELS
from netbox_zabbix.models.zabbix.rules import get_rule_models

__all__ = (
    'handle_host_rule_deleted',
    'handle_host_rule_saved',
    'handle_host_saved',
    'handle_interface_rule_deleted',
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


def _has_host_rules(model):
    """
    Return whether host or interface rules must be re-evaluated when an object of `model` changes.
    """
    if model._meta.label_lower not in HOST_RULE_OBJECT_MODELS:
        return False
    type_id = ContentType.objects.get_for_model(model).pk
    return (
        ZabbixHostRule.objects.filter(enabled=True, server__enabled=True, object_type_id=type_id).exists()
        or ZabbixInterfaceRule.objects.filter(enabled=True, object_type_id=type_id).exists()
    )


def _has_rules(model):
    return (
        ZabbixRule.objects.filter(enabled=True, object_type_id__in=_relevant_type_ids(model)).exists()
        or _has_host_rules(model)
    )


class _Batch:
    """
    A pending ApplyZabbixRules job, whose `objects` argument is extended in place until the job is handed to the task
    queue when the transaction commits.
    """

    def __init__(self, job, objects):
        self.job = job
        self.objects = objects
        self.keys = {tuple(obj) for obj in objects}

    def add(self, key):
        if key not in self.keys:
            self.keys.add(key)
            self.objects.append(list(key))


def _enqueue(keys):
    from netbox_zabbix.jobs.rules import ApplyZabbixRules

    objects = [list(key) for key in sorted(keys)]
    return _Batch(ApplyZabbixRules.enqueue(user=get_request_user(), objects=objects), objects)


def _is_pending(connection, batch):
    # A commit runs (and a rollback discards) the job's on-commit callback; either ends the batch
    return any(getattr(entry[1], 'keywords', {}).get('job') is batch.job for entry in connection.run_on_commit)


def queue_object(content_type_id, object_id):
    """
    Queue an object for rule evaluation. Within a transaction, objects are added to the job already queued by that
    transaction, if any.
    """
    key = (content_type_id, object_id)
    connection = transaction.get_connection()
    if not connection.in_atomic_block:
        _enqueue({key})
        return

    batch = getattr(_local, 'batch', None)
    if batch is not None and _is_pending(connection, batch):
        batch.add(key)
        return
    _local.batch = _enqueue({key})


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
    # Apply rules to new hosts right away. The jobs creating hosts from host rules apply rules to them themselves, and
    # only rules matching discovered hosts apply to discovered hosts (host and interface rules never do).
    if not created or is_pulling() or kwargs.get('raw') or instance.assigned_object_type_id is None:
        return
    # Hosts created by host rules have their rules applied by the job creating them
    if getattr(instance, '_from_host_rule', False):
        return
    model = instance.assigned_object_type.model_class()
    if model is None:
        return
    if instance.discovered:
        if not ZabbixRule.objects.filter(
            enabled=True, match_discovered=True, object_type_id__in=_relevant_type_ids(model)
        ).exists():
            return
    elif not _has_rules(model):
        return
    queue_object(instance.assigned_object_type_id, instance.assigned_object_id)


@receiver(post_save, sender=ZabbixRule)
def handle_rule_saved(sender, instance, **kwargs):
    if kwargs.get('raw'):
        return
    from netbox_zabbix.jobs.rules import ApplyZabbixRules

    ApplyZabbixRules.enqueue(instance=instance, user=get_request_user())


@receiver(post_save, sender=ZabbixHostRule, dispatch_uid='netbox_zabbix_host_rule_saved')
@receiver(post_save, sender=ZabbixInterfaceRule, dispatch_uid='netbox_zabbix_interface_rule_saved')
def handle_host_rule_saved(sender, instance, **kwargs):
    if kwargs.get('raw'):
        return
    from netbox_zabbix.jobs.rules import ApplyZabbixRules

    ApplyZabbixRules.enqueue(instance=instance, user=get_request_user())


def _deleted_with_server(origin):
    # When a rule is removed along with its Zabbix server, there is nothing to clean up in Zabbix
    return isinstance(origin, ZabbixServer) or getattr(origin, 'model', None) is ZabbixServer


@receiver(pre_delete, sender=ZabbixHostRule, dispatch_uid='netbox_zabbix_host_rule_deleted')
def handle_host_rule_deleted(sender, instance, origin=None, **kwargs):
    # Hosts the rule created are handed over to another matching host rule, or deleted (from Zabbix on commit)
    if _deleted_with_server(origin):
        return
    from netbox_zabbix.jobs.rules import ZabbixRuleEngine

    engine = ZabbixRuleEngine()
    hosts = ZabbixHost.objects.filter(
        host_rule_matches__rule=instance, server__enabled=True, discovered=False
    ).distinct()
    for host in hosts:
        engine.retire_host(host, exclude={instance.pk})


@receiver(pre_delete, sender=ZabbixInterfaceRule, dispatch_uid='netbox_zabbix_interface_rule_deleted')
def handle_interface_rule_deleted(sender, instance, origin=None, **kwargs):
    if _deleted_with_server(origin):
        return
    from netbox_zabbix.jobs.rules import ZabbixRuleEngine
    from netbox_zabbix.jobs.sync_push import ManualPushZabbixHosts

    if ZabbixRuleEngine().retire_interface_rule(instance):
        ManualPushZabbixHosts.enqueue(user=get_request_user())


@receiver(pre_delete, sender=ZabbixRule)
def handle_rule_deleted(sender, instance, origin=None, **kwargs):
    if _deleted_with_server(origin):
        return
    from netbox_zabbix.jobs.rules import ApplyZabbixRulesMixin
    from netbox_zabbix.jobs.sync_push import ManualPushZabbixHosts

    engine = ApplyZabbixRulesMixin()
    affected = set()
    for match in engine.get_rule_matches(rule=instance):
        affected |= engine.retire_match(match)
    if affected:
        ManualPushZabbixHosts.enqueue(user=get_request_user())
