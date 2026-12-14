"""
Jobs which pull objects from Zabbix into NetBox.
"""
import logging

from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from dcim.models import Device, VirtualDeviceContext, VirtualChassis
from ipam.models import IPAddress
from netbox.jobs import JobRunner
from virtualization.models import VirtualMachine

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
from netbox_zabbix.jobs.common import get_zabbix_api, has_changes, job_event_tracking, pulling
from netbox_zabbix.jobs.mixins import JobInstanceMixin
from netbox_zabbix.jobs.sync_push import PushZabbixHostsMixin
from netbox_zabbix.models import (
    ZabbixHost,
    ZabbixHostGroup,
    ZabbixHostInterface,
    ZabbixHostInterfaceSNMP,
    ZabbixHostMacro,
    ZabbixProxy,
    ZabbixProxyGroup,
    ZabbixServer,
    ZabbixTemplate,
)

__all__ = (
    'SyncZabbixSyncMixin',
    'ManualSyncZabbixProxyGroups',
    'ManualSyncZabbixProxies',
    'ManualSyncZabbixHostGroups',
    'ManualSyncZabbixTemplates',
    'ManualSyncZabbixHost',
    'ManualSyncZabbixHostInterfaces',
    'SystemSyncZabbixProxyGroups',
    'SystemSyncZabbixProxies',
    'SystemSyncZabbixHostGroups',
    'SystemSyncZabbixTemplates',
    'SystemSyncZabbixHost',
    'SystemSyncZabbixHostInterface',
)

logger = logging.getLogger('netbox.plugins.netbox_zabbix')

DESCRIPTION_MAX_LENGTH = 200


def _zid(value):
    """
    Convert a Zabbix object ID to an integer, treating empty values and '0' as unset.
    """
    try:
        value = int(value)
    except (TypeError, ValueError):
        return None
    return value or None


