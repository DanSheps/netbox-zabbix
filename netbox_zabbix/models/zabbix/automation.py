from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext as _

from netbox.models import PrimaryModel

from netbox_zabbix.choices.zabbix import (
    ZabbixHostInterfaceConnectionChoices,
    ZabbixHostInterfaceSNMPAuthProtocolChoices,
    ZabbixHostInterfaceSNMPPrivacyProtocolChoices,
    ZabbixHostInterfaceSNMPSecurityChoices,
    ZabbixHostInterfaceSNMPVersionChoices,
    ZabbixHostInterfaceTypeChoices,
)
from netbox_zabbix.models.zabbix.server import ZabbixProxy, ZabbixProxyGroup, ZabbixServer

__all__ = (
    'MATCH_CRITERIA',
    'MATCH_MODELS',
    'ZabbixHostTemplate',
    'ZabbixInterfaceTemplate',
    'build_match_filter',
    'snmp_errors',
)


# Models which templates can be matched against, keyed by the name used in MATCH_CRITERIA
MATCH_MODELS = {
    'device': 'dcim.Device',
    'virtualmachine': 'virtualization.VirtualMachine',
}

# (criteria field, {model key: lookup on that model}, whether the criteria model is hierarchical)
# A model without a lookup for a criterion can never match a template which uses that criterion.
MATCH_CRITERIA = (
    ('regions', {'device': 'site__region', 'virtualmachine': 'site__region'}, True),
    ('site_groups', {'device': 'site__group', 'virtualmachine': 'site__group'}, True),
    ('sites', {'device': 'site', 'virtualmachine': 'site'}, False),
    ('locations', {'device': 'location'}, True),
    ('device_types', {'device': 'device_type'}, False),
    ('roles', {'device': 'role', 'virtualmachine': 'role'}, True),
    ('platforms', {'device': 'platform', 'virtualmachine': 'platform'}, True),
    ('cluster_types', {'device': 'cluster__type', 'virtualmachine': 'cluster__type'}, False),
    ('cluster_groups', {'device': 'cluster__group', 'virtualmachine': 'cluster__group'}, False),
    ('clusters', {'device': 'cluster', 'virtualmachine': 'cluster'}, False),
    ('tenant_groups', {'device': 'tenant__group', 'virtualmachine': 'tenant__group'}, True),
    ('tenants', {'device': 'tenant', 'virtualmachine': 'tenant'}, False),
    ('match_tags', {'device': 'tags', 'virtualmachine': 'tags'}, False),
)


def build_match_filter(criteria, model_key):
    """
    Build a Q object matching objects of the given model which satisfy all populated criteria (an object must match
    at least one of the selected values of each populated criterion). `criteria` maps criteria field names to lists
    of selected objects. Returns None if no criteria are populated or the model can never match.
    """
    q = Q()
    populated = False
    for field, lookups, nested in MATCH_CRITERIA:
        selected = criteria.get(field) or []
        if not selected:
            continue
        populated = True
        lookup = lookups.get(model_key)
        if lookup is None:
            return None
        if nested:
            sub = Q()
            for obj in selected:
                sub |= Q(**{f'{lookup}__in': obj.get_descendants(include_self=True)})
        else:
            sub = Q(**{f'{lookup}__in': selected})
        q &= sub
    return q if populated else None


def snmp_errors(values, prefix=''):
    """
    Validate a set of SNMP settings (keyed by ZabbixHostInterfaceSNMP field names) and return a dict of errors keyed
    by `prefix` + field name.
    """
    errors = {}
    version = values.get('version')
    level = values.get('security_level')
    v3_fields = (
        'context_name', 'security_name', 'security_level', 'auth_protocol', 'auth_passphrase', 'priv_protocol',
        'priv_passphrase',
    )

    if not version:
        errors[f'{prefix}version'] = _('An SNMP version is required.')
    elif version != ZabbixHostInterfaceSNMPVersionChoices.V3:
        for field in v3_fields:
            if values.get(field):
                errors[f'{prefix}{field}'] = _('SNMPv3 attributes cannot be set for SNMPv1/v2c interfaces.')
    else:
        if values.get('community'):
            errors[f'{prefix}community'] = _('SNMPv3 interfaces cannot have a community.')
        if not level:
            errors[f'{prefix}security_level'] = _('SNMPv3 interfaces require a security level.')

    if level:
        needs_auth = level in (ZabbixHostInterfaceSNMPSecurityChoices.ANP, ZabbixHostInterfaceSNMPSecurityChoices.AP)
        needs_priv = level == ZabbixHostInterfaceSNMPSecurityChoices.AP
        if needs_auth and not values.get('auth_protocol'):
            errors[f'{prefix}auth_protocol'] = _('An authentication protocol is required for this security level.')
        if not needs_auth:
            for field in ('auth_protocol', 'auth_passphrase'):
                if values.get(field):
                    errors[f'{prefix}{field}'] = _('Authentication cannot be set for this security level.')
        if needs_priv and not values.get('priv_protocol'):
            errors[f'{prefix}priv_protocol'] = _('A privacy protocol is required for this security level.')
        if not needs_priv:
            for field in ('priv_protocol', 'priv_passphrase'):
                if values.get(field):
                    errors[f'{prefix}{field}'] = _('Privacy cannot be set for this security level.')
    return errors


