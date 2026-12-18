"""
Apply rules.

A rule evaluates a set of conditions against NetBox objects of one type (devices, interfaces, virtual machines, ...)
and applies a macro, templates and/or host groups to the Zabbix hosts of matching objects. What a rule applied to a
host is recorded as a ZabbixRuleMatch so that it, and only it, can be removed again once the object no longer matches.
Rules apply to discovered hosts only if they are set to match them, and never change the fields Zabbix manages for
discovered hosts (see ZabbixRule.DISCOVERED_EXCLUDED_FIELDS). Changes made here are pushed to Zabbix by the push step of
the synchronization.
"""

import logging
from collections import defaultdict

from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from dcim.models import VirtualChassis, VirtualDeviceContext, Device
from extras.conditions import ConditionSet, InvalidCondition
from extras.events import serialize_for_event
from netbox.jobs import JobRunner
from netbox_zabbix.serializers import (
    ZabbixVirtualChassisSerializer,
    ZabbixVirtualDeviceContextSerializer,
    ZabbixDeviceSerializer,
    ZabbixVirtualMachineSerializer,
)
from utilities.jinja2 import render_jinja2

from netbox_zabbix.jobs.common import deferred_deletions, job_event_tracking
from netbox_zabbix.jobs.host_rules import ApplyZabbixHostRulesMixin
from netbox_zabbix.jobs.mixins import JobInstanceMixin
from netbox_zabbix.jobs.sync_push import PushZabbixHostsMixin
from netbox_zabbix.models import (
    ZabbixHost,
    ZabbixHostMacro,
    ZabbixHostRule,
    ZabbixInterfaceRule,
    ZabbixRule,
    ZabbixRuleMatch,
)
from netbox_zabbix.models.zabbix.host import MACRO_RE
from netbox_zabbix.models.zabbix.rules import get_model_at_path, get_rule_host_paths, is_template

__all__ = (
    'ApplyZabbixRules',
    'ApplyZabbixRulesMixin',
    'ManualApplyZabbixRules',
    'ZabbixRuleEngine',
    'get_child_lookups',
    'rule_description',
)

from virtualization.models import VirtualMachine

logger = logging.getLogger('netbox.plugins.netbox_zabbix')

RULE_M2M_FIELDS = ('templates', 'groups')


def rule_description(rule):
    return f'Managed by NetBox rule: {rule.name}'[:200]


def get_child_lookups(model, rule_models):
    """
    Return [(rule model, lookup)] for the rule models whose objects lead to an object of `model` (e.g. interfaces
    lead to their device via 'device'), so that rules for those objects are re-evaluated when it changes.
    """
    lookups = []
    for rule_model in rule_models:
        for path in get_rule_host_paths(rule_model):
            if path and get_model_at_path(rule_model, path) is model:
                lookups.append((rule_model, path))
    return lookups


def _follow(obj, path):
    for name in filter(None, path.split('__')):
        obj = getattr(obj, name, None)
        if obj is None:
            return None
    return obj


