from django import forms
from django.contrib.contenttypes.models import ContentType
from django.utils.translation import gettext as _

from dcim.models import (
    Device,
    VirtualChassis,
    VirtualDeviceContext,
    Region,
    SiteGroup,
    Location,
    Site,
    DeviceType,
    Platform,
    DeviceRole,
)
from extras.models import Tag
from ipam.models import IPAddress
from netbox.forms import PrimaryModelForm, NetBoxModelForm
from netbox_zabbix.choices import (
    ZabbixHostStatusChoices,
    ZabbixHostInterfaceTypeChoices,
    ZabbixHostInterfaceConnectionChoices,
    ZabbixHostInterfaceSNMPAuthProtocolChoices,
    ZabbixHostInterfaceSNMPPrivacyProtocolChoices,
    ZabbixHostInterfaceSNMPSecurityChoices,
    ZabbixHostInterfaceSNMPVersionChoices,
)
from tenancy.models import TenantGroup, Tenant
from utilities.forms.fields import (
    CommentField,
    DynamicModelChoiceField,
    DynamicModelMultipleChoiceField,
)
from utilities.forms import add_blank_choice
from utilities.forms.rendering import FieldSet, TabbedGroups
from virtualization.models import VirtualMachine, ClusterType, ClusterGroup, Cluster

from netbox_zabbix.models import *

__all__ = (
    'ZabbixHostGroupForm',
    'ZabbixHostForm',
    'ZabbixHostInterfaceForm',
    'ZabbixHostInterfaceSNMPForm',
    'ZabbixInterfaceTemplateForm',
    'ZabbixManagedHostTemplateForm',
)


class ZabbixHostGroupForm(PrimaryModelForm):
    server = DynamicModelChoiceField(
        queryset=ZabbixServer.objects.all(),
        required=True,
        selector=True,
        label=_('Zabbix Server'),
    )

    comments = CommentField()

    fieldsets = (
        FieldSet(
            'server',
            'name',
            'description',
        ),
    )

    class Meta:
        model = ZabbixHostGroup
        fields = (
            'server',
            'name',
            'description',
            'comments',
            'owner',
            'tags',
        )


