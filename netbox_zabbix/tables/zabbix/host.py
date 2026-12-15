import django_tables2 as tables
from django.utils.translation import gettext_lazy as _

from netbox.tables import NetBoxTable, PrimaryModelTable, columns

from netbox_zabbix.models import (
    ZabbixHostGroup,
    ZabbixHost,
    ZabbixHostInterface,
    ZabbixHostRule,
    ZabbixInterfaceRule,
)
from netbox_zabbix.tables.zabbix._base import ZabbixMixin

__all__ = (
    'ZabbixHostGroupTable',
    'ZabbixHostTable',
    'ZabbixHostInterfaceTable',
    'ZabbixHostRuleTable',
    'ZabbixInterfaceRuleTable',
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
    host_rule = tables.Column(
        linkify=True,
        verbose_name=_('Host Rule'),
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
            'host_rule',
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
    interface_rule = tables.Column(
        linkify=True,
        verbose_name=_('Interface Rule'),
    )

    class Meta(NetBoxTable.Meta):
        model = ZabbixHostInterface
        fields = (
            'pk', 'id', 'zid', 'host', 'type', 'main', 'connection', 'ip', 'dns', 'port', 'interface_rule',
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


class ZabbixHostRuleTable(PrimaryModelTable):
    name = tables.Column(
        linkify=True,
        verbose_name=_('Name'),
    )
    enabled = columns.BooleanColumn(
        verbose_name=_('Enabled'),
    )
    server = tables.Column(
        linkify=True,
        verbose_name=_('Server'),
    )
    object_type = columns.ContentTypeColumn(
        verbose_name=_('Object Type'),
    )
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
        url_params={'host_rule_id': 'pk'},
        verbose_name=_('Hosts'),
    )

    class Meta(NetBoxTable.Meta):
        model = ZabbixHostRule
        fields = (
            'pk',
            'id',
            'name',
            'enabled',
            'weight',
            'server',
            'object_type',
            'description',
            'proxy',
            'proxy_group',
            'host_count',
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
            'weight',
            'server',
            'object_type',
            'host_count',
        )


class ZabbixInterfaceRuleTable(PrimaryModelTable):
    name = tables.Column(
        linkify=True,
        verbose_name=_('Name'),
    )
    enabled = columns.BooleanColumn(
        verbose_name=_('Enabled'),
    )
    server = tables.Column(
        linkify=True,
        verbose_name=_('Server'),
    )
    object_type = columns.ContentTypeColumn(
        verbose_name=_('Object Type'),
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
        url_params={'interface_rule_id': 'pk'},
        verbose_name=_('Interfaces'),
    )

    class Meta(NetBoxTable.Meta):
        model = ZabbixInterfaceRule
        fields = (
            'pk',
            'id',
            'name',
            'enabled',
            'server',
            'object_type',
            'type',
            'connection',
            'port',
            'snmp_version',
            'description',
            'interface_count',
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
            'server',
            'object_type',
            'type',
            'connection',
            'port',
            'interface_count',
        )
