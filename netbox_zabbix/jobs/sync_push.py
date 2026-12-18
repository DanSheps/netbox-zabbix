"""
Jobs which push hosts defined in NetBox to Zabbix.

The ZabbixHost, ZabbixHostInterface, ZabbixHostInterfaceSNMP and ZabbixHostMacro models are the source of truth for the
push: any host modified in NetBox since it was last synchronized (see ZabbixHost.pending_changes_q) is created or
updated in Zabbix. Discovered hosts (created in Zabbix from a host prototype) are managed by Zabbix low-level discovery:
only their macros, which Zabbix permits changing, are pushed.
"""

import logging
from collections import defaultdict

from django.utils import timezone

from netbox.jobs import JobRunner

from netbox_zabbix.choices.zabbix import (
    ZabbixHostInterfaceConnectionChoices,
    ZabbixHostInterfaceSNMPAuthProtocolChoices,
    ZabbixHostInterfaceSNMPPrivacyProtocolChoices,
    ZabbixHostInterfaceSNMPSecurityChoices,
    ZabbixHostInterfaceSNMPVersionChoices,
    ZabbixHostInterfaceTypeChoices,
    ZabbixHostMacroTypeChoices,
    ZabbixHostStatusChoices,
)
from netbox_zabbix.constants import ZABBIX_HOST_FLAG_DISCOVERED
from netbox_zabbix.jobs.common import get_zabbix_api, job_event_tracking, pop_deferred_deletions
from netbox_zabbix.jobs.mixins import JobInstanceMixin
from netbox_zabbix.models import (
    ZabbixHost,
    ZabbixHostInterface,
    ZabbixHostInterfaceSNMP,
    ZabbixHostMacro,
    ZabbixServer,
)

__all__ = (
    'DeleteZabbixObject',
    'ManualPushZabbixHosts',
    'PushZabbixHostsMixin',
    'delete_zabbix_object',
)

logger = logging.getLogger('netbox.plugins.netbox_zabbix')

# Zabbix rejects a full host update for a host created by low-level discovery
DISCOVERED_HOST_UPDATE_ERROR = 'Cannot update "host" for a discovered host'
# Zabbix rejects a host update in which two interfaces of the same type are both default
DUPLICATE_DEFAULT_INTERFACE_ERROR = 'Host cannot have more than one default interface of the same type'

DEFAULT_PORTS = {
    ZabbixHostInterfaceTypeChoices.AGENT: '10050',
    ZabbixHostInterfaceTypeChoices.SNMP: '161',
    ZabbixHostInterfaceTypeChoices.IPMI: '623',
    ZabbixHostInterfaceTypeChoices.JMX: '12345',
}

DEFAULT_SNMP_DETAILS = {
    'version': '2',
    'bulk': '1',
    'community': '{$SNMP_COMMUNITY}',
}

# Parameter of the Zabbix API get method which selects objects by ID, keyed by API name
DELETE_ID_PARAMETERS = {
    'host': 'hostids',
    'hostinterface': 'interfaceids',
    'usermacro': 'hostmacroids',
}


def delete_zabbix_object(server, api_name, zid, log=logger):
    """
    Delete an object from Zabbix (if it still exists).
    """
    if api_name not in DELETE_ID_PARAMETERS:
        raise ValueError(f'Unsupported Zabbix object type: {api_name}')
    api = get_zabbix_api(server)
    endpoint = getattr(api, api_name)
    existing = endpoint.get(**{DELETE_ID_PARAMETERS[api_name]: [str(zid)], 'output': 'extend'})
    if not existing:
        log.info(f'{api_name} {zid} no longer exists on Zabbix server {server}')
        return
    if api_name == 'hostinterface':
        # Zabbix 8.0 removed hostinterface.delete; replace the host's interfaces with all but this one instead
        hostid = str(existing[0]['hostid'])
        remaining = [
            {'interfaceid': str(entry['interfaceid'])}
            for entry in api.hostinterface.get(hostids=[hostid], output=['interfaceid'])
            if str(entry['interfaceid']) != str(zid)
        ]
        api.host.update(hostid=hostid, interfaces=remaining)
    else:
        endpoint.delete(str(zid))
    log.info(f'Deleted {api_name} {zid} from Zabbix server {server}')


