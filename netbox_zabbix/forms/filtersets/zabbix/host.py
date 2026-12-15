from django import forms
from django.contrib.contenttypes.models import ContentType
from django.utils.translation import gettext as _

from ipam.models import IPAddress
from netbox.forms import NetBoxModelFilterSetForm, PrimaryModelFilterSetForm
from utilities.forms import BOOLEAN_WITH_BLANK_CHOICES
from utilities.forms.fields import (
    ContentTypeMultipleChoiceField,
    DynamicModelMultipleChoiceField,
    TagFilterField,
)
from utilities.forms.rendering import FieldSet

from netbox_zabbix.choices import (
    ZabbixHostInterfaceConnectionChoices,
    ZabbixHostInterfaceSNMPAuthProtocolChoices,
    ZabbixHostInterfaceSNMPPrivacyProtocolChoices,
    ZabbixHostInterfaceSNMPSecurityChoices,
    ZabbixHostInterfaceSNMPVersionChoices,
    ZabbixHostInterfaceTypeChoices,
    ZabbixHostStatusChoices,
)
from netbox_zabbix.constants import ZABBIX_ASSIGNMENT_MODELS
from netbox_zabbix.models import *
from netbox_zabbix.models.zabbix.automation import HOST_RULE_OBJECT_TYPES

__all__ = (
    'ZabbixHostGroupFilterForm',
    'ZabbixHostFilterForm',
    'ZabbixHostInterfaceFilterForm',
    'ZabbixHostInterfaceSNMPFilterForm',
    'ZabbixHostRuleFilterForm',
    'ZabbixInterfaceRuleFilterForm',
)


class ZabbixHostGroupFilterForm(PrimaryModelFilterSetForm):
    model = ZabbixHostGroup
    fieldsets = (
        FieldSet('q', 'filter_id', 'tag'),
        FieldSet('server_id', 'rule_id', name=_('Attributes')),
        FieldSet('owner_group_id', 'owner_id', name=_('Ownership')),
    )

    server_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixServer.objects.all(),
        required=False,
        selector=True,
        label=_('Server'),
    )
    rule_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixRule.objects.all(),
        required=False,
        selector=True,
        label=_('Rule'),
    )
    tag = TagFilterField(model)


class ZabbixHostFilterForm(PrimaryModelFilterSetForm):
    model = ZabbixHost
    fieldsets = (
        FieldSet('q', 'filter_id', 'tag'),
        FieldSet('status', 'discovered', 'pending', 'assigned_object_type_id', name=_('Attributes')),
        FieldSet('server_id', 'group_id', 'template_id', name=_('Assignment')),
        FieldSet('proxy_group_id', 'proxy_id', name=_('Monitored By')),
        FieldSet('host_rule_id', 'rule_id', name=_('Automation')),
        FieldSet('owner_group_id', 'owner_id', name=_('Ownership')),
    )

    status = forms.MultipleChoiceField(
        choices=ZabbixHostStatusChoices,
        required=False,
        label=_('Status'),
    )
    discovered = forms.NullBooleanField(
        required=False,
        label=_('Discovered'),
        widget=forms.Select(choices=BOOLEAN_WITH_BLANK_CHOICES),
    )
    pending = forms.NullBooleanField(
        required=False,
        label=_('Has pending changes'),
        widget=forms.Select(choices=BOOLEAN_WITH_BLANK_CHOICES),
    )
    assigned_object_type_id = ContentTypeMultipleChoiceField(
        queryset=ContentType.objects.filter(ZABBIX_ASSIGNMENT_MODELS),
        required=False,
        label=_('Object Type'),
    )
    server_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixServer.objects.all(),
        required=False,
        selector=True,
        label=_('Servers'),
    )
    group_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixHostGroup.objects.all(),
        required=False,
        selector=True,
        query_params={'server_id': '$server_id'},
        label=_('Host Groups'),
    )
    template_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixTemplate.objects.all(),
        required=False,
        selector=True,
        query_params={'server_id': '$server_id'},
        label=_('Templates'),
    )
    proxy_group_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixProxyGroup.objects.all(),
        required=False,
        selector=True,
        query_params={'server_id': '$server_id'},
        label=_('Proxy Groups'),
    )
    proxy_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixProxy.objects.all(),
        required=False,
        selector=True,
        query_params={'server_id': '$server_id'},
        label=_('Proxies'),
    )
    host_rule_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixHostRule.objects.all(),
        required=False,
        selector=True,
        label=_('Host Rules'),
    )
    rule_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixRule.objects.all(),
        required=False,
        selector=True,
        label=_('Rules'),
    )
    tag = TagFilterField(model)


