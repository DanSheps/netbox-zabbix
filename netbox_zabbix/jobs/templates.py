"""
Apply host and interface templates.

Host templates create hosts for matching devices and virtual machines, add their templates and host groups to matching
hosts, and delete the hosts they created once those no longer match. Interface templates do the same for host
interfaces. Changes made here are pushed to Zabbix by the push step of the synchronization.
"""
import logging

from django.contrib.contenttypes.models import ContentType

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
    ZabbixHostTemplate,
    ZabbixInterfaceTemplate,
    ZabbixServer,
)

__all__ = (
    'ApplyZabbixTemplatesMixin',
    'desired_interface_values',
    'desired_snmp_values',
    'interface_differs',
    'snmp_differs',
)

logger = logging.getLogger('netbox.plugins.netbox_zabbix')


def desired_interface_values(template, obj):
    """
    Return the interface attributes an interface template defines for an object, or None if the object lacks the
    primary IP address (or DNS name) required.
    """
    ip = getattr(obj, 'primary_ip', None)
    if ip is None:
        return None
    dns = ip.dns_name or None
    if template.connection == ZabbixHostInterfaceConnectionChoices.DNS and not dns:
        return None
    return {
        'type': template.type,
        'connection': template.connection,
        'ip': ip,
        'dns': dns,
        'port': template.port or None,
    }


def _port(interface_type, port):
    return port or DEFAULT_PORTS.get(interface_type)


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


def desired_snmp_values(template):
    """
    Return the SNMP settings an interface template defines, normalized to the values stored after a round trip
    through Zabbix.
    """
    values = template.get_snmp_values()
    if values['version'] != ZabbixHostInterfaceSNMPVersionChoices.V3 and not values['community']:
        values['community'] = DEFAULT_SNMP_DETAILS['community']
    return values


def _blank_to_none(value):
    return None if value == '' else value


def snmp_differs(snmp, values):
    return any(_blank_to_none(getattr(snmp, field)) != _blank_to_none(value) for field, value in values.items())


