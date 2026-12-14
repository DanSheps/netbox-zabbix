import django_tables2 as tables
from django.utils.translation import gettext_lazy as _

from netbox.tables import NetBoxTable, PrimaryModelTable, columns

from netbox_zabbix.models import (
    ZabbixHostGroup,
    ZabbixHost,
    ZabbixHostInterface,
    ZabbixHostTemplate,
    ZabbixInterfaceTemplate,
)
from netbox_zabbix.tables.zabbix._base import ZabbixMixin

__all__ = (
    'ZabbixHostGroupTable',
    'ZabbixHostTable',
    'ZabbixHostInterfaceTable',
    'ZabbixInterfaceTemplateTable',
    'ZabbixManagedHostTemplateTable',
)


class ZabbixHostGroupTable(ZabbixMixin, PrimaryModelTable):
    server = tables.Column(
        linkify=True,
        verbose_name=_('Server'),
    )

    class Meta(NetBoxTable.Meta):
        model = ZabbixHostGroup
        fields = (
            'pk',
            'id',
            'zid',
            'server',
            'name',
        )
        default_columns = (
            'pk',
            'id',
            'name',
        )


class ZabbixHostTable(ZabbixMixin, PrimaryModelTable):
    name = tables.Column(
        orderable=False,
        verbose_name=_('Name'),
        linkify=True,
    )
    server = tables.Column(
        linkify=True,
        verbose_name=_('Server'),
    )
    status = columns.ChoiceFieldColumn(
        verbose_name=_('Status'),
    )
    groups = columns.ManyToManyColumn(
        linkify_item=True,
        verbose_name=_('Groups'),
    )
    templates = columns.ManyToManyColumn(
        linkify_item=True,
        verbose_name=_('Templates'),
    )
    proxy = tables.Column(
        linkify=True,
        verbose_name=_('Proxy'),
    )
    proxy_group = tables.Column(
        linkify=True,
        verbose_name=_('Proxy Group'),
    )
    assigned_object_type = columns.ContentTypeColumn(
        verbose_name=_('Assigned object type'),
    )
    assigned_object = tables.Column(
        orderable=False,
        verbose_name=_('Assigned object'),
        linkify=True,
    )
    host_template = tables.Column(
        linkify=True,
        verbose_name=_('Host Template'),
    )
    last_synced = columns.DateTimeColumn(
        verbose_name=_('Last synced'),
    )
    discovered = columns.BooleanColumn(
        verbose_name=_('Discovered'),
    )

    class Meta(NetBoxTable.Meta):
        model = ZabbixHost
        fields = (
            'pk',
            'id',
            'zid',
            'name',
            'server',
            'status',
            'assigned_object_type',
            'assigned_object_id',
            'assigned_object',
            'groups',
            'templates',
            'proxy',
            'proxy_group',
            'host_template',
            'last_synced',
            'discovered',
            'description',
            'owner',
            'tags',
            'created',
            'last_updated',
        )
        default_columns = (
            'pk',
            'id',
            'name',
            'server',
            'status',
            'assigned_object',
            'last_synced',
        )


class ZabbixHostInterfaceTable(ZabbixMixin, PrimaryModelTable):
    host = tables.Column(
        linkify=True,
        verbose_name=_('Host'),
    )
    type = columns.ChoiceFieldColumn(
        verbose_name=_('Type'),
    )
    main = columns.BooleanColumn(
        verbose_name=_('Default'),
    )
    connection = columns.ChoiceFieldColumn(
        verbose_name=_('Connection'),
    )
    ip = tables.Column(
        linkify=True,
        verbose_name=_('IP Address'),
    )
    dns = tables.Column(
        verbose_name=_('DNS'),
    )
    port = tables.Column(
        verbose_name=_('Port'),
    )
    interface_template = tables.Column(
        linkify=True,
        verbose_name=_('Interface Template'),
    )

    class Meta(NetBoxTable.Meta):
        model = ZabbixHostInterface
        fields = (
            'pk', 'id', 'zid', 'host', 'type', 'main', 'connection', 'ip', 'dns', 'port', 'interface_template',
            'description', 'owner', 'tags', 'created', 'last_updated',
        )
        default_columns = (
            'pk',
            'id',
            'host',
            'type',
            'main',
            'connection',
            'ip',
            'dns',
            'port',
        )