class ZabbixMatchCriteria(models.Model):
    """
    Criteria used to select the devices and virtual machines a template applies to. An object matches if it matches
    at least one selected value of every populated criterion. A template without criteria matches nothing.
    """
    regions = models.ManyToManyField(
        to='dcim.Region',
        related_name='%(class)ss',
        verbose_name=_('Regions'),
        blank=True,
    )
    site_groups = models.ManyToManyField(
        to='dcim.SiteGroup',
        related_name='%(class)ss',
        verbose_name=_('Site Groups'),
        blank=True,
    )
    sites = models.ManyToManyField(
        to='dcim.Site',
        related_name='%(class)ss',
        verbose_name=_('Sites'),
        blank=True,
    )
    locations = models.ManyToManyField(
        to='dcim.Location',
        related_name='%(class)ss',
        verbose_name=_('Locations'),
        blank=True,
    )
    device_types = models.ManyToManyField(
        to='dcim.DeviceType',
        related_name='%(class)ss',
        verbose_name=_('Device Types'),
        blank=True,
    )
    roles = models.ManyToManyField(
        to='dcim.DeviceRole',
        related_name='%(class)ss',
        verbose_name=_('Roles'),
        blank=True,
    )
    platforms = models.ManyToManyField(
        to='dcim.Platform',
        related_name='%(class)ss',
        verbose_name=_('Platforms'),
        blank=True,
    )
    cluster_types = models.ManyToManyField(
        to='virtualization.ClusterType',
        related_name='%(class)ss',
        verbose_name=_('Cluster Types'),
        blank=True,
    )
    cluster_groups = models.ManyToManyField(
        to='virtualization.ClusterGroup',
        related_name='%(class)ss',
        verbose_name=_('Cluster Groups'),
        blank=True,
    )
    clusters = models.ManyToManyField(
        to='virtualization.Cluster',
        related_name='%(class)ss',
        verbose_name=_('Clusters'),
        blank=True,
    )
    tenant_groups = models.ManyToManyField(
        to='tenancy.TenantGroup',
        related_name='%(class)ss',
        verbose_name=_('Tenant Groups'),
        blank=True,
    )
    tenants = models.ManyToManyField(
        to='tenancy.Tenant',
        related_name='%(class)ss',
        verbose_name=_('Tenants'),
        blank=True,
    )
    match_tags = models.ManyToManyField(
        to='extras.Tag',
        related_name='%(class)ss',
        verbose_name=_('Match Tags'),
        blank=True,
    )

    class Meta:
        abstract = True

    def get_criteria(self):
        return {field: list(getattr(self, field).all()) for field, _lookups, _nested in MATCH_CRITERIA}

    def get_matching_objects(self):
        """
        Return {model: queryset} of the named devices and virtual machines matching this template.
        """
        criteria = self.get_criteria()
        result = {}
        for key, label in MATCH_MODELS.items():
            q = build_match_filter(criteria, key)
            if q is None:
                continue
            model = apps.get_model(label)
            result[model] = model.objects.filter(q).exclude(name__isnull=True).exclude(name='').distinct()
        return result


class ZabbixHostTemplate(ZabbixMatchCriteria, PrimaryModel):
    name = models.CharField(
        max_length=255,
        verbose_name=_('Name'),
    )
    managed = models.BooleanField(
        verbose_name=_('Enabled'),
        default=True,
        help_text=_('If unchecked, this template is ignored during synchronization.'),
    )
    server = models.ForeignKey(
        to=ZabbixServer,
        on_delete=models.CASCADE,
        related_name='host_templates',
        verbose_name=_('Zabbix Server'),
        # Nullable only for templates created before the server was required
        null=True,
    )

    # Applied to matching hosts
    templates = models.ManyToManyField(
        to='netbox_zabbix.ZabbixTemplate',
        related_name='host_templates',
        verbose_name=_('Templates'),
        blank=True,
    )
    groups = models.ManyToManyField(
        to='netbox_zabbix.ZabbixHostGroup',
        related_name='host_templates',
        verbose_name=_('Host Groups'),
        blank=True,
    )

    # Applied to hosts created by this template
    proxy = models.ForeignKey(
        to=ZabbixProxy,
        on_delete=models.SET_NULL,
        related_name='host_templates',
        verbose_name=_('Zabbix Proxy'),
        blank=True,
        null=True,
    )
    proxy_group = models.ForeignKey(
        to=ZabbixProxyGroup,
        on_delete=models.SET_NULL,
        related_name='host_templates',
        verbose_name=_('Zabbix Proxy Group'),
        blank=True,
        null=True,
    )

    class Meta:
        ordering = ('name', 'id')
        verbose_name = 'Zabbix Host Template'
        verbose_name_plural = 'Zabbix Host Templates'
        constraints = [
            models.CheckConstraint(
                name='%(app_label)s_%(class)s_proxy_or_proxy_group',
                condition=Q(proxy__isnull=True) | Q(proxy_group__isnull=True),
                violation_error_message=_('A host may be monitored by a proxy or a proxy group, but not both'),
            ),
        ]

    def __str__(self):
        return f'{self.name}'

    def clean(self):
        super().clean()
        errors = {}
        if self.proxy and self.proxy_group:
            errors['proxy_group'] = _('A host may be monitored by a proxy or a proxy group, but not both.')
        if self.server_id:
            for field in ('proxy', 'proxy_group'):
                obj = getattr(self, field)
                if obj and obj.server_id != self.server_id:
                    errors[field] = _('Must belong to the selected Zabbix server.')
        if errors:
            raise ValidationError(errors)