class ApplyZabbixRulesMixin:

    @property
    def log(self):
        return getattr(self, 'logger', logger)

    @staticmethod
    def get_rules(rules=None):
        queryset = ZabbixRule.objects.all() if rules is None else rules
        return queryset.select_related('object_type', 'server').prefetch_related('templates', 'groups')

    @staticmethod
    def is_active(rule):
        return rule.enabled and (rule.server is None or rule.server.enabled)

    #
    # Full reconciliation
    #

    def apply_rules(self, rules=None):
        """
        Evaluate the given rules (by default all rules) against all candidate objects. Returns the IDs of the hosts
        which were changed.
        """
        affected = set()
        for rule in self.get_rules(rules):
            try:
                if self.is_active(rule):
                    affected |= self.reconcile_rule(rule)
                elif not rule.enabled:
                    for match in self.get_rule_matches(rule=rule):
                        affected |= self.retire_match(match)
            except Exception as e:
                self.log.error(f'Failed to apply rule {rule}: {e}')
        return affected

    @staticmethod
    def get_rule_matches(**filters):
        # Matches on disabled servers are left alone
        return list(
            ZabbixRuleMatch.objects.filter(**filters)
            .exclude(host__server__enabled=False)
            .select_related('rule', 'host', 'macro')
        )

    def get_candidates(self, rule):
        """
        Return the objects of the rule's type which have (or lead to) a Zabbix host on an enabled server. Objects
        with only discovered hosts are candidates only if the rule matches discovered hosts.
        """
        query = Q()
        for path in get_rule_host_paths(rule.model):
            prefix = f'{path}__' if path else ''
            lookup = {f'{prefix}zabbix_hosts__server__enabled': True}
            if not rule.match_discovered:
                lookup[f'{prefix}zabbix_hosts__discovered'] = False
            if rule.server_id:
                lookup[f'{prefix}zabbix_hosts__server'] = rule.server_id
            query |= Q(**lookup)
        # self.log.debug(f'Query for rule {rule}: {query}')
        if not query:
            return rule.model.objects.none()
        return rule.model.objects.filter(query).distinct()

    def reconcile_rule(self, rule):
        content_type_id = rule.object_type_id
        affected = set()
        kept = set()
        for obj in self.get_candidates(rule).iterator():
            # self.log.debug(f'Evaluating rule {rule} for {obj}')
            if not self.evaluate(rule, obj):
                continue
            hosts = self.get_hosts(rule, obj)
            if hosts:
                affected |= self.sync_matches(rule, content_type_id, obj.pk, obj, hosts)
                kept.add(obj.pk)

        for match in self.get_rule_matches(rule=rule):
            if match.object_type_id != content_type_id or match.object_id not in kept:
                affected |= self.retire_match(match)
        return affected

    def evaluate_conditions(self, conditions, data):
        """
        Evaluate a rule's conditions against serialized object data. Empty conditions match everything; conditions
        referring to attributes the object lacks do not match.
        """
        if not conditions:
            return True
        try:
            return bool(ConditionSet(conditions).eval(data))
        except InvalidCondition as e:
            self.log.warning(f'Rule conditions could not be evaluated: {e}')
            self.log.debug(f'Conditions: {conditions}, data: {data}')
            return False

    #
    # Object-triggered evaluation
    #

    def apply_rules_for_objects(self, objects):
        """
        Evaluate all rules against the given objects ([content type ID, object ID] pairs). Rules for objects which
        lead to one of the given objects (e.g. the interfaces of a device) are evaluated as well. Objects which no
        longer exist are out of scope. Returns the IDs of the hosts which were changed.
        """
        rules = defaultdict(list)
        for rule in self.get_rules(ZabbixRule.objects.filter(enabled=True)):
            if self.is_active(rule):
                rules[rule.object_type_id].append(rule)
        rule_models = [ct.model_class() for ct in ContentType.objects.filter(pk__in=list(rules))]

        affected = set()
        seen = set()
        for content_type_id, object_id in objects:
            content_type = ContentType.objects.get_for_id(content_type_id)
            model = content_type.model_class()
            if model is None:
                continue
            obj = model.objects.filter(pk=object_id).first()
            targets = [(content_type_id, object_id, obj)]
            if obj is not None:
                for rule_model, path in get_child_lookups(model, rule_models):
                    child_type_id = ContentType.objects.get_for_model(rule_model).pk
                    for child in rule_model.objects.filter(**{path: obj}):
                        targets.append((child_type_id, child.pk, child))

            for target_type_id, target_id, target in targets:
                if (target_type_id, target_id) in seen:
                    continue
                seen.add((target_type_id, target_id))
                try:
                    affected |= self.apply_rules_for_object(
                        target_type_id, target_id, target, rules.get(target_type_id, [])
                    )
                except Exception as e:
                    self.log.error(f'Failed to apply rules to {target or target_id}: {e}')
        return affected

    def apply_rules_for_object(self, content_type_id, object_id, obj, rules):
        affected = set()
        matched = set()
        if obj is not None:
            for rule in rules:
                if not self.evaluate(rule, obj):
                    continue
                hosts = self.get_hosts(rule, obj)
                affected |= self.sync_matches(rule, content_type_id, object_id, obj, hosts)
                if hosts:
                    matched.add(rule.pk)

        for match in self.get_rule_matches(object_type_id=content_type_id, object_id=object_id):
            if match.rule_id in matched:
                continue
            # Leave matches of rules limited to a disabled server alone
            if match.rule.server_id and not match.rule.server.enabled:
                continue
            affected |= self.retire_match(match)
        return affected

    #
    # Evaluation
    #

    def serialize(self, obj):
        cache = self.__dict__.setdefault('_rule_data_cache', {})
        key = (obj._meta.label_lower, obj.pk)
        if key not in cache:
            serializer_context = {
                'request': None,
            }
            if isinstance(obj, VirtualChassis):
                cache[key] = ZabbixVirtualChassisSerializer(obj, context=serializer_context).data
            elif isinstance(obj, VirtualDeviceContext):
                cache[key] = ZabbixVirtualDeviceContextSerializer(obj, context=serializer_context).data
            elif isinstance(obj, VirtualMachine):
                cache[key] = ZabbixVirtualMachineSerializer(obj, context=serializer_context).data
            elif isinstance(obj, Device):
                cache[key] = ZabbixDeviceSerializer(obj, context=serializer_context).data
            else:
                cache[key] = serialize_for_event(obj)
        return cache[key]

    def evaluate(self, rule, obj):
        if not rule.conditions:
            self.log.info(f'Rule {rule} has no conditions, so it applies to {obj}')
            return True
        try:
            data = self.serialize(obj)
            # self.log.debug(f'Evaluating rule {rule} for {obj}: {data}')
        except Exception as e:
            self.log.warning(f'Failed to serialize {obj} for rule {rule}: {e}')
            return False
        return self.evaluate_conditions(rule.conditions, data)

    @staticmethod
    def get_hosts(rule, obj):
        """
        Return {host ID: host} for the Zabbix hosts (on enabled servers) a rule applies to for an object.
        """
        hosts = {}
        for path in get_rule_host_paths(type(obj)):
            target = _follow(obj, path)
            if target is None or not hasattr(target, 'zabbix_hosts'):
                continue
            # Discovered hosts are managed by Zabbix low-level discovery; only rules matching them apply to them
            queryset = target.zabbix_hosts.filter(server__enabled=True).select_related('server')
            if not rule.match_discovered:
                queryset = queryset.filter(discovered=False)
            if rule.server_id:
                queryset = queryset.filter(server_id=rule.server_id)
            for host in queryset:
                hosts[host.pk] = host
        return hosts

    @staticmethod
    def render(value, obj):
        if is_template(value):
            return render_jinja2(value, {'object': obj}).strip()
        return value

    #
    # Matches
    #

    def sync_matches(self, rule, content_type_id, object_id, obj, hosts):
        affected = set()
        existing = {
            match.host_id: match
            for match in self.get_rule_matches(rule=rule, object_type_id=content_type_id, object_id=object_id)
        }
        for host_id, match in existing.items():
            if host_id not in hosts:
                affected |= self.retire_match(match)

        for host in hosts.values():
            match = existing.get(host.pk)
            if match is None:
                match = ZabbixRuleMatch.objects.create(
                    rule=rule, host=host, object_type_id=content_type_id, object_id=object_id
                )
            match.rule = rule
            match.host = host
            try:
                if self.apply_match(match, rule, obj, host):
                    affected.add(host.pk)
            except Exception as e:
                self.log.error(f'Failed to apply rule {rule} to {host}: {e}')
        return affected

    @staticmethod
    def can_apply(host, field):
        """
        Return whether rules may change a field of a host. Zabbix manages some fields of discovered hosts (see
        ZabbixRule.DISCOVERED_EXCLUDED_FIELDS).
        """
        return not host.discovered or field not in ZabbixRule.DISCOVERED_EXCLUDED_FIELDS

    def apply_match(self, match, rule, obj, host):
        changed = self.apply_macro(match, rule, obj, host) if self.can_apply(host, 'macro') else False
        for field in RULE_M2M_FIELDS:
            if self.can_apply(host, field):
                changed |= self.apply_related(match, rule, host, field)
        return changed

    def retire_match(self, match):
        """
        Remove everything a match applied (unless another match applied it too) and delete it.
        """
        host = match.host
        changed = False
        for field in RULE_M2M_FIELDS:
            if not self.can_apply(host, field):
                continue
            recorded = set(getattr(match, field).all())
            if recorded:
                changed |= self.release_related(match, host, field, recorded)
        macro = match.macro
        self.log.info(
            f'Rule {match.rule} no longer applies to {host} for {match.object_type.model} ' f'{match.object_id}'
        )
        match.delete()
        if macro is not None:
            changed |= self.release_macro(macro)
        return {host.pk} if changed else set()

    #
    # Macros
    #

    def render_macro(self, rule, obj):
        """
        Return the (name, value) of the macro a rule defines for an object, or (None, None).
        """
        if not rule.macro:
            return None, None
        try:
            name = self.render(rule.macro, obj)
            value = self.render(rule.macro_value, obj) if rule.macro_value else ''
        except Exception as e:
            self.log.warning(f'Failed to render the macro of rule {rule} for {obj}: {e}')
            return None, None
        if not MACRO_RE.match(name or ''):
            self.log.warning(f'Rule {rule} rendered an invalid macro name for {obj}: {name!r}')
            return None, None
        return name, value

    @staticmethod
    def get_owner(macro):
        """
        Return the rule currently managing a macro, if any of its matches still reference the macro.
        """
        if macro.rule_id is None:
            return None
        if not ZabbixRuleMatch.objects.filter(rule_id=macro.rule_id, macro=macro).exists():
            return None
        return macro.rule

    def apply_macro(self, match, rule, obj, host):
        name, value = self.render_macro(rule, obj)
        previous = match.macro
        changed = False

        macro = None
        if name is not None:
            macro = ZabbixHostMacro.objects.filter(host=host, macro=name).select_related('rule').first()
            if macro is None:
                macro = ZabbixHostMacro(host=host, macro=name)
                changed = self.write_macro(macro, rule, value)
            else:
                owner = self.get_owner(macro)
                # A macro set manually is adopted; one managed by another rule is taken over if this rule ranks higher
                if owner is None or owner.pk == rule.pk or rule.rank < owner.rank:
                    changed = self.write_macro(macro, rule, value)

        if (previous.pk if previous else None) != (macro.pk if macro else None):
            match.macro = macro
            match.save(update_fields=['macro'])
            if previous is not None:
                changed |= self.release_macro(previous)
        return changed

    def write_macro(self, macro, rule, value):
        description = rule_description(rule)
        if macro.pk:
            if (
                macro.rule_id == rule.pk
                and macro.value == value
                and macro.type == rule.macro_type
                and macro.description == description
            ):
                return False
            macro.snapshot()
        macro.rule = rule
        macro.value = value
        macro.type = rule.macro_type
        macro.description = description
        macro.save()
        self.log.info(f'Set macro {macro} on {macro.host} from rule {rule}')
        return True

    def release_macro(self, macro):
        """
        Delete a macro no match references any more, or hand it over to the highest-ranking remaining match.
        """
        remaining = list(ZabbixRuleMatch.objects.filter(macro=macro).select_related('rule'))
        if not remaining:
            macro = ZabbixHostMacro.objects.filter(pk=macro.pk).select_related('host').first()
            if macro is None or macro.rule_id is None:
                return False
            self.log.info(f'Deleting macro {macro} from {macro.host}: no rule applies it any more')
            macro.snapshot()
            macro.delete()
            return True

        best = min(remaining, key=lambda match: match.rule.rank)
        obj = best.object
        if obj is None:
            return False
        _, value = self.render_macro(best.rule, obj)
        if value is None:
            return False
        return self.write_macro(macro, best.rule, value)

    #
    # Templates & host groups
    #

    @staticmethod
    def recorded_elsewhere(match, host, field):
        return set(
            ZabbixRuleMatch.objects.filter(host=host)
            .exclude(pk=match.pk)
            .exclude(**{f'{field}__isnull': True})
            .values_list(field, flat=True)
        )

    def apply_related(self, match, rule, host, field):
        desired = {obj for obj in getattr(rule, field).all() if obj.server_id == host.server_id}
        recorded = set(getattr(match, field).all())
        current = set(getattr(host, field).all())

        to_add = desired - current
        candidates = (desired & current) - recorded
        shared = set()
        if candidates:
            # Share ownership of what other matches added; what was assigned manually is left unrecorded
            elsewhere = self.recorded_elsewhere(match, host, field)
            shared = {obj for obj in candidates if obj.pk in elsewhere}

        changed = False
        if to_add:
            host.snapshot()
            getattr(host, field).add(*to_add)
            # Saving marks the host as changed so it is pushed (M2M changes alone do not update last_updated)
            host.save()
            changed = True
            self.log.info(f'Added {field} {", ".join(str(o) for o in to_add)} to {host} from rule {rule}')
        if to_add or shared:
            getattr(match, field).add(*(to_add | shared))

        stale = recorded - desired
        if stale:
            changed |= self.release_related(match, host, field, stale)
        return changed

    def release_related(self, match, host, field, objects):
        """
        Stop recording objects on a match, removing them from the host unless another match recorded them too.
        """
        getattr(match, field).remove(*objects)
        elsewhere = self.recorded_elsewhere(match, host, field)
        current = set(getattr(host, field).all())
        to_remove = {obj for obj in objects if obj.pk not in elsewhere and obj in current}
        if field == 'groups' and to_remove and not (current - to_remove):
            self.log.warning(f'Not removing host groups from {host}: a host requires at least one host group')
            return False
        if not to_remove:
            return False
        host.snapshot()
        getattr(host, field).remove(*to_remove)
        host.save()
        self.log.info(
            f'Removed {field} {", ".join(str(o) for o in to_remove)} from {host}: rule {match.rule} '
            f'no longer applies'
        )
        return True