class PushZabbixHostsMixin:
    @property
    def log(self):
        return getattr(self, 'logger', logger)

    def get_pending_hosts(self, servers=None, force=None):
        """
        Return hosts to push, grouped by server. If `force` is a ZabbixHost, only that host is pushed, regardless of
        whether it has pending changes. Only the macros of discovered hosts are pushed.
        """
        if force is not None:
            queryset = ZabbixHost.objects.filter(pk=force.pk)
        else:
            queryset = ZabbixHost.objects.filter(ZabbixHost.pending_changes_q()).distinct()
            if servers is not None:
                queryset = queryset.filter(server__in=servers)

        grouped = defaultdict(list)
        for host in queryset.select_related('server', 'proxy', 'proxy_group'):
            grouped[host.server].append(host)
        return grouped

    def apply_deletions(self):
        """
        Apply deletions collected by a deferred_deletions() block, so that they are not pulled back from Zabbix.
        """
        for server_id, api_name, zid in pop_deferred_deletions():
            server = ZabbixServer.objects.filter(pk=server_id, enabled=True).first()
            if server is None:
                continue
            try:
                delete_zabbix_object(server, api_name, zid, self.log)
            except Exception as e:
                self.log.error(f'Failed to delete {api_name} {zid} from Zabbix server {server}: {e}')

    def push_hosts(self, servers=None, hosts=None):
        """
        Push hosts with pending changes. `hosts` optionally limits the push to the given hosts (pending or not).
        """
        self.apply_deletions()
        instance = self.get_instance() if hasattr(self, 'get_instance') else None
        if isinstance(instance, ZabbixServer):
            servers = [instance]
        force = instance if isinstance(instance, ZabbixHost) else None

        if hosts is not None:
            grouped = defaultdict(list)
            for host in ZabbixHost.objects.filter(pk__in=[h.pk for h in hosts]).select_related(
                'server', 'proxy', 'proxy_group'
            ):
                grouped[host.server].append(host)
        else:
            grouped = self.get_pending_hosts(servers, force)

        for server, hosts in grouped.items():
            if not server.enabled:
                self.log.info(f'Skipping disabled Zabbix server {server}')
                continue
            try:
                api = get_zabbix_api(server)
            except Exception as e:
                self.log.error(f'Failed to connect to Zabbix server {server}: {e}')
                continue
            for host in hosts:
                try:
                    self.push_host(api, host)
                except Exception as e:
                    self.log.error(f'Failed to push {host} to Zabbix server {server}: {e}')

    #
    # Payloads
    #

    @staticmethod
    def build_host(host):
        assigned_object = host.assigned_object
        description = host.description or ''
        if host.comments and description and host.comments.startswith(description):
            # Descriptions longer than NetBox allows are stored in full in the comments when pulled
            description = host.comments

        groups = [{'groupid': str(group.zid)} for group in host.groups.filter(zid__isnull=False)]
        if not groups:
            raise ValueError('at least one host group linked to Zabbix is required')

        data = {
            'host': assigned_object.name,
            'status': ZabbixHostStatusChoices.to_zabbix(host.status) or '0',
            'description': description,
            'groups': groups,
            'templates': [{'templateid': str(template.zid)} for template in host.templates.filter(zid__isnull=False)],
        }
        if host.proxy and host.proxy.zid:
            data.update({'monitored_by': '1', 'proxyid': str(host.proxy.zid)})
        elif host.proxy_group and host.proxy_group.zid:
            data.update({'monitored_by': '2', 'proxy_groupid': str(host.proxy_group.zid)})
        else:
            data['monitored_by'] = '0'
        return data

    @classmethod
    def build_interface(cls, interface):
        data = {
            'type': ZabbixHostInterfaceTypeChoices.to_zabbix(interface.type),
            'main': '1' if interface.main else '0',
            'useip': '1' if interface.connection == ZabbixHostInterfaceConnectionChoices.IP else '0',
            'ip': str(interface.ip.address.ip) if interface.ip else '',
            'dns': interface.dns or '',
            'port': interface.port or DEFAULT_PORTS.get(interface.type, ''),
        }
        if interface.type == ZabbixHostInterfaceTypeChoices.SNMP:
            data['details'] = cls.build_snmp_details(interface)
        return data

    @staticmethod
    def build_macro(macro):
        description = macro.description or ''
        if macro.comments and description and macro.comments.startswith(description):
            description = macro.comments
        data = {
            'macro': macro.macro,
            'type': ZabbixHostMacroTypeChoices.to_zabbix(macro.type) or '0',
            'description': description,
        }
        # Zabbix does not return the values of secret macros; leave them unchanged unless a value is set in NetBox
        if macro.value or macro.type != ZabbixHostMacroTypeChoices.SECRET:
            data['value'] = macro.value or ''
        return data

    @staticmethod
    def build_snmp_details(interface):
        try:
            snmp = interface.snmp
        except ZabbixHostInterfaceSNMP.DoesNotExist:
            return dict(DEFAULT_SNMP_DETAILS)

        details = {
            'version': ZabbixHostInterfaceSNMPVersionChoices.to_zabbix(snmp.version),
            'bulk': '1' if snmp.bulk else '0',
            'max_repetitions': str(snmp.max_repetitions),
        }
        if snmp.version != ZabbixHostInterfaceSNMPVersionChoices.V3:
            details['community'] = snmp.community or DEFAULT_SNMP_DETAILS['community']
            return details

        level = snmp.security_level or ZabbixHostInterfaceSNMPSecurityChoices.NANP
        details.update(
            {
                'securityname': snmp.security_name or '',
                'contextname': snmp.context_name or '',
                'securitylevel': ZabbixHostInterfaceSNMPSecurityChoices.to_zabbix(level),
            }
        )
        if level != ZabbixHostInterfaceSNMPSecurityChoices.NANP:
            details['authprotocol'] = ZabbixHostInterfaceSNMPAuthProtocolChoices.to_zabbix(snmp.auth_protocol)
            if snmp.auth_passphrase:
                details['authpassphrase'] = snmp.auth_passphrase
        if level == ZabbixHostInterfaceSNMPSecurityChoices.AP:
            details['privprotocol'] = ZabbixHostInterfaceSNMPPrivacyProtocolChoices.to_zabbix(snmp.priv_protocol)
            if snmp.priv_passphrase:
                details['privpassphrase'] = snmp.priv_passphrase
        return details

    #
    # Push
    #

    def push_host(self, api, host: ZabbixHost):
        if host.discovered:
            self.push_discovered_host(api, host)
            return
        if host.assigned_object is None:
            self.log.warning(f'{host} has no assigned object; skipping')
            return

        data = self.build_host(host)
        interfaces = list(host.interfaces.select_related('ip', 'snmp'))

        if host.zid is None:
            # Adopt an existing Zabbix host with the same name rather than failing to create a duplicate
            existing = api.host.get(filter={'host': data['host']}, output=['hostid', 'flags'])
            if existing:
                host.zid = int(existing[0]['hostid'])
                host.discovered = str(existing[0].get('flags')) == ZABBIX_HOST_FLAG_DISCOVERED
                ZabbixHost.objects.filter(pk=host.pk).update(zid=host.zid, discovered=host.discovered)
                self.log.info(f'Linked {host} to existing Zabbix host {host.zid}')
                if host.discovered:
                    self.push_discovered_host(api, host)
                    return

        if host.zid is None:
            payloads = [self.build_interface(interface) for interface in interfaces]
            result = api.host.create(interfaces=payloads, **data)
            host.zid = int(result['hostids'][0])
            ZabbixHost.objects.filter(pk=host.pk).update(zid=host.zid)
            self.link_interfaces(api, host, interfaces)
            self.push_macros(api, host)
            self.log.info(f'Created {host} in Zabbix (host ID {host.zid})')
        else:
            try:
                api.host.update(hostid=str(host.zid), **data)
            except Exception as e:
                if DISCOVERED_HOST_UPDATE_ERROR not in str(e):
                    raise
                # Zabbix re ports the host as discovered: treat it as one and push only its macros
                host.discovered = True
                host.full_clean()
                host.save()
                ZabbixHost.objects.filter(pk=host.pk).update(discovered=True)
                self.log.info(f'{host} is a discovered host in Zabbix; updating its macros only')
                self.push_discovered_host(api, host)
                return
            self.push_interfaces(api, host, interfaces)
            self.push_macros(api, host)
            self.log.info(f'Updated {host} in Zabbix (host ID {host.zid})')

        ZabbixHost.objects.filter(pk=host.pk).update(last_synced=timezone.now())

    def push_discovered_host(self, api, host):
        """
        Push only the macros of a discovered host. Zabbix low-level discovery manages its other properties.
        """
        if host.zid is None:
            self.log.warning(f'{host} is a discovered host which is not linked to Zabbix; skipping')
            return
        self.push_macros(api, host)
        ZabbixHost.objects.filter(pk=host.pk).update(last_synced=timezone.now())
        self.log.info(f'Updated the macros of discovered host {host} in Zabbix (host ID {host.zid})')

    def push_interfaces(self, api, host, interfaces):
        """
        Replace the host's interfaces using host.update, as Zabbix 8.0 removed the hostinterface write methods.
        Interfaces which exist in Zabbix but are not tracked in NetBox are preserved unchanged.
        """
        remote = {
            int(entry['interfaceid']): entry
            for entry in api.hostinterface.get(hostids=[str(host.zid)], output='extend')
        }
        payloads = []
        main_types = set()
        for interface in interfaces:
            data = self.build_interface(interface)
            if interface.zid in remote:
                data['interfaceid'] = str(interface.zid)
            else:
                interface.zid = None
            if data['main'] == '1':
                main_types.add(str(data['type']))
            payloads.append(data)

        tracked = {interface.zid for interface in interfaces if interface.zid is not None}
        for zid, entry in remote.items():
            if zid in tracked:
                continue
            data = {'interfaceid': str(zid)}
            # Zabbix allows only one default interface per type
            if str(entry.get('main')) == '1' and str(entry.get('type')) in main_types:
                data['main'] = '0'
            payloads.append(data)

        if not payloads:
            return
        try:
            api.host.update(hostid=str(host.zid), interfaces=payloads)
        except Exception as e:
            if DUPLICATE_DEFAULT_INTERFACE_ERROR not in str(e):
                self.log.error(f'{DUPLICATE_DEFAULT_INTERFACE_ERROR}::{e}')
                raise
            # Zabbix already holds a default interface of this type; leave interfaces as they are
            self.log.warning(f'Skipped interface sync for {host}: {e}')
            return
        self.link_interfaces(api, host, [i for i in interfaces if i.zid is None], known=remote.keys())

    def push_macros(self, api, host):
        macros = list(host.macros.all())
        if not macros:
            return
        remote = {
            int(entry['hostmacroid']): entry for entry in api.usermacro.get(hostids=[str(host.zid)], output='extend')
        }
        by_name = {entry['macro']: entry for entry in remote.values()}
        for macro in macros:
            data = self.build_macro(macro)
            entry = remote.get(macro.zid) if macro.zid else None
            if entry is None and macro.macro in by_name:
                # Link to an existing Zabbix macro of the same name rather than failing to create a duplicate
                entry = by_name[macro.macro]
                macro.zid = int(entry['hostmacroid'])
                ZabbixHostMacro.objects.filter(pk=macro.pk).update(zid=macro.zid)
            if entry is not None:
                if any(str(entry.get(key, '')) != str(value) for key, value in data.items()):
                    api.usermacro.update(hostmacroid=str(macro.zid), **data)
            else:
                result = api.usermacro.create(hostid=str(host.zid), **data)
                macro.zid = int(result['hostmacroids'][0])
                ZabbixHostMacro.objects.filter(pk=macro.pk).update(zid=macro.zid)

    def link_interfaces(self, api, host, interfaces, known=()):
        """
        Record the Zabbix IDs of newly created interfaces. Zabbix interfaces with IDs in `known` are not matched.
        """
        if not interfaces:
            return
        known = {int(zid) for zid in known}
        remote = api.hostinterface.get(hostids=[str(host.zid)], output='extend')
        unmatched = [entry for entry in remote if int(entry['interfaceid']) not in known]
        for interface in interfaces:
            data = self.build_interface(interface)
            for entry in unmatched:
                if all(
                    str(entry.get(key, '')) == str(data[key]) for key in ('type', 'main', 'useip', 'ip', 'dns', 'port')
                ):
                    interface.zid = int(entry['interfaceid'])
                    ZabbixHostInterface.objects.filter(pk=interface.pk).update(zid=interface.zid)
                    unmatched.remove(entry)
                    break
            else:
                self.log.warning(f'Unable to determine the Zabbix ID of interface {interface}')


class ManualPushZabbixHosts(PushZabbixHostsMixin, JobInstanceMixin, JobRunner):
    class Meta:
        name = 'Manual Push Zabbix Hosts'
        description = 'Push hosts with pending changes in NetBox to Zabbix'

    def run(self, *args, **kwargs):
        with job_event_tracking(self.job):
            self.push_hosts()


class DeleteZabbixObject(JobRunner):
    """
    Delete a host, host interface or host macro from Zabbix after it has been deleted in NetBox.
    """

    class Meta:
        name = 'Delete Zabbix Object'

    def run(self, server_id, api_name, zid, *args, **kwargs):
        if api_name not in DELETE_ID_PARAMETERS:
            raise ValueError(f'Unsupported Zabbix object type: {api_name}')

        server = ZabbixServer.objects.filter(pk=server_id).first()
        if server is None or not server.enabled:
            self.logger.info(
                f'Zabbix server {server_id} no longer exists or is disabled; not deleting {api_name} {zid}'
            )
            return
        delete_zabbix_object(server, api_name, zid, self.logger)
