import django_tables2 as tables
from django.utils.translation import gettext_lazy as _

from netbox.tables import NetBoxTable, PrimaryModelTable, columns

from netbox_zabbix.models import ZabbixHostMacro, ZabbixRule
from netbox_zabbix.tables.zabbix._base import ZabbixMixin

__all__ = (
    'ZabbixHostMacroTable',
    'ZabbixRuleTable',
)


class ZabbixHostMacroTable(ZabbixMixin, PrimaryModelTable):
    macro = tables.Column(
        linkify=True,
        verbose_name=_('Macro'),
    )
    host = tables.Column(
        linkify=True,
        verbose_name=_('Host'),
    )
    value = tables.Column(
        accessor='display_value',
        orderable=False,
        verbose_name=_('Value'),
    )
    type = columns.ChoiceFieldColumn(
        verbose_name=_('Type'),
    )
    rule = tables.Column(
        linkify=True,
        verbose_name=_('Rule'),
    )

    class Meta(NetBoxTable.Meta):
        model = ZabbixHostMacro
        fields = (
            'pk', 'id', 'zid', 'host', 'macro', 'value', 'type', 'rule', 'description', 'owner', 'tags', 'created',
            'last_updated',
        )
        default_columns = ('pk', 'id', 'host', 'macro', 'value', 'type', 'rule')


class ZabbixRuleTable(PrimaryModelTable):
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
    match_discovered = columns.BooleanColumn(
        verbose_name=_('Match Discovered'),
    )
    macro_type = columns.ChoiceFieldColumn(
        verbose_name=_('Macro Type'),
    )
    templates = columns.ManyToManyColumn(linkify_item=True, verbose_name=_('Templates'))
    groups = columns.ManyToManyColumn(linkify_item=True, verbose_name=_('Host Groups'))
    host_count = columns.LinkedCountColumn(
        viewname='plugins:netbox_zabbix:zabbixhost_list',
        url_params={'rule_id': 'pk'},
        verbose_name=_('Hosts'),
    )

    class Meta(NetBoxTable.Meta):
        model = ZabbixRule
        fields = (
            'pk',
            'id',
            'name',
            'enabled',
            'weight',
            'server',
            'object_type',
            'match_discovered',
            'macro',
            'macro_value',
            'macro_type',
            'templates',
            'groups',
            'host_count',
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
            'enabled',
            'weight',
            'object_type',
            'macro',
            'templates',
            'host_count',
        )