class ZabbixHostForm(PrimaryModelForm):
    server = DynamicModelChoiceField(
        queryset=ZabbixServer.objects.all(),
        required=True,
        selector=True,
        label=_('Zabbix Server'),
    )
    status = forms.ChoiceField(
        choices=ZabbixHostStatusChoices,
        required=True,
        initial=ZabbixHostStatusChoices.MONITORED,
        label=_('Status'),
    )
    proxy_group = DynamicModelChoiceField(
        queryset=ZabbixProxyGroup.objects.all(),
        required=False,
        selector=True,
        label=_('Zabbix Proxy Group'),
        query_params={'server_id': '$server'},
    )
    proxy = DynamicModelChoiceField(
        queryset=ZabbixProxy.objects.all(),
        required=False,
        selector=True,
        label=_('Zabbix Proxy'),
        query_params={'server_id': '$server'},
    )
    templates = DynamicModelMultipleChoiceField(
        queryset=ZabbixTemplate.objects.all(),
        required=False,
        selector=True,
        label=_('Templates'),
        query_params={'server_id': '$server'},
    )
    groups = DynamicModelMultipleChoiceField(
        queryset=ZabbixHostGroup.objects.all(),
        required=True,
        selector=True,
        label=_('Host Groups'),
        query_params={'server_id': '$server'},
    )
    device = DynamicModelChoiceField(
        queryset=Device.objects.all(),
        required=False,
        selector=True,
        label=_('Device'),
    )
    vdc = DynamicModelChoiceField(
        queryset=VirtualDeviceContext.objects.all(),
        required=False,
        selector=True,
        label=_('Virtual Device Context'),
    )
    vc = DynamicModelChoiceField(
        queryset=VirtualChassis.objects.all(),
        required=False,
        selector=True,
        label=_('Virtual Chassis'),
    )
    virtual_machine = DynamicModelChoiceField(
        queryset=VirtualMachine.objects.all(),
        required=False,
        selector=True,
        label=_('Virtual Machine'),
    )

    comments = CommentField()

    fieldsets = (
        FieldSet(
            'server',
            'status',
            'templates',
        ),
        FieldSet(
            TabbedGroups(
                FieldSet('device', name=_('Device')),
                FieldSet('vc', name=_('Virtual Chassis')),
                FieldSet('vdc', name=_('VDC')),
                FieldSet(
                    'virtual_machine',
                    name=_('Virtualization'),
                ),
            ),
            'groups',
            name=_('Assigned Object'),
        ),
        FieldSet(
            'proxy_group',
            'proxy',
            name=_('Monitored By'),
        ),
        FieldSet(
            'description',
        ),
    )

    class Meta:
        model = ZabbixHost
        fields = (
            'server',
            'status',
            'templates',
            'proxy_group',
            'proxy',
            'groups',
            'description',
            'comments',
            'owner',
            'tags',
        )

    def __init__(self, *args, **kwargs):

        # Initialize helper selectors
        instance = kwargs.get('instance')
        initial = kwargs.get('initial', {}).copy()
        if instance and instance.assigned_object:
            if type(instance.assigned_object) is Device:
                initial['device'] = instance.assigned_object
            elif type(instance.assigned_object) is VirtualDeviceContext:
                initial['vdc'] = instance.assigned_object
            elif type(instance.assigned_object) is VirtualChassis:
                initial['vc'] = instance.assigned_object
            elif type(instance.assigned_object) is VirtualMachine:
                initial['virtual_machine'] = instance.assigned_object
        kwargs['initial'] = initial
        super().__init__(*args, **kwargs)

    def clean(self):
        super().clean()

        # Handle object assignment
        selected_objects = [
            field for field in ('device', 'virtual_machine', 'vdc', 'vc') if self.cleaned_data.get(field)
        ]
        if len(selected_objects) > 1:
            raise forms.ValidationError(
                {selected_objects[1]: _("A Zabbix Host can only be assigned to a single object.")}
            )
        if not selected_objects:
            raise forms.ValidationError(
                _("A Zabbix Host must be assigned to a device, virtual chassis, VDC or virtual machine.")
            )

        field = selected_objects[0]
        assigned_object = self.cleaned_data[field]
        self.instance.assigned_object = assigned_object

        server = self.cleaned_data.get('server')
        if (
            server
            and ZabbixHost.objects.filter(
                server=server,
                assigned_object_type=ContentType.objects.get_for_model(assigned_object),
                assigned_object_id=assigned_object.pk,
            )
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise forms.ValidationError({field: _("A Zabbix Host for this object already exists on this server.")})

        if server:
            errors = {}
            for name in ('groups', 'templates'):
                objects = self.cleaned_data.get(name) or []
                if any(obj.server_id != server.pk for obj in objects):
                    errors[name] = _('All selected objects must belong to the selected Zabbix server.')
            if errors:
                raise forms.ValidationError(errors)


class ZabbixHostInterfaceForm(PrimaryModelForm):
    server = DynamicModelChoiceField(
        queryset=ZabbixServer.objects.all(),
        required=False,
        selector=True,
        label=_('Zabbix Server'),
    )
    host = DynamicModelChoiceField(
        queryset=ZabbixHost.objects.all(),
        required=True,
        selector=True,
        label=_('Zabbix Host'),
        query_params={'server_id': '$server'},
    )
    type = forms.ChoiceField(
        choices=ZabbixHostInterfaceTypeChoices,
        required=True,
        label=_('Interface Type'),
    )
    connection = forms.ChoiceField(
        choices=ZabbixHostInterfaceConnectionChoices,
        required=True,
        label=_('Connection Type'),
    )
    ip = DynamicModelChoiceField(
        queryset=IPAddress.objects.all(),
        required=False,
        selector=True,
        label=_('IP Address'),
    )

    comments = CommentField()

    fieldsets = (
        FieldSet(
            'server',
            'host',
            'type',
            'main',
            'connection',
            'ip',
            'dns',
            'port',
            'description',
        ),
    )

    class Meta:
        model = ZabbixHostInterface
        fields = (
            'host',
            'type',
            'main',
            'connection',
            'ip',
            'dns',
            'port',
            'description',
            'comments',
            'owner',
            'tags',
        )

    def __init__(self, *args, **kwargs):
        instance = kwargs.get('instance')
        initial = kwargs.get('initial', {}).copy()
        if instance and instance.host_id and 'server' not in initial:
            initial['server'] = instance.host.server
        kwargs['initial'] = initial
        super().__init__(*args, **kwargs)


class ZabbixHostInterfaceSNMPForm(NetBoxModelForm):
    interface = DynamicModelChoiceField(
        queryset=ZabbixHostInterface.objects.all(),
        required=True,
        selector=True,
        label=_('Zabbix Host Interface'),
    )

    fieldsets = (
        FieldSet(
            'interface',
        ),
        FieldSet(
            'version',
            'bulk',
            'max_repetitions',
            'community',
            name=_('SNMP'),
        ),
        FieldSet(
            'context_name',
            'security_name',
            'security_level',
            'auth_protocol',
            'auth_passphrase',
            'priv_protocol',
            'priv_passphrase',
            name=_('SNMPv3'),
        ),
    )

    class Meta:
        model = ZabbixHostInterfaceSNMP
        fields = (
            'interface',
            'version',
            'bulk',
            'max_repetitions',
            'community',
            'context_name',
            'security_name',
            'security_level',
            'auth_protocol',
            'auth_passphrase',
            'priv_protocol',
            'priv_passphrase',
            'tags',
        )
        widgets = {
            'auth_passphrase': forms.PasswordInput(render_value=True),
            'priv_passphrase': forms.PasswordInput(render_value=True),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # SNMP settings cannot be moved to another interface; submitted values for disabled fields are ignored
        # if self.instance.interface_id:
        self.fields['interface'].widget.attrs['readonly'] = True
        self.fields['interface'].disabled = True


MATCH_CRITERIA_FIELDS = (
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


class MatchCriteriaFormMixin(forms.Form):
    """
    Matching criteria fields shared by host and interface templates.
    """

    regions = DynamicModelMultipleChoiceField(
        queryset=Region.objects.all(),
        required=False,
        selector=True,
        label=_('Regions'),
    )
    site_groups = DynamicModelMultipleChoiceField(
        queryset=SiteGroup.objects.all(),
        required=False,
        selector=True,
        label=_('Site Groups'),
    )
    sites = DynamicModelMultipleChoiceField(
        queryset=Site.objects.all(),
        required=False,
        selector=True,
        label=_('Sites'),
    )
    locations = DynamicModelMultipleChoiceField(
        queryset=Location.objects.all(),
        required=False,
        selector=True,
        label=_('Locations'),
    )
    device_types = DynamicModelMultipleChoiceField(
        queryset=DeviceType.objects.all(),
        required=False,
        selector=True,
        label=_('Device Types'),
    )
    roles = DynamicModelMultipleChoiceField(
        queryset=DeviceRole.objects.all(),
        required=False,
        selector=True,
        label=_('Roles'),
    )
    platforms = DynamicModelMultipleChoiceField(
        queryset=Platform.objects.all(),
        required=False,
        selector=True,
        label=_('Platforms'),
    )
    cluster_types = DynamicModelMultipleChoiceField(
        queryset=ClusterType.objects.all(),
        required=False,
        selector=True,
        label=_('Cluster Types'),
    )
    cluster_groups = DynamicModelMultipleChoiceField(
        queryset=ClusterGroup.objects.all(),
        required=False,
        selector=True,
        label=_('Cluster Groups'),
    )
    clusters = DynamicModelMultipleChoiceField(
        queryset=Cluster.objects.all(),
        required=False,
        selector=True,
        label=_('Clusters'),
    )
    tenant_groups = DynamicModelMultipleChoiceField(
        queryset=TenantGroup.objects.all(),
        required=False,
        selector=True,
        label=_('Tenant Groups'),
    )
    tenants = DynamicModelMultipleChoiceField(
        queryset=Tenant.objects.all(),
        required=False,
        selector=True,
        label=_('Tenants'),
    )
    match_tags = DynamicModelMultipleChoiceField(
        queryset=Tag.objects.all(),
        required=False,
        label=_('Match Tags'),
    )

    criteria_fieldset = FieldSet(
        *MATCH_CRITERIA_FIELDS,
        name=_('Matching Criteria'),
    )


class ZabbixManagedHostTemplateForm(MatchCriteriaFormMixin, PrimaryModelForm):
    managed = forms.BooleanField(required=False, initial=True, label=_('Enabled'))
    server = DynamicModelChoiceField(
        queryset=ZabbixServer.objects.all(),
        required=True,
        selector=True,
        label=_('Zabbix Server'),
    )
    groups = DynamicModelMultipleChoiceField(
        queryset=ZabbixHostGroup.objects.all(),
        required=True,
        selector=True,
        label=_('Host Groups'),
        query_params={'server_id': '$server'},
    )
    templates = DynamicModelMultipleChoiceField(
        queryset=ZabbixTemplate.objects.all(),
        required=False,
        selector=True,
        label=_('Templates'),
        query_params={'server_id': '$server'},
    )
    proxy_group = DynamicModelChoiceField(
        queryset=ZabbixProxyGroup.objects.all(),
        required=False,
        selector=True,
        label=_('Zabbix Proxy Group'),
        query_params={'server_id': '$server'},
    )
    proxy = DynamicModelChoiceField(
        queryset=ZabbixProxy.objects.all(),
        required=False,
        selector=True,
        label=_('Zabbix Proxy'),
        query_params={'server_id': '$server'},
    )
    comments = CommentField()

    fieldsets = (
        FieldSet(
            'name',
            'managed',
            'server',
            'description',
            'tags',
        ),
        FieldSet('groups', 'templates', name=_('Assignment')),
        FieldSet('proxy_group', 'proxy', name=_('Monitored By')),
        MatchCriteriaFormMixin.criteria_fieldset,
    )

    class Meta:
        model = ZabbixHostTemplate
        fields = (
            'name',
            'managed',
            'server',
            'description',
            'groups',
            'templates',
            'proxy_group',
            'proxy',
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
            'comments',
            'owner',
            'tags',
        )

    def clean(self):
        super().clean()
        server = self.cleaned_data.get('server')
        if server:
            errors = {}
            for name in ('groups', 'templates'):
                objects = self.cleaned_data.get(name) or []
                if any(obj.server_id != server.pk for obj in objects):
                    errors[name] = _('All selected objects must belong to the selected Zabbix server.')
            if errors:
                raise forms.ValidationError(errors)


class ZabbixInterfaceTemplateForm(MatchCriteriaFormMixin, PrimaryModelForm):
    type = forms.ChoiceField(
        choices=ZabbixHostInterfaceTypeChoices,
        required=True,
        label=_('Interface Type'),
    )
    connection = forms.ChoiceField(
        choices=ZabbixHostInterfaceConnectionChoices,
        required=True,
        initial=ZabbixHostInterfaceConnectionChoices.IP,
        label=_('Connection Type'),
    )
    snmp_version = forms.ChoiceField(
        choices=add_blank_choice(ZabbixHostInterfaceSNMPVersionChoices),
        required=False,
        label=_('Version'),
    )
    snmp_security_level = forms.ChoiceField(
        choices=add_blank_choice(ZabbixHostInterfaceSNMPSecurityChoices),
        required=False,
        label=_('Security Level'),
    )
    snmp_auth_protocol = forms.ChoiceField(
        choices=add_blank_choice(ZabbixHostInterfaceSNMPAuthProtocolChoices),
        required=False,
        label=_('Authentication Protocol'),
    )
    snmp_priv_protocol = forms.ChoiceField(
        choices=add_blank_choice(ZabbixHostInterfaceSNMPPrivacyProtocolChoices),
        required=False,
        label=_('Privacy Protocol'),
    )
    comments = CommentField()

    fieldsets = (
        FieldSet(
            'name',
            'enabled',
            'type',
            'connection',
            'port',
            'description',
            'tags',
        ),
        FieldSet(
            'snmp_version',
            'snmp_bulk',
            'snmp_max_repetitions',
            'snmp_community',
            name=_('SNMP'),
        ),
        FieldSet(
            'snmp_context_name',
            'snmp_security_name',
            'snmp_security_level',
            'snmp_auth_protocol',
            'snmp_auth_passphrase',
            'snmp_priv_protocol',
            'snmp_priv_passphrase',
            name=_('SNMPv3'),
        ),
        MatchCriteriaFormMixin.criteria_fieldset,
    )

    class Meta:
        model = ZabbixInterfaceTemplate
        fields = (
            'name',
            'enabled',
            'type',
            'connection',
            'port',
            'description',
            'snmp_version',
            'snmp_bulk',
            'snmp_max_repetitions',
            'snmp_community',
            'snmp_context_name',
            'snmp_security_name',
            'snmp_security_level',
            'snmp_auth_protocol',
            'snmp_auth_passphrase',
            'snmp_priv_protocol',
            'snmp_priv_passphrase',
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
            'comments',
            'owner',
            'tags',
        )
        widgets = {
            'snmp_auth_passphrase': forms.PasswordInput(render_value=True),
            'snmp_priv_passphrase': forms.PasswordInput(render_value=True),
        }
