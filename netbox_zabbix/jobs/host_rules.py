"""
Apply host and interface rules.

Host rules create a host on their Zabbix server for each NetBox object matching their conditions, and delete the hosts
they created once those no longer match. Templates and host groups are applied to the hosts by rules. Interface rules
create host interfaces on the hosts of matching objects (optionally limited to one server), and delete the interfaces
they created once the objects no longer match. Changes made here are pushed to Zabbix by the push step of the
synchronization.
"""
from collections import defaultdict

from dcim.models import VirtualChassis
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from netbox_zabbix.choices.zabbix import (
    ZabbixHostInterfaceConnectionChoices,
    ZabbixHostInterfaceSNMPVersionChoices,
    ZabbixHostInterfaceTypeChoices,
)
from netbox_zabbix.jobs.sync_push import DEFAULT_PORTS, DEFAULT_SNMP_DETAILS
from netbox_zabbix.models import (
    ZabbixHost,
    ZabbixHostInterface,
    ZabbixHostInterfaceSNMP,
    ZabbixHostRule,
    ZabbixInterfaceRule,
    ZabbixServer,
)
from netbox_zabbix.models.zabbix.automation import (
    HOST_RULE_OBJECT_MODELS,
    ZabbixHostRuleMatch,
    ZabbixInterfaceRuleMatch,
)

__all__ = (
    'ApplyZabbixHostRulesMixin',
    'desired_interface_values',
    'desired_snmp_values',
    'get_primary_ip',
    'interface_differs',
    'snmp_differs',
)


def get_primary_ip(obj):
    """
    Return the primary IP address of a host's object; that of its master device for a virtual chassis.
    """
    if isinstance(obj, VirtualChassis):
        obj = obj.master
    return getattr(obj, 'primary_ip', None)


def desired_interface_values(rule, obj):
    """
    Return the interface attributes an interface rule defines for an object, or None if the object lacks the
    primary IP address (or DNS name) required.
    """
    ip = get_primary_ip(obj)
    if ip is None:
        return None
    dns = ip.dns_name or None
    if rule.connection == ZabbixHostInterfaceConnectionChoices.DNS and not dns:
        return None
    return {
        'type': rule.type,
        'connection': rule.connection,
        'ip': ip,
        'dns': dns,
        'port': rule.port or None,
    }


def _port(interface_type, port):
    return port or DEFAULT_PORTS.get(interface_type)


def _owner_rule_id(interface):
    """
    Return the ID of the interface rule which created an interface, or None for an interface which is not managed by
    an interface rule.
    """
    match = getattr(interface, 'rule_match', None)
    return match.rule_id if match is not None else None


def interface_differs(interface, values):
    """
    Compare an interface with the desired values, treating an unset port as the default port for the interface type
    (as stored when the interface is pulled from Zabbix).
    """
    return (
        interface.type != values['type']
        or interface.connection != values['connection']
        or interface.ip_id != values['ip'].pk
        or (interface.dns or None) != values['dns']
        or _port(interface.type, interface.port) != _port(values['type'], values['port'])
    )


def desired_snmp_values(rule):
    """
    Return the SNMP settings an interface rule defines, normalized to the values stored after a round trip
    through Zabbix.
    """
    values = rule.get_snmp_values()
    if values['version'] != ZabbixHostInterfaceSNMPVersionChoices.V3 and not values['community']:
        values['community'] = DEFAULT_SNMP_DETAILS['community']
    return values


def _blank_to_none(value):
    return None if value == '' else value


def snmp_differs(snmp, values):
    return any(_blank_to_none(getattr(snmp, field)) != _blank_to_none(value) for field, value in values.items())


