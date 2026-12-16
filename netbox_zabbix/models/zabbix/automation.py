from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext as _

from extras.conditions import ConditionSet
from netbox.models import PrimaryModel, JobsMixin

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
    'HOST_RULE_OBJECT_MODELS',
    'HOST_RULE_OBJECT_TYPES',
    'ZabbixHostRule',
    'ZabbixHostRuleMatch',
    'ZabbixInterfaceRule',
    'ZabbixInterfaceRuleMatch',
    'snmp_errors',
)


# Models host and interface rules can be evaluated against: the models a Zabbix host can be assigned to
HOST_RULE_OBJECT_MODELS = (
    'dcim.device',
    'dcim.virtualdevicecontext',
    'dcim.virtualchassis',
    'virtualization.virtualmachine',
)

HOST_RULE_OBJECT_TYPES = Q()
for _label in HOST_RULE_OBJECT_MODELS:
    _app_label, _model = _label.split('.')
    HOST_RULE_OBJECT_TYPES |= Q(app_label=_app_label, model=_model)


def snmp_errors(values, prefix=''):
    """
    Validate a set of SNMP settings (keyed by ZabbixHostInterfaceSNMP field names) and return a dict of errors keyed
    by `prefix` + field name.
    """
    errors = {}
    version = values.get('version')
    level = values.get('security_level')
    v3_fields = (
        'context_name',
        'security_name',
        'security_level',
        'auth_protocol',
        'auth_passphrase',
        'priv_protocol',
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


class ZabbixMatchRule(models.Model):
    """
    The object type and conditions selecting the NetBox objects a host or interface rule applies to.
    """

    object_type = models.ForeignKey(
        to=ContentType,
        on_delete=models.CASCADE,
        limit_choices_to=HOST_RULE_OBJECT_TYPES,
        related_name='+',
        verbose_name=_('Object Type'),
        help_text=_('The type of NetBox object the conditions are evaluated against'),
    )
    conditions = models.JSONField(
        verbose_name=_('Conditions'),
        help_text=_(
            'A set of conditions evaluated against the REST API representation of the object, using the same '
            'syntax as event rules. Leave empty to match all objects of the selected type.'
        ),
        blank=True,
        null=True,
    )

    class Meta:
        abstract = True

    @property
    def model(self):
        return self.object_type.model_class() if self.object_type_id else None

    def get_candidates(self):
        """
        Return the named objects of the rule's type. The conditions still need to be evaluated against them.
        """
        model = self.model
        if model is None:
            return None
        return model.objects.exclude(name__isnull=True).exclude(name='')

    def clean(self):
        super().clean()
        errors = {}
        if self.object_type_id and (
            f'{self.object_type.app_label}.{self.object_type.model}' not in HOST_RULE_OBJECT_MODELS
        ):
            errors['object_type'] = _('This rule cannot be applied to this object type.')
        if self.conditions:
            try:
                ConditionSet(self.conditions)
            except (ValueError, TypeError) as e:
                errors['conditions'] = e
        if errors:
            raise ValidationError(errors)


class ZabbixHostRule(JobsMixin, ZabbixMatchRule, PrimaryModel):
    """
    Create a Zabbix host on a server for each NetBox object matching the rule's conditions, and delete the hosts it
    created once the objects no longer match. Templates and host groups are applied to the hosts by rules.
    """

    name = models.CharField(
        max_length=255,
        verbose_name=_('Name'),
    )
    enabled = models.BooleanField(
        verbose_name=_('Enabled'),
        default=True,
        help_text=_('If unchecked, this rule is ignored during synchronization.'),
    )
    server = models.ForeignKey(
        to=ZabbixServer,
        on_delete=models.CASCADE,
        related_name='host_rules',
        verbose_name=_('Zabbix Server'),
        help_text=_('The Zabbix server hosts are created on'),
    )
    weight = models.PositiveSmallIntegerField(
        verbose_name=_('Weight'),
        default=100,
        help_text=_(
            'When several host rules for a server match an object, the rule with the lowest weight creates ' 'the host'
        ),
    )

    # Applied to hosts created by this rule
    proxy = models.ForeignKey(
        to=ZabbixProxy,
        on_delete=models.SET_NULL,
        related_name='host_rules',
        verbose_name=_('Zabbix Proxy'),
        blank=True,
        null=True,
    )
    proxy_group = models.ForeignKey(
        to=ZabbixProxyGroup,
        on_delete=models.SET_NULL,
        related_name='host_rules',
        verbose_name=_('Zabbix Proxy Group'),
        blank=True,
        null=True,
    )

    clone_fields = ('enabled', 'server', 'object_type', 'conditions', 'weight', 'proxy', 'proxy_group')

    class Meta:
        ordering = ('weight', 'name', 'id')
        verbose_name = 'Host Rule'
        verbose_name_plural = 'Host Rules'
        constraints = [
            models.UniqueConstraint(
                fields=('name',),
                name='%(app_label)s_%(class)s_name_unique',
            ),
            models.CheckConstraint(
                name='%(app_label)s_%(class)s_proxy_or_proxy_group',
                condition=Q(proxy__isnull=True) | Q(proxy_group__isnull=True),
                violation_error_message=_('A host may be monitored by a proxy or a proxy group, but not both'),
            ),
        ]

    def __str__(self):
        return f'{self.name}'

    @property
    def rank(self):
        """
        Sort key used to choose between matching host rules: the lowest rank wins.
        """
        return (self.weight, self.name, self.pk or 0)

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


class ZabbixInterfaceRule(JobsMixin, ZabbixMatchRule, PrimaryModel):
    """
    Create a host interface on the Zabbix hosts of NetBox objects matching the rule's conditions, and delete the
    interfaces it created once the objects no longer match.
    """

    name = models.CharField(
        max_length=255,
        verbose_name=_('Name'),
    )
    enabled = models.BooleanField(
        verbose_name=_('Enabled'),
        default=True,
        help_text=_('If unchecked, this rule is ignored during synchronization.'),
    )
    server = models.ForeignKey(
        to=ZabbixServer,
        on_delete=models.CASCADE,
        related_name='interface_rules',
        verbose_name=_('Zabbix Server'),
        help_text=_('Limit the rule to hosts on this server'),
        blank=True,
        null=True,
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
    )

    # SNMP community strings and passphrases are omitted so they aren't exposed in the clone URL
    clone_fields = (
        'enabled', 'server', 'object_type', 'conditions', 'type', 'connection', 'port', 'snmp_version',
        'snmp_bulk', 'snmp_max_repetitions', 'snmp_context_name', 'snmp_security_name', 'snmp_security_level',
        'snmp_auth_protocol', 'snmp_priv_protocol',
    )

    class Meta:
        ordering = ('name', 'id')
        verbose_name = 'Interface Rule'
        verbose_name_plural = 'Interface Rules'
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


class ZabbixHostRuleMatch(models.Model):
    """
    Records that a host rule matches a host's object. A host created by host rules is deleted once no host rule
    matches its object anymore.
    """
    rule = models.ForeignKey(
        to=ZabbixHostRule,
        on_delete=models.CASCADE,
        related_name='matches',
    )
    host = models.ForeignKey(
        to='netbox_zabbix.ZabbixHost',
        on_delete=models.CASCADE,
        related_name='host_rule_matches',
    )
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('rule', 'host')
        verbose_name = 'Host Rule Match'
        verbose_name_plural = 'Host Rule Matches'
        constraints = [
            models.UniqueConstraint(
                fields=('rule', 'host'),
                name='%(app_label)s_%(class)s_unique',
            ),
        ]

    def __str__(self):
        return f'{self.rule} – {self.host}'


class ZabbixInterfaceRuleMatch(models.Model):
    """
    Records that an interface rule created an interface on a host for a matching object. The interface is deleted once
    the object no longer matches the rule.
    """
    rule = models.ForeignKey(
        to=ZabbixInterfaceRule,
        on_delete=models.CASCADE,
        related_name='matches',
    )
    host = models.ForeignKey(
        to='netbox_zabbix.ZabbixHost',
        on_delete=models.CASCADE,
        related_name='interface_rule_matches',
    )
    interface = models.OneToOneField(
        to='netbox_zabbix.ZabbixHostInterface',
        on_delete=models.CASCADE,
        related_name='rule_match',
    )
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('rule', 'host')
        verbose_name = 'Interface Rule Match'
        verbose_name_plural = 'Interface Rule Matches'

    def __str__(self):
        return f'{self.rule} – {self.host}'