class ZabbixRuleEngine(ApplyZabbixHostRulesMixin, ApplyZabbixRulesMixin):
    """
    Applies rules, host rules and interface rules outside of a job (e.g. from signal handlers).
    """


class ApplyZabbixRules(
    ApplyZabbixHostRulesMixin, ApplyZabbixRulesMixin, PushZabbixHostsMixin, JobInstanceMixin, JobRunner
):
    """
    Apply rules, then push the affected hosts to Zabbix. Applies a single rule, host rule or interface rule when run
    for one, the rules for specific objects when given `objects` ([content type ID, object ID] pairs), and all rules
    otherwise. When given objects, host and interface rules are applied to them first, so that rules also apply to any
    hosts created.
    """

    class Meta:
        name = 'Apply Zabbix Rules'
        description = 'Apply rules and push the affected hosts to Zabbix'

    def run(self, *args, objects=None, **kwargs):
        with job_event_tracking(self.job), deferred_deletions():
            instance = self.get_instance()
            if isinstance(instance, ZabbixRule):
                affected = self.apply_rules(ZabbixRule.objects.filter(pk=instance.pk))
            elif isinstance(instance, ZabbixHostRule):
                instance = ZabbixHostRule.objects.select_related('object_type', 'server').get(pk=instance.pk)
                created, affected = self.apply_host_rule(instance)
                if created:
                    # New hosts receive their host groups/templates from rules (and interfaces on creation)
                    affected |= self.apply_rules_for_objects(created)
            elif isinstance(instance, ZabbixInterfaceRule):
                affected = self.apply_single_interface_rule(instance)
            elif objects:
                _, affected = self.apply_host_rules_for_objects(objects)
                affected |= self.apply_rules_for_objects(objects)
            else:
                affected = self.apply_rules()
            self.push_hosts(hosts=list(ZabbixHost.objects.filter(pk__in=affected)))


class ManualApplyZabbixRules(ApplyZabbixRules):

    class Meta:
        name = 'Manual Apply Zabbix Rules'
        description = 'Apply rules and push the affected hosts to Zabbix'