class SyncZabbixSyncMixin:
    """
    Pull objects from Zabbix into NetBox.

    Objects are matched to existing NetBox objects by Zabbix ID (scoped to the Zabbix server), falling back to a
    name match for objects which are not yet linked to Zabbix. Objects linked to Zabbix which no longer exist in
    Zabbix are deleted.
    """

    @property
    def log(self):
        return getattr(self, 'logger', logger)

    #
    # Scope
    #

    def get_servers(self, servers=None):
        if servers is None:
            servers = ZabbixServer.objects.all()
        enabled = []
        for server in servers:
            if not server.enabled:
                self.log.info(f'Skipping disabled Zabbix server {server}')
                continue
            enabled.append(server)
        return enabled

    def resolve_scope(self, model):
        """
        Determine the servers and the single object (if any) to synchronize, based on the object the job is bound to.
        """
        instance = self.get_instance() if hasattr(self, 'get_instance') else None
        if isinstance(instance, ZabbixServer):
            return [instance], None
        if instance is not None and isinstance(instance, model):
            if isinstance(instance, ZabbixHostInterface):
                return [instance.host.server], instance
            return [instance.server], instance
        return None, None

    @staticmethod
    def fetch(api, model, params=None):
        query = dict(model.get_query_flags())
        query.update(params or {})
        return getattr(api, model.get_api_name()).get(**query)

    #
    # Generic sync
    #

    def sync(self, model, servers=None):
        """
        Pull all objects of the given model from each enabled Zabbix server.
        """
        scope_servers, single = self.resolve_scope(model)
        for server in self.get_servers(scope_servers or servers):
            params = {}
            if single is not None:
                if single.zid is None:
                    self.log.warning(f'{single} is not linked to a Zabbix object; skipping')
                    continue
                params[f'{model.get_zid_field_name()}s'] = [single.zid]
            try:
                entries = self.fetch(get_zabbix_api(server), model, params)
            except Exception as e:
                self.log.error(
                    f'Failed to fetch {model._meta.verbose_name_plural} from Zabbix server {server}: {e}'
                )
                continue
            self.sync_entries(model, server, entries, delete=single is None)

    def sync_entries(self, model, server, entries, delete=True, skip=None, delete_scope=None):
        """
        Synchronize a list of Zabbix API entries for a single server.

        Args:
            model: The NetBox model being synchronized
            server: The ZabbixServer the entries were retrieved from
            entries: The objects returned by the Zabbix API
            delete: Delete NetBox objects linked to Zabbix objects which were not returned
            skip: Optional callable; objects for which it returns True are not modified (pending local changes)
            delete_scope: Optional queryset limiting which objects are candidates for deletion
        """
        key_field = model.get_zid_field_name()
        zids = {zid for entry in entries if (zid := _zid(entry.get(key_field)))}
        queryset = model.objects.filter(**model.get_server_filter(server))

        with pulling():
            for entry in entries:
                try:
                    with transaction.atomic():
                        self.sync_entry(model, server, entry, queryset, zids, skip)
                except Exception as e:
                    self.log.error(
                        f'Failed to sync {model._meta.verbose_name} {entry.get(key_field)} '
                        f'from Zabbix server {server}: {e}'
                    )

            if delete:
                scope = delete_scope if delete_scope is not None else queryset
                for obj in scope.filter(zid__isnull=False).exclude(zid__in=zids):
                    self.log.info(
                        f'Deleting {model._meta.verbose_name} {obj}: no longer present on Zabbix server {server}'
                    )
                    obj.delete()

    def find_existing(self, model, entry, queryset, zid, zids):
        item = queryset.filter(zid=zid).first()
        if item is not None:
            return item

        # Fall back to matching by name objects which are not linked to a (current) Zabbix object
        name_filter = model.get_name_filter(entry)
        if name_filter is None:
            return None
        candidates = list(
            queryset.filter(name_filter)
            .filter(Q(zid__isnull=True) | ~Q(zid__in=zids))
            .distinct()[:2]
        )
        if len(candidates) > 1:
            raise ValueError(f'Multiple {model._meta.verbose_name_plural} match {entry.get(model.get_name_field_name())}')
        return candidates[0] if candidates else None

    def sync_entry(self, model, server, entry, queryset, zids, skip=None):
        key_field = model.get_zid_field_name()
        zid = _zid(entry.get(key_field))
        if zid is None:
            return None

        item = self.find_existing(model, entry, queryset, zid, zids)
        created = item is None
        if created:
            item = model.instantiate(server, entry, key_field)
            if item is None:
                return None
            if skip and skip(item):
                return None
        elif skip and skip(item):
            if item.zid != zid:
                model.objects.filter(pk=item.pk).update(zid=zid)
            self.log.info(f'{item} has pending changes in NetBox; not updating from Zabbix')
            return item
        else:
            item.snapshot()

        item.zid = zid
        if self.apply_entry(item, entry, server) is False:
            return None

        if created or has_changes(item):
            item.full_clean()
            item.save()
            self.log.info(f'{item} {"created" if created else "updated"} from Zabbix server {server}')
        self.apply_related(item, entry, server)
        return item

    def apply_entry(self, item, entry, server):
        handler = getattr(self, f'apply_{item._meta.model_name}', None)
        if handler is not None:
            return handler(item, entry, server)

    def apply_related(self, item, entry, server):
        handler = getattr(self, f'apply_{item._meta.model_name}_related', None)
        if handler is not None:
            handler(item, entry, server)

    @staticmethod
    def set_description(item, entry):
        description = entry.get('description') or ''
        if len(description) > DESCRIPTION_MAX_LENGTH:
            item.description = description[:DESCRIPTION_MAX_LENGTH]
            item.comments = description
        else:
            item.description = description

    #
    # Per-model field mapping
    #

    def apply_zabbixproxygroup(self, item, entry, server):
        item.name = entry.get('name')
        self.set_description(item, entry)

    def apply_zabbixproxy(self, item, entry, server):
        item.name = entry.get('name') or entry.get('host')
        self.set_description(item, entry)
        group_id = _zid(entry.get('proxy_groupid'))
        item.group = (
            ZabbixProxyGroup.objects.filter(server=server, zid=group_id).first()
            if group_id
            else None
        )

    def apply_zabbixtemplate(self, item, entry, server):
        item.name = entry.get('name')
        self.set_description(item, entry)

    def apply_zabbixhostgroup(self, item, entry, server):
        item.name = entry.get('name')

    def apply_zabbixhost(self, item, entry, server):
        if not item.assigned_object_id:
            assigned_object = self.find_assigned_object(server, entry)
            if assigned_object is None:
                self.log.warning(
                    f"No device, virtual device context, virtual chassis or virtual machine found for Zabbix host "
                    f"{entry.get('host')}"
                )
                return False
            item.assigned_object = assigned_object

        if status := ZabbixHostStatusChoices.from_zabbix(entry.get('status')):
            item.status = status
        if 'flags' in entry:
            item.discovered = str(entry.get('flags')) == ZABBIX_HOST_FLAG_DISCOVERED
        self.set_description(item, entry)

        item.proxy = None
        item.proxy_group = None
        if 'monitored_by' in entry:
            monitored_by = str(entry.get('monitored_by'))
            if monitored_by == '1':
                item.proxy = ZabbixProxy.objects.filter(server=server, zid=_zid(entry.get('proxyid'))).first()
            elif monitored_by == '2':
                item.proxy_group = ZabbixProxyGroup.objects.filter(
                    server=server, zid=_zid(entry.get('proxy_groupid'))
                ).first()
        elif proxy_id := _zid(entry.get('proxy_hostid')):
            # Zabbix < 7.0
            item.proxy = ZabbixProxy.objects.filter(server=server, zid=proxy_id).first()

    def apply_zabbixhost_related(self, item, entry, server):
        group_ids = [_zid(group.get('groupid')) for group in entry.get('hostgroups', [])]
        template_ids = [_zid(template.get('templateid')) for template in entry.get('parentTemplates', [])]
        item.groups.set(ZabbixHostGroup.objects.filter(server=server, zid__in=group_ids))
        item.templates.set(ZabbixTemplate.objects.filter(server=server, zid__in=template_ids))

    def find_assigned_object(self, server, entry):
        """
        Locate the NetBox object represented by a Zabbix host, ignoring objects already assigned to another host on
        the same Zabbix server.
        """
        name = entry.get('host')
        name_filter = Q(name=name) | Q(custom_field_data__zabbix_hostid=entry.get('hostid'))
        hosts = ZabbixHost.objects.filter(server=server)
        for model in (Device, VirtualDeviceContext, VirtualChassis, VirtualMachine):
            assigned = hosts.filter(
                assigned_object_type=ContentType.objects.get_for_model(model)
            ).values_list('assigned_object_id', flat=True)
            matches = list(model.objects.filter(name_filter).exclude(pk__in=assigned)[:2])
            if len(matches) > 1:
                self.log.warning(f'Multiple {model._meta.verbose_name_plural} named {name}; skipping')
                return None
            if matches:
                return matches[0]
        return None

    def apply_zabbixhostinterface(self, item, entry, server):
        item.type = ZabbixHostInterfaceTypeChoices.from_zabbix(entry.get('type'))
        item.main = str(entry.get('main')) == '1'
        use_ip = str(entry.get('useip', '1')) == '1'
        item.connection = (
            ZabbixHostInterfaceConnectionChoices.IP if use_ip else ZabbixHostInterfaceConnectionChoices.DNS
        )
        item.dns = entry.get('dns') or None
        port = entry.get('port')
        item.port = str(port) if port not in (None, '') else None

        address = entry.get('ip')
        item.ip = self.find_ip_address(item.host, address) if address else None
        if use_ip and item.ip is None:
            self.log.warning(
                f'IP address {address} of Zabbix interface {entry.get("interfaceid")} ({item.host}) was not found in '
                f'NetBox; skipping'
            )
            return False

    def find_ip_address(self, host, address):
        candidates = IPAddress.objects.filter(address__net_host=address)
        if len(candidates) <= 1:
            return candidates.first()

        # Prefer the IP address assigned to the host's device or virtual machine
        assigned_object = host.assigned_object
        narrowed = IPAddress.objects.none()
        if isinstance(assigned_object, Device):
            narrowed = candidates.filter(interface__device=assigned_object)
        elif isinstance(assigned_object, VirtualDeviceContext):
            narrowed = candidates.filter(interface__device=assigned_object.device)
        elif isinstance(assigned_object, VirtualChassis):
            narrowed = candidates.filter(interface__device__virtual_chassis=assigned_object)
        elif isinstance(assigned_object, VirtualMachine):
            narrowed = candidates.filter(vminterface__virtual_machine=assigned_object)
        if ip := narrowed.first():
            return ip
        self.log.warning(f'Multiple IP addresses match {address} for {host}; unable to determine which to use')
        return None

    def apply_zabbixhostinterface_related(self, item, entry, server):
        if item.type != ZabbixHostInterfaceTypeChoices.SNMP:
            ZabbixHostInterfaceSNMP.objects.filter(interface=item).delete()
            return

        details = entry.get('details') or {}
        try:
            snmp = ZabbixHostInterfaceSNMP.objects.get(interface=item)
            snmp.snapshot()
        except ZabbixHostInterfaceSNMP.DoesNotExist:
            snmp = ZabbixHostInterfaceSNMP(interface=item)

        self.apply_snmp_details(snmp, details)
        if snmp.pk is None or has_changes(snmp):
            snmp.full_clean()
            snmp.save()

    def apply_zabbixhostmacro(self, item, entry, server):
        item.macro = entry.get('macro')
        item.type = ZabbixHostMacroTypeChoices.from_zabbix(entry.get('type')) or ZabbixHostMacroTypeChoices.TEXT
        # The values of secret macros are not returned by the API; keep the existing value
        if 'value' in entry:
            item.value = entry.get('value') or ''
        self.set_description(item, entry)

    @staticmethod
    def apply_snmp_details(snmp, details):
        version = (
            ZabbixHostInterfaceSNMPVersionChoices.from_zabbix(details.get('version'))
            or ZabbixHostInterfaceSNMPVersionChoices.V2
        )
        snmp.version = version
        snmp.bulk = str(details.get('bulk', '1')) == '1'
        if details.get('max_repetitions') not in (None, ''):
            snmp.max_repetitions = int(details['max_repetitions'])

        if version != ZabbixHostInterfaceSNMPVersionChoices.V3:
            snmp.community = details.get('community') or None
            snmp.context_name = None
            snmp.security_name = None
            snmp.security_level = None
            snmp.auth_protocol = snmp.auth_passphrase = None
            snmp.priv_protocol = snmp.priv_passphrase = None
            return

        snmp.community = None
        snmp.context_name = details.get('contextname') or None
        snmp.security_name = details.get('securityname') or None
        level = (
            ZabbixHostInterfaceSNMPSecurityChoices.from_zabbix(details.get('securitylevel'))
            or ZabbixHostInterfaceSNMPSecurityChoices.NANP
        )
        snmp.security_level = level

        if level == ZabbixHostInterfaceSNMPSecurityChoices.NANP:
            snmp.auth_protocol = snmp.auth_passphrase = None
        else:
            snmp.auth_protocol = ZabbixHostInterfaceSNMPAuthProtocolChoices.from_zabbix(details.get('authprotocol'))
            # Passphrases may not be returned by the API; keep the existing value unless a new one is provided
            if details.get('authpassphrase'):
                snmp.auth_passphrase = details['authpassphrase']

        if level == ZabbixHostInterfaceSNMPSecurityChoices.AP:
            snmp.priv_protocol = ZabbixHostInterfaceSNMPPrivacyProtocolChoices.from_zabbix(details.get('privprotocol'))
            if details.get('privpassphrase'):
                snmp.priv_passphrase = details['privpassphrase']
        else:
            snmp.priv_protocol = snmp.priv_passphrase = None

    #
    # Hosts & interfaces
    #

    def pull_hosts(self, servers=None):
        """
        Pull hosts, their interfaces and their macros. Hosts with pending changes in NetBox (see
        ZabbixHost.pending_changes_q) are not modified; they are pushed to Zabbix instead. Discovered hosts never have
        pending changes, so they are always overwritten with the state in Zabbix.
        """
        scope_servers, single = self.resolve_scope(ZabbixHost)
        for server in self.get_servers(scope_servers or servers):
            params = {}
            if single is not None:
                if single.zid is None:
                    self.log.warning(f'{single} is not linked to a Zabbix host; skipping')
                    continue
                params = {'hostids': [single.zid]}
            try:
                api = get_zabbix_api(server)
                hosts = self.fetch(api, ZabbixHost, params)
                interfaces = self.fetch(api, ZabbixHostInterface, params)
                # Without host IDs, usermacro.get returns the macros of templates as well
                host_ids = [entry['hostid'] for entry in hosts if entry.get('hostid')]
                macros = self.fetch(api, ZabbixHostMacro, {'hostids': host_ids}) if host_ids else []
            except Exception as e:
                self.log.error(f'Failed to fetch hosts from Zabbix server {server}: {e}')
                continue

            pending = set(
                ZabbixHost.objects.filter(server=server)
                .filter(ZabbixHost.pending_changes_q())
                .values_list('pk', flat=True)
            )

            self.sync_entries(
                ZabbixHost,
                server,
                hosts,
                delete=single is None,
                skip=lambda host: host.pk in pending,
            )
            self.sync_entries(
                ZabbixHostInterface,
                server,
                interfaces,
                skip=lambda interface: interface.host_id in pending,
                delete_scope=ZabbixHostInterface.objects.filter(host=single) if single is not None else None,
            )
            self.sync_entries(
                ZabbixHostMacro,
                server,
                macros,
                skip=lambda macro: macro.host_id in pending,
                delete_scope=(
                    ZabbixHostMacro.objects.filter(host=single) if single is not None
                    else ZabbixHostMacro.objects.filter(host__server=server).exclude(host_id__in=pending)
                ),
            )

            synced = ZabbixHost.objects.filter(server=server, zid__isnull=False).exclude(pk__in=pending)
            if single is not None:
                synced = synced.filter(pk=single.pk)
            synced.update(last_synced=timezone.now())

    def pull_interfaces(self, servers=None):
        """
        Pull host interfaces only. Interfaces of hosts with pending changes in NetBox are not modified.
        """
        for server in self.get_servers(servers):
            try:
                interfaces = self.fetch(get_zabbix_api(server), ZabbixHostInterface)
            except Exception as e:
                self.log.error(f'Failed to fetch host interfaces from Zabbix server {server}: {e}')
                continue

            pending = set(
                ZabbixHost.objects.filter(server=server)
                .filter(ZabbixHost.pending_changes_q())
                .values_list('pk', flat=True)
            )
            self.sync_entries(
                ZabbixHostInterface,
                server,
                interfaces,
                skip=lambda interface: interface.host_id in pending,
                delete_scope=ZabbixHostInterface.objects.filter(host__server=server).exclude(host_id__in=pending),
            )