class ApplyZabbixTemplatesMixin:

    @property
    def log(self):
        return getattr(self, 'logger', logger)

    def apply_templates(self, servers=None):
        if servers is None:
            servers = ZabbixServer.objects.filter(enabled=True)
        servers = [server for server in servers if server.enabled]
        for server in servers:
            try:
                self.apply_host_templates(server)
            except Exception as e:
                self.log.error(f'Failed to apply host templates for Zabbix server {server}: {e}')
        try:
            self.apply_interface_templates(servers)
        except Exception as e:
            self.log.error(f'Failed to apply interface templates: {e}')

    @staticmethod
    def get_template_matches(templates):
        """
        Return {(content type ID, object ID): (object, [matching templates])}.
        """
        matches = {}
        for template in templates:
            for model, queryset in template.get_matching_objects().items():
                content_type = ContentType.objects.get_for_model(model)
                for obj in queryset.select_related('primary_ip4', 'primary_ip6'):
                    matches.setdefault((content_type.pk, obj.pk), (obj, []))[1].append(template)
        return matches

    #
    # Host templates
    #

    def apply_host_templates(self, server):
        host_templates = list(
            ZabbixHostTemplate.objects.filter(server=server, managed=True)
            .select_related('proxy', 'proxy_group')
            .prefetch_related('templates', 'groups')
        )
        active = {host_template.pk for host_template in host_templates}
        matches = self.get_template_matches(host_templates)
        hosts = {
            (host.assigned_object_type_id, host.assigned_object_id): host
            for host in ZabbixHost.objects.filter(server=server).prefetch_related('groups', 'templates')
        }

        for key, (obj, matched) in matches.items():
            host = hosts.get(key)
            if host is None:
                self.create_host(server, obj, matched)
            elif not host.discovered:
                self.reconcile_host(host, matched)

        for key, host in hosts.items():
            if key not in matches and host.host_template_id in active and not host.discovered:
                self.log.info(f'Deleting {host}: it no longer matches host template {host.host_template_id}')
                host.snapshot()
                host.delete()

    def create_host(self, server, obj, matched):
        host_template = matched[0]
        groups = {group for template in matched for group in template.groups.all()}
        templates = {template for host_template in matched for template in host_template.templates.all()}
        if not groups:
            self.log.warning(f'Not creating a host for {obj}: host template {host_template} has no host groups')
            return

        host = ZabbixHost(
            server=server,
            assigned_object=obj,
            host_template=host_template,
            proxy=host_template.proxy,
            proxy_group=None if host_template.proxy else host_template.proxy_group,
        )
        host.save()
        host.groups.set(groups)
        host.templates.set(templates)
        self.log.info(f'Created host {host} from host template {host_template}')
        return host

    def reconcile_host(self, host, matched):
        groups = {group for template in matched for group in template.groups.all()} - set(host.groups.all())
        templates = {
            template for host_template in matched for template in host_template.templates.all()
        } - set(host.templates.all())
        # Hand hosts created by a template which no longer applies over to one which does
        reassign = host.host_template_id is not None and host.host_template_id not in {t.pk for t in matched}
        if not (groups or templates or reassign):
            return

        host.snapshot()
        if groups:
            host.groups.add(*groups)
        if templates:
            host.templates.add(*templates)
        if reassign:
            host.host_template = matched[0]
        # Saving marks the host as changed so it is pushed (M2M changes alone do not update last_updated)
        host.save()
        self.log.info(f'Updated host {host} from host templates {", ".join(str(t) for t in matched)}')

    #
    # Interface templates
    #

    def apply_interface_templates(self, servers):
        interface_templates = list(ZabbixInterfaceTemplate.objects.filter(enabled=True))
        active = {template.pk for template in interface_templates}
        matches = self.get_template_matches(interface_templates)

        # Discovered hosts are managed by Zabbix low-level discovery and are never pushed
        hosts = ZabbixHost.objects.filter(server__in=servers, discovered=False).prefetch_related('interfaces__snmp')
        for host in hosts:
            obj, matched = matches.get((host.assigned_object_type_id, host.assigned_object_id), (None, []))
            interfaces = list(host.interfaces.all())
            for template in matched:
                try:
                    self.apply_interface_template(host, obj, template, interfaces)
                except Exception as e:
                    self.log.error(f'Failed to apply interface template {template} to {host}: {e}')

            matched_ids = {template.pk for template in matched}
            for interface in interfaces.copy():
                if interface.interface_template_id in active and interface.interface_template_id not in matched_ids:
                    self.retire_interface(interface, interfaces)

    def apply_interface_template(self, host, obj, template, interfaces):
        values = desired_interface_values(template, obj)
        if values is None:
            self.log.debug(f'Not applying interface template {template} to {host}: no primary IP address/DNS name')
            return

        interface = next((i for i in interfaces if i.interface_template_id == template.pk), None)
        if interface is None:
            # An existing interface of the same type on the same address already satisfies the template
            if any(
                i.type == values['type'] and i.ip_id == values['ip'].pk and i.interface_template_id is None
                for i in interfaces
            ):
                return
            interface = ZabbixHostInterface(
                host=host,
                interface_template=template,
                main=not any(i.type == values['type'] and i.main for i in interfaces),
                **values,
            )
            interface.full_clean(validate_constraints=False)
            interface.save()
            interfaces.append(interface)
            self.log.info(f'Created interface {interface} from interface template {template}')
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
            self.log.info(f'Updated interface {interface} from interface template {template}')

        self.apply_snmp(interface, template)

    def apply_snmp(self, interface, template):
        try:
            snmp = interface.snmp
        except ZabbixHostInterfaceSNMP.DoesNotExist:
            snmp = None

        if template.type != ZabbixHostInterfaceTypeChoices.SNMP:
            if snmp is not None:
                snmp.delete()
            return

        values = desired_snmp_values(template)
        if snmp is None:
            snmp = ZabbixHostInterfaceSNMP(interface=interface)
        elif not snmp_differs(snmp, values):
            return
        else:
            snmp.snapshot()
        for field, value in values.items():
            setattr(snmp, field, value)
        snmp.full_clean(validate_constraints=False)
        snmp.save()

    def retire_interface(self, interface, interfaces):
        self.log.info(f'Deleting interface {interface}: it no longer matches interface template '
                      f'{interface.interface_template_id}')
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