class ZabbixHostInterfaceFilterForm(PrimaryModelFilterSetForm):
    model = ZabbixHostInterface
    fieldsets = (
        FieldSet('q', 'filter_id', 'tag'),
        FieldSet('server_id', 'host_id', name=_('Host')),
        FieldSet('type', 'main', 'connection', 'ip_id', 'dns', 'port', name=_('Attributes')),
        FieldSet('interface_rule_id', name=_('Automation')),
        FieldSet('owner_group_id', 'owner_id', name=_('Ownership')),
    )

    server_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixServer.objects.all(),
        required=False,
        selector=True,
        label=_('Servers'),
    )
    host_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixHost.objects.all(),
        required=False,
        selector=True,
        query_params={'server_id': '$server_id'},
        label=_('Hosts'),
    )
    type = forms.MultipleChoiceField(
        choices=ZabbixHostInterfaceTypeChoices,
        required=False,
        label=_('Interface Type'),
    )
    main = forms.NullBooleanField(
        required=False,
        label=_('Default'),
        widget=forms.Select(choices=BOOLEAN_WITH_BLANK_CHOICES),
    )
    connection = forms.MultipleChoiceField(
        choices=ZabbixHostInterfaceConnectionChoices,
        required=False,
        label=_('Connect via'),
    )
    ip_id = DynamicModelMultipleChoiceField(
        queryset=IPAddress.objects.all(),
        required=False,
        selector=True,
        label=_('IP Address'),
    )
    dns = forms.CharField(
        required=False,
        label=_('DNS Name'),
    )
    port = forms.CharField(
        required=False,
        label=_('Port'),
    )
    interface_rule_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixInterfaceRule.objects.all(),
        required=False,
        selector=True,
        label=_('Interface Rules'),
    )
    tag = TagFilterField(model)


class ZabbixHostInterfaceSNMPFilterForm(NetBoxModelFilterSetForm):
    model = ZabbixHostInterfaceSNMP
    fieldsets = (
        FieldSet('q', 'filter_id', 'tag'),
        FieldSet('server_id', 'host_id', 'interface_id', name=_('Interface')),
        FieldSet('version', 'bulk', name=_('Attributes')),
        FieldSet('security_level', 'auth_protocol', 'priv_protocol', name=_('SNMPv3')),
    )

    server_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixServer.objects.all(),
        required=False,
        selector=True,
        label=_('Servers'),
    )
    host_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixHost.objects.all(),
        required=False,
        selector=True,
        query_params={'server_id': '$server_id'},
        label=_('Hosts'),
    )
    interface_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixHostInterface.objects.all(),
        required=False,
        selector=True,
        query_params={'host_id': '$host_id', 'server_id': '$server_id'},
        label=_('Host Interfaces'),
    )
    version = forms.MultipleChoiceField(
        choices=ZabbixHostInterfaceSNMPVersionChoices,
        required=False,
        label=_('SNMP Version'),
    )
    bulk = forms.NullBooleanField(
        required=False,
        label=_('Use bulk requests'),
        widget=forms.Select(choices=BOOLEAN_WITH_BLANK_CHOICES),
    )
    security_level = forms.MultipleChoiceField(
        choices=ZabbixHostInterfaceSNMPSecurityChoices,
        required=False,
        label=_('Security Level'),
    )
    auth_protocol = forms.MultipleChoiceField(
        choices=ZabbixHostInterfaceSNMPAuthProtocolChoices,
        required=False,
        label=_('Authentication Protocol'),
    )
    priv_protocol = forms.MultipleChoiceField(
        choices=ZabbixHostInterfaceSNMPPrivacyProtocolChoices,
        required=False,
        label=_('Privacy Protocol'),
    )
    tag = TagFilterField(model)


class HostRuleFilterFormMixin(forms.Form):
    """
    Filters shared by host and interface rules.
    """
    enabled = forms.NullBooleanField(
        required=False,
        label=_('Enabled'),
        widget=forms.Select(choices=BOOLEAN_WITH_BLANK_CHOICES),
    )
    server_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixServer.objects.all(),
        required=False,
        selector=True,
        label=_('Server'),
    )
    object_type_id = ContentTypeMultipleChoiceField(
        queryset=ContentType.objects.filter(HOST_RULE_OBJECT_TYPES),
        required=False,
        label=_('Object Type'),
    )


class ZabbixHostRuleFilterForm(HostRuleFilterFormMixin, PrimaryModelFilterSetForm):
    model = ZabbixHostRule
    fieldsets = (
        FieldSet('q', 'filter_id', 'tag'),
        FieldSet('enabled', 'server_id', 'object_type_id', name=_('Attributes')),
        FieldSet('proxy_group_id', 'proxy_id', name=_('Monitored By')),
        FieldSet('owner_group_id', 'owner_id', name=_('Ownership')),
    )

    proxy_group_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixProxyGroup.objects.all(),
        required=False,
        selector=True,
        query_params={'server_id': '$server_id'},
        label=_('Proxy Groups'),
    )
    proxy_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixProxy.objects.all(),
        required=False,
        selector=True,
        query_params={'server_id': '$server_id'},
        label=_('Proxies'),
    )
    tag = TagFilterField(model)


class ZabbixInterfaceRuleFilterForm(HostRuleFilterFormMixin, PrimaryModelFilterSetForm):
    model = ZabbixInterfaceRule
    fieldsets = (
        FieldSet('q', 'filter_id', 'tag'),
        FieldSet('enabled', 'server_id', 'object_type_id', name=_('Attributes')),
        FieldSet('type', 'connection', 'port', 'snmp_version', name=_('Interface')),
        FieldSet('owner_group_id', 'owner_id', name=_('Ownership')),
    )

    type = forms.MultipleChoiceField(
        choices=ZabbixHostInterfaceTypeChoices,
        required=False,
        label=_('Interface Type'),
    )
    connection = forms.MultipleChoiceField(
        choices=ZabbixHostInterfaceConnectionChoices,
        required=False,
        label=_('Connect via'),
    )
    port = forms.CharField(
        required=False,
        label=_('Port'),
    )
    snmp_version = forms.MultipleChoiceField(
        choices=ZabbixHostInterfaceSNMPVersionChoices,
        required=False,
        label=_('SNMP Version'),
    )
    tag = TagFilterField(model)