class ApplyZabbixHostRulesMixin:
    """
    Conditions are evaluated like those of rules, against the REST API representation of each object. This mixin must
    be combined with ApplyZabbixRulesMixin, which provides evaluate().
    """

    def apply_host_rules(self, servers=None):
        """
        Apply host rules for the given (by default all enabled) servers, then interface rules. Returns the
        [content type ID, object ID] pairs of the objects hosts were created for, so that rules can be applied to the
        new hosts.
        """
        if servers is None:
            servers = ZabbixServer.objects.filter(enabled=True)
        servers = [server for server in servers if server.enabled]
        created = []
        for server in servers:
            try:
                created += self.apply_server_host_rules(server)
            except Exception as e:
                self.log.error(f'Failed to apply host rules for Zabbix server {server}: {e}')
        try:
            self.apply_interface_rules(servers)
        except Exception as e:
            self.log.error(f'Failed to apply interface rules: {e}')
        return created

    def get_host_rule_matches(self, rules):
        """
        Return {(content type ID, object ID): (object, [matching rules])} for the named objects of each rule's type
        which match its conditions.
        """
        matches = {}
        for rule in rules:
            candidates = rule.get_candidates()
            if candidates is None:
                continue
            for obj in candidates.iterator():
                if self.evaluate(rule, obj):
                    matches.setdefault((rule.object_type_id, obj.pk), (obj, []))[1].append(rule)
        return matches

    #
    # Object-triggered evaluation
    #

    def apply_host_rules_for_objects(self, objects):
        """
        Apply host rules, then interface rules, to the given objects ([content type ID, object ID] pairs). Objects of
        types host rules do not support are ignored; the hosts host rules created for objects which no longer exist
        are deleted. Returns the [content type ID, object ID] pairs of the objects hosts were created for (so that
        rules can be applied to the new hosts) and the IDs of the hosts which were changed.
        """
        keys = []
        for content_type_id, object_id in objects:
            key = (content_type_id, object_id)
            if key in keys:
                continue
            model = ContentType.objects.get_for_id(content_type_id).model_class()
            if model is not None and model._meta.label_lower in HOST_RULE_OBJECT_MODELS:
                keys.append(key)
        if not keys:
            return [], set()

        host_rules = defaultdict(list)
        for host_rule in ZabbixHostRule.objects.filter(enabled=True, server__enabled=True).select_related(
            'object_type', 'server', 'proxy', 'proxy_group'
        ):
            host_rules[host_rule.object_type_id].append(host_rule)

        created = []
        affected = set()
        for content_type_id, object_id in keys:
            try:
                new, changed = self.apply_host_rules_for_object(
                    content_type_id, object_id, host_rules.get(content_type_id, [])
                )
            except Exception as e:
                self.log.error(f'Failed to apply host rules to object {content_type_id}:{object_id}: {e}')
                continue
            if new:
                created.append([content_type_id, object_id])
            affected |= changed

        query = Q()
        for content_type_id, object_id in keys:
            query |= Q(assigned_object_type_id=content_type_id, assigned_object_id=object_id)
        try:
            affected |= self.apply_interface_rules(
                hosts=ZabbixHost.objects.filter(query, server__enabled=True)
            )
        except Exception as e:
            self.log.error(f'Failed to apply interface rules: {e}')
        return created, affected

    def apply_host_rules_for_object(self, content_type_id, object_id, host_rules):
        """
        Apply the given host rules (all enabled host rules of the object's type) to one object. Returns whether a
        host was created and the IDs of the hosts which were changed.
        """
        obj = None
        if host_rules:
            candidates = host_rules[0].get_candidates()
            if candidates is not None:
                obj = candidates.filter(pk=object_id).first()

        matches = defaultdict(list)
        if obj is not None:
            for host_rule in host_rules:
                if self.evaluate(host_rule, obj):
                    matches[host_rule.server_id].append(host_rule)

        hosts = {
            host.server_id: host
            for host in ZabbixHost.objects.filter(
                assigned_object_type_id=content_type_id, assigned_object_id=object_id, server__enabled=True
            )
        }

        created = False
        affected = set()
        for server_id, matched in matches.items():
            matched.sort(key=lambda rule: rule.rank)
            host = hosts.get(server_id)
            if host is None:
                host = self.create_host(matched[0].server, obj, matched)
                if host:
                    created = True
                    affected.add(host.pk)
            elif not host.discovered and self.reconcile_host(host, matched):
                affected.add(host.pk)

        for server_id, host in hosts.items():
            if server_id not in matches and not host.discovered and self.reconcile_host(host, []):
                affected.add(host.pk)
        return created, affected

    #
    # Host rules
    #

    def apply_server_host_rules(self, server):
        host_rules = list(
            ZabbixHostRule.objects.filter(server=server, enabled=True).select_related(
                'object_type', 'proxy', 'proxy_group'
            )
        )
        matches = self.get_host_rule_matches(host_rules)
        hosts = {
            (host.assigned_object_type_id, host.assigned_object_id): host
            for host in ZabbixHost.objects.filter(server=server)
        }

        created = []
        for key, (obj, matched) in matches.items():
            matched.sort(key=lambda rule: rule.rank)
            host = hosts.get(key)
            if host is None:
                if self.create_host(server, obj, matched):
                    created.append(list(key))
            elif not host.discovered:
                self.reconcile_host(host, matched)

        for key, host in hosts.items():
            if key not in matches and not host.discovered:
                self.reconcile_host(host, [])
        return created

    def delete_host(self, host):
        # Discovered hosts are managed by Zabbix low-level discovery
        if host.discovered:
            return
        self.log.info(f'Deleting {host}: it no longer matches any host rule')
        host.snapshot()
        host.delete()

    def create_host(self, server, obj, matched):
        """
        Create a host for an object matched by the given host rules (sorted by rank) and apply interface rules to it.
        Host groups and templates are applied by rules; a host without host groups is not pushed until then.
        """
        host_rule = matched[0]
        host = ZabbixHost(
            server=server,
            assigned_object=obj,
            proxy=host_rule.proxy,
            proxy_group=None if host_rule.proxy else host_rule.proxy_group,
        )
        host._from_host_rule = True
        host.save()
        for rule in matched:
            ZabbixHostRuleMatch.objects.create(rule=rule, host=host)
        self.log.info(f'Created host {host} from host rules {", ".join(str(rule) for rule in matched)}')
        try:
            self.apply_interface_rules(hosts=ZabbixHost.objects.filter(pk=host.pk))
        except Exception as e:
            self.log.error(f'Failed to apply interface rules to {host}: {e}')
        return host

    def reconcile_host(self, host, matched):
        """
        Make the host match the given host rules (sorted by rank): add matches for rules which now apply, and remove
        those which no longer do. A host without matches was not created by a host rule and is left alone. A host
        left without matches is deleted. Returns whether the host was changed.
        """
        if host.discovered:
            return False
        existing = {match.rule_id: match for match in ZabbixHostRuleMatch.objects.filter(host=host)}
        if not existing:
            return False

        matched_ids = {rule.pk for rule in matched}
        changed = False
        for rule in matched:
            if rule.pk not in existing:
                ZabbixHostRuleMatch.objects.create(rule=rule, host=host)
                changed = True
        for rule_id, match in existing.items():
            if rule_id not in matched_ids:
                match.delete()
                changed = True
        if not matched_ids:
            self.delete_host(host)
            return False
        if changed:
            self.log.info(f'Updated host rule matches of {host}')
        return changed

    #
    # Single host rule
    #

    def apply_host_rule(self, host_rule):
        """
        Apply one host rule: create a host for each matching object which has none on the rule's server, add the rule
        to the hosts of matching objects it did not yet match, and retire the rule from the hosts whose objects no
        longer match (or from all of them, if the rule is disabled). Returns the [content type ID, object ID] pairs of
        the objects hosts were created for and the IDs of the new hosts.
        """
        owned = ZabbixHost.objects.filter(
            host_rule_matches__rule=host_rule, server__enabled=True, discovered=False
        ).distinct()
        created = []
        affected = set()
        kept = set()
        if host_rule.enabled and host_rule.server.enabled:
            hosts = {
                host.assigned_object_id: host
                for host in ZabbixHost.objects.filter(
                    server=host_rule.server, assigned_object_type=host_rule.object_type_id
                )
            }
            # Hosts which are not created by host rules are left alone
            managed = set(
                ZabbixHostRuleMatch.objects.filter(
                    host__in=hosts.values()
                ).values_list('host_id', flat=True)
            )
            candidates = host_rule.get_candidates()
            for obj in candidates.iterator() if candidates is not None else ():
                if not self.evaluate(host_rule, obj):
                    continue
                kept.add((host_rule.server_id, host_rule.object_type_id, obj.pk))
                host = hosts.get(obj.pk)
                if host is None:
                    host = self.create_host(host_rule.server, obj, [host_rule])
                    if host:
                        created.append([host_rule.object_type_id, obj.pk])
                        affected.add(host.pk)
                elif host.discovered or host.pk not in managed:
                    continue
                elif not ZabbixHostRuleMatch.objects.filter(rule=host_rule, host=host).exists():
                    ZabbixHostRuleMatch.objects.create(rule=host_rule, host=host)
                    affected.add(host.pk)

        for host in owned:
            if (host.server_id, host.assigned_object_type_id, host.assigned_object_id) not in kept:
                self.retire_host(host, exclude={host_rule.pk})
        return created, affected

    def retire_host(self, host, exclude=()):
        """
        Remove the host's matches for host rules which no longer apply, leaving it to any other matching host rule of
        its server, or delete it if none matches. Discovered hosts are left alone.
        """
        if host.discovered:
            return
        others = sorted(
            ZabbixHostRule.objects.filter(
                enabled=True, server_id=host.server_id, object_type_id=host.assigned_object_type_id
            ).exclude(pk__in=exclude).select_related('object_type'),
            key=lambda rule: rule.rank,
        )
        obj = None
        if others:
            candidates = others[0].get_candidates()
            if candidates is not None:
                obj = candidates.filter(pk=host.assigned_object_id).first()
        matched = [rule for rule in others if obj is not None and self.evaluate(rule, obj)]
        self.reconcile_host(host, matched)

    #
    # Single interface rule
    #

    def apply_single_interface_rule(self, rule):
        """
        Apply one interface rule: create or update its interface on the hosts of matching objects, and delete the
        interfaces it created on hosts whose objects no longer match (or all of them, if the rule is disabled).
        Returns the IDs of the hosts whose interfaces were changed.
        """
        scope = Q(assigned_object_type_id=rule.object_type_id)
        if rule.server_id:
            scope &= Q(server_id=rule.server_id)
        hosts = (
            ZabbixHost.objects.filter(scope | Q(interfaces__rule_match__rule=rule))
            .filter(server__enabled=True, discovered=False, assigned_object_type__isnull=False)
            .distinct()
            .prefetch_related('interfaces__snmp', 'interfaces__rule_match')
        )
        affected = set()
        for host in hosts:
            interfaces = list(host.interfaces.all())
            obj = None
            if (
                rule.enabled
                and host.assigned_object_type_id == rule.object_type_id
                and (rule.server_id is None or rule.server_id == host.server_id)
            ):
                obj = self.get_assigned_object(host)
            if obj is not None and self.evaluate(rule, obj):
                try:
                    if self.apply_interface_rule(host, obj, rule, interfaces):
                        affected.add(host.pk)
                except Exception as e:
                    self.log.error(f'Failed to apply interface rule {rule} to {host}: {e}')
                continue
            for interface in [i for i in interfaces if _owner_rule_id(i) == rule.pk]:
                self.retire_interface(host, interface, interfaces)
                affected.add(host.pk)
        return affected

    def retire_interface_rule(self, rule):
        """
        Delete the interfaces an interface rule created (on enabled servers). Returns the IDs of the hosts changed.
        """
        affected = set()
        hosts = ZabbixHost.objects.filter(
            interfaces__rule_match__rule=rule, server__enabled=True, discovered=False
        ).distinct().prefetch_related('interfaces__rule_match')
        for host in hosts:
            interfaces = list(host.interfaces.all())
            for interface in [i for i in interfaces if _owner_rule_id(i) == rule.pk]:
                self.retire_interface(host, interface, interfaces)
                affected.add(host.pk)
        return affected

    #
    # Interface rules
    #

    def apply_interface_rules(self, servers=None, hosts=None):
        """
        Apply interface rules to the hosts on the given servers, or to the given hosts. Returns the IDs of the hosts
        whose interfaces were changed.
        """
        interface_rules = list(ZabbixInterfaceRule.objects.filter(enabled=True).select_related('object_type'))
        rules_by_type = defaultdict(list)
        for rule in interface_rules:
            rules_by_type[rule.object_type_id].append(rule)

        if hosts is None:
            hosts = ZabbixHost.objects.filter(server__in=servers)
        # Discovered hosts are managed by Zabbix low-level discovery and are never pushed
        hosts = hosts.filter(discovered=False, assigned_object_type__isnull=False).prefetch_related(
            'interfaces__snmp', 'interfaces__rule_match'
        )
        affected = set()
        for host in hosts:
            obj = None
            matched = []
            candidates = [
                rule for rule in rules_by_type.get(host.assigned_object_type_id, [])
                if rule.server_id is None or rule.server_id == host.server_id
            ]
            if candidates:
                obj = self.get_assigned_object(host)
                if obj is not None:
                    matched = [rule for rule in candidates if self.evaluate(rule, obj)]

            interfaces = list(host.interfaces.all())
            for rule in matched:
                try:
                    if self.apply_interface_rule(host, obj, rule, interfaces):
                        affected.add(host.pk)
                except Exception as e:
                    self.log.error(f'Failed to apply interface rule {rule} to {host}: {e}')

            matched_ids = {rule.pk for rule in matched}
            for interface in interfaces.copy():
                owner = _owner_rule_id(interface)
                if owner is not None and owner not in matched_ids:
                    self.retire_interface(host, interface, interfaces)
                    affected.add(host.pk)
        return affected

    @staticmethod
    def get_assigned_object(host):
        model = ContentType.objects.get_for_id(host.assigned_object_type_id).model_class()
        if model is None:
            return None
        queryset = model.objects.filter(pk=host.assigned_object_id)
        if model is VirtualChassis:
            queryset = queryset.select_related('master__primary_ip4', 'master__primary_ip6')
        elif hasattr(model, 'primary_ip4'):
            queryset = queryset.select_related('primary_ip4', 'primary_ip6')
        obj = queryset.first()
        if obj is None or not getattr(obj, 'name', None):
            return None
        return obj

    def apply_interface_rule(self, host, obj, rule, interfaces):
        """
        Create or update the interface an interface rule defines for a host. Returns whether anything was changed.
        """
        # Discovered hosts are managed by Zabbix low-level discovery
        if host.discovered:
            return False
        values = desired_interface_values(rule, obj)
        if values is None:
            self.log.debug(f'Not applying interface rule {rule} to {host}: no primary IP address/DNS name')
            return False

        changed = False
        interface = next((i for i in interfaces if _owner_rule_id(i) == rule.pk), None)
        if interface is None:
            # An existing interface of the same type on the same address already satisfies the rule
            if any(
                i.type == values['type'] and i.ip_id == values['ip'].pk and _owner_rule_id(i) is None
                for i in interfaces
            ):
                return False
            interface = ZabbixHostInterface(
                host=host,
                main=not any(i.type == values['type'] and i.main for i in interfaces),
                **values,
            )
            interface.full_clean(validate_constraints=False)
            interface.save()
            ZabbixInterfaceRuleMatch.objects.create(rule=rule, host=host, interface=interface)
            interfaces.append(interface)
            changed = True
            self.log.info(f'Created interface {interface} from interface rule {rule}')
        elif interface_differs(interface, values):
            interface.snapshot()
            if interface.type != values['type']:
                interface.main = not any(
                    i.type == values['type'] and i.main for i in interfaces if i.pk != interface.pk
                )
            for field, value in values.items():
                setattr(interface, field, value)
            interface.full_clean(validate_constraints=False)
            interface.save()
            changed = True
            self.log.info(f'Updated interface {interface} from interface rule {rule}')

        return self.apply_snmp(interface, rule) or changed

    def apply_snmp(self, interface, rule):
        try:
            snmp = interface.snmp
        except ZabbixHostInterfaceSNMP.DoesNotExist:
            snmp = None

        if rule.type != ZabbixHostInterfaceTypeChoices.SNMP:
            if snmp is not None:
                snmp.delete()
                return True
            return False

        values = desired_snmp_values(rule)
        if snmp is None:
            snmp = ZabbixHostInterfaceSNMP(interface=interface)
        elif not snmp_differs(snmp, values):
            return False
        else:
            snmp.snapshot()
        for field, value in values.items():
            setattr(snmp, field, value)
        snmp.full_clean(validate_constraints=False)
        snmp.save()
        return True

    def retire_interface(self, host, interface, interfaces):
        # Discovered hosts are managed by Zabbix low-level discovery
        if host.discovered:
            return
        self.log.info(f'Deleting interface {interface}: it no longer matches interface rule '
                      f'{_owner_rule_id(interface)}')
        interfaces.remove(interface)
        interface.snapshot()
        interface.delete()
        # Zabbix requires a default interface of each type in use
        if interface.main:
            replacement = next((i for i in interfaces if i.type == interface.type), None)
            if replacement is not None:
                replacement.snapshot()
                replacement.main = True
                replacement.save()