MATCH_CRITERIA_COLUMNS = (
    'regions',
    'site_groups',
    'sites',
    'locations',
    'device_types',
    'roles',
    'platforms',
    'cluster_types',
    'cluster_groups',
    'clusters',
    'tenant_groups',
    'tenants',
    'match_tags',
)


class MatchCriteriaTableMixin(tables.Table):
    regions = columns.ManyToManyColumn(linkify_item=True, verbose_name=_('Regions'))
    site_groups = columns.ManyToManyColumn(linkify_item=True, verbose_name=_('Site Groups'))
    sites = columns.ManyToManyColumn(linkify_item=True, verbose_name=_('Sites'))
    locations = columns.ManyToManyColumn(linkify_item=True, verbose_name=_('Locations'))
    device_types = columns.ManyToManyColumn(linkify_item=True, verbose_name=_('Device Types'))
    roles = columns.ManyToManyColumn(linkify_item=True, verbose_name=_('Roles'))
    platforms = columns.ManyToManyColumn(linkify_item=True, verbose_name=_('Platforms'))
    cluster_types = columns.ManyToManyColumn(linkify_item=True, verbose_name=_('Cluster Types'))
    cluster_groups = columns.ManyToManyColumn(linkify_item=True, verbose_name=_('Cluster Groups'))
    clusters = columns.ManyToManyColumn(linkify_item=True, verbose_name=_('Clusters'))
    tenant_groups = columns.ManyToManyColumn(linkify_item=True, verbose_name=_('Tenant Groups'))
    tenants = columns.ManyToManyColumn(linkify_item=True, verbose_name=_('Tenants'))
    match_tags = columns.ManyToManyColumn(linkify_item=True, verbose_name=_('Match Tags'))


class ZabbixManagedHostTemplateTable(MatchCriteriaTableMixin, PrimaryModelTable):
    name = tables.Column(
        linkify=True,
        verbose_name=_('Name'),
    )
    managed = columns.BooleanColumn(
        verbose_name=_('Enabled'),
    )
    server = tables.Column(
        linkify=True,
        verbose_name=_('Server'),
    )
    groups = columns.ManyToManyColumn(linkify_item=True, verbose_name=_('Host Groups'))
    templates = columns.ManyToManyColumn(linkify_item=True, verbose_name=_('Templates'))
    proxy = tables.Column(
        linkify=True,
        verbose_name=_('Proxy'),
    )
    proxy_group = tables.Column(
        linkify=True,
        verbose_name=_('Proxy Group'),
    )
    host_count = columns.LinkedCountColumn(
        viewname='plugins:netbox_zabbix:zabbixhost_list',
        url_params={'host_template_id': 'pk'},
        verbose_name=_('Hosts'),
    )

    class Meta(NetBoxTable.Meta):
        model = ZabbixHostTemplate
        fields = (
            'pk',
            'id',
            'name',
            'managed',
            'server',
            'description',
            'groups',
            'templates',
            'proxy',
            'proxy_group',
            'host_count',
            *MATCH_CRITERIA_COLUMNS,
            'owner',
            'tags',
            'created',
            'last_updated',
        )
        default_columns = (
            'pk',
            'id',
            'name',
            'managed',
            'server',
            'groups',
            'templates',
            'host_count',
        )


class ZabbixInterfaceTemplateTable(MatchCriteriaTableMixin, PrimaryModelTable):
    name = tables.Column(
        linkify=True,
        verbose_name=_('Name'),
    )
    enabled = columns.BooleanColumn(
        verbose_name=_('Enabled'),
    )
    type = columns.ChoiceFieldColumn(
        verbose_name=_('Type'),
    )
    connection = columns.ChoiceFieldColumn(
        verbose_name=_('Connection'),
    )
    snmp_version = columns.ChoiceFieldColumn(
        verbose_name=_('SNMP Version'),
    )
    interface_count = columns.LinkedCountColumn(
        viewname='plugins:netbox_zabbix:zabbixhostinterface_list',
        url_params={'interface_template_id': 'pk'},
        verbose_name=_('Interfaces'),
    )

    class Meta(NetBoxTable.Meta):
        model = ZabbixInterfaceTemplate
        fields = (
            'pk',
            'id',
            'name',
            'enabled',
            'type',
            'connection',
            'port',
            'snmp_version',
            'description',
            'interface_count',
            *MATCH_CRITERIA_COLUMNS,
            'owner',
            'tags',
            'created',
            'last_updated',
        )
        default_columns = (
            'pk',
            'id',
            'name',
            'enabled',
            'type',
            'connection',
            'port',
            'interface_count',
        )