class ZabbixInterfaceTemplate(ZabbixMatchCriteria, PrimaryModel):
    name = models.CharField(
        max_length=255,
        verbose_name=_('Name'),
    )
    enabled = models.BooleanField(
        verbose_name=_('Enabled'),
        default=True,
        help_text=_('If unchecked, this template is ignored during synchronization.'),
    )
    type = models.CharField(
        choices=ZabbixHostInterfaceTypeChoices,
        max_length=10,
        verbose_name=_('Interface Type'),
    )
    connection = models.CharField(
        choices=ZabbixHostInterfaceConnectionChoices,
        max_length=3,
        default=ZabbixHostInterfaceConnectionChoices.IP,
        verbose_name=_('Connect via'),
        help_text=_("The object's primary IP address, or that IP address's DNS name"),
    )
    port = models.CharField(
        max_length=64,
        verbose_name=_('Port'),
        help_text=_('Port number or Zabbix user macro. Defaults to the standard port for the interface type.'),
        blank=True,
    )

    # SNMP interfaces only
    snmp_version = models.CharField(
        choices=ZabbixHostInterfaceSNMPVersionChoices,
        max_length=3,
        verbose_name=_('SNMP Version'),
        blank=True,
    )
    snmp_bulk = models.BooleanField(
        default=True,
        verbose_name=_('Use bulk requests'),
    )
    snmp_max_repetitions = models.PositiveIntegerField(
        default=10,
        verbose_name=_('Max repetitions'),
    )
    snmp_community = models.CharField(
        max_length=255,
        verbose_name=_('Community String'),
        blank=True,
    )
    snmp_context_name = models.CharField(
        max_length=255,
        verbose_name=_('Context Name'),
        blank=True,
    )
    snmp_security_name = models.CharField(
        max_length=255,
        verbose_name=_('Security Name'),
        blank=True,
    )
    snmp_security_level = models.CharField(
        choices=ZabbixHostInterfaceSNMPSecurityChoices,
        max_length=15,
        verbose_name=_('Security Level'),
        blank=True,
    )
    snmp_auth_protocol = models.CharField(
        choices=ZabbixHostInterfaceSNMPAuthProtocolChoices,
        max_length=10,
        verbose_name=_('Authentication Protocol'),
        blank=True,
    )
    snmp_auth_passphrase = models.CharField(
        max_length=255,
        verbose_name=_('Authentication Passphrase'),
        blank=True,
    )
    snmp_priv_protocol = models.CharField(
        choices=ZabbixHostInterfaceSNMPPrivacyProtocolChoices,
        max_length=10,
        verbose_name=_('Privacy Protocol'),
        blank=True,
    )
    snmp_priv_passphrase = models.CharField(
        max_length=255,
        verbose_name=_('Privacy Passphrase'),
        blank=True,
    )

    SNMP_FIELDS = (
        'version', 'bulk', 'max_repetitions', 'community', 'context_name', 'security_name', 'security_level',
        'auth_protocol', 'auth_passphrase', 'priv_protocol', 'priv_passphrase',
    )

    class Meta:
        ordering = ('name', 'id')
        verbose_name = 'Zabbix Interface Template'
        verbose_name_plural = 'Zabbix Interface Templates'
        constraints = [
            models.UniqueConstraint(
                fields=('name',),
                name='%(app_label)s_%(class)s_name_unique',
            ),
        ]

    def __str__(self):
        return f'{self.name}'

    def get_snmp_values(self):
        """
        Return the SNMP settings keyed by ZabbixHostInterfaceSNMP field names, with blank values as None.
        """
        values = {field: getattr(self, f'snmp_{field}') for field in self.SNMP_FIELDS}
        return {key: (None if value == '' else value) for key, value in values.items()}

    def clean(self):
        super().clean()
        if self.type == ZabbixHostInterfaceTypeChoices.SNMP:
            errors = snmp_errors(self.get_snmp_values(), prefix='snmp_')
            if errors:
                raise ValidationError(errors)
        else:
            # SNMP settings are irrelevant for other interface types
            for field in self.SNMP_FIELDS:
                default = self._meta.get_field(f'snmp_{field}').get_default()
                setattr(self, f'snmp_{field}', default)