#
# Manual sync jobs
#

class ManualSyncZabbixProxyGroups(SyncZabbixSyncMixin, JobInstanceMixin, JobRunner):
    class Meta:
        name = 'Manual Sync Zabbix Proxy Groups'
        description = 'Manually synchronize Zabbix Proxy Groups from Zabbix servers'

    def run(self, *args, **kwargs):
        with job_event_tracking(self.job):
            self.sync(model=ZabbixProxyGroup)


class ManualSyncZabbixProxies(SyncZabbixSyncMixin, JobInstanceMixin, JobRunner):
    class Meta:
        name = 'Manual Sync Zabbix Proxies'
        description = 'Manually synchronize Zabbix Proxies from Zabbix servers'

    def run(self, *args, **kwargs):
        with job_event_tracking(self.job):
            self.sync(model=ZabbixProxy)


class ManualSyncZabbixHostGroups(SyncZabbixSyncMixin, JobInstanceMixin, JobRunner):
    class Meta:
        name = 'Manual Sync Zabbix Host Groups'
        description = 'Manually synchronize Zabbix Host Groups from Zabbix servers'

    def run(self, *args, **kwargs):
        with job_event_tracking(self.job):
            self.sync(model=ZabbixHostGroup)


class ManualSyncZabbixTemplates(SyncZabbixSyncMixin, JobInstanceMixin, JobRunner):
    class Meta:
        name = 'Manual Sync Zabbix Templates'
        description = 'Manually synchronize Zabbix Templates from Zabbix servers'

    def run(self, *args, **kwargs):
        with job_event_tracking(self.job):
            self.sync(model=ZabbixTemplate)


class ManualSyncZabbixHost(PushZabbixHostsMixin, SyncZabbixSyncMixin, JobInstanceMixin, JobRunner):
    class Meta:
        name = 'Manual Sync Zabbix Hosts'
        description = 'Push hosts with pending changes to Zabbix, then pull hosts and their interfaces from Zabbix'

    def run(self, *args, **kwargs):
        with job_event_tracking(self.job):
            self.push_hosts()
            self.pull_hosts()


class ManualSyncZabbixHostInterfaces(SyncZabbixSyncMixin, JobInstanceMixin, JobRunner):
    class Meta:
        name = 'Manual Sync Zabbix Host Interfaces'
        description = 'Manually synchronize Zabbix Host Interfaces from Zabbix servers'

    def run(self, *args, **kwargs):
        with job_event_tracking(self.job):
            self.pull_interfaces()


#
# Deprecated system jobs
#

class _RetiredSystemJob(JobRunner):
    """
    Placeholder for system jobs replaced by SystemSyncZabbix. Any previously scheduled instance completes without
    doing anything and is not rescheduled.
    """

    def run(self, *args, **kwargs):
        self.logger.warning(f'{self.name} has been replaced by SystemSyncZabbix and will not be rescheduled')
        self.job.interval = None


class SystemSyncZabbixProxyGroups(_RetiredSystemJob):
    pass


class SystemSyncZabbixProxies(_RetiredSystemJob):
    pass


class SystemSyncZabbixHostGroups(_RetiredSystemJob):
    pass


class SystemSyncZabbixTemplates(_RetiredSystemJob):
    pass


class SystemSyncZabbixHost(_RetiredSystemJob):
    pass


class SystemSyncZabbixHostInterface(_RetiredSystemJob):
    pass
