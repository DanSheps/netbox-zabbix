import re

from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext as _

from ipam.models import IPAddress
from netbox.models import PrimaryModel, NetBoxModel, JobsMixin

from netbox_zabbix.choices.zabbix import (
    ZabbixHostInterfaceTypeChoices,
    ZabbixHostInterfaceConnectionChoices,
    ZabbixHostStatusChoices,
    ZabbixHostInterfaceSNMPVersionChoices,
    ZabbixHostInterfaceSNMPAuthProtocolChoices,
    ZabbixHostInterfaceSNMPSecurityChoices,
    ZabbixHostInterfaceSNMPPrivacyProtocolChoices,
    ZabbixHostMacroTypeChoices,
)
from netbox_zabbix.constants import ZABBIX_ASSIGNMENT_MODELS
from netbox_zabbix.models.zabbix.base import ZabbixID
from netbox_zabbix.models.zabbix.server import (
    ZabbixServer,
    ZabbixProxy,
    ZabbixProxyGroup,
)


__all__ = (
    'MACRO_RE',
    'ZabbixHostGroup',
    'ZabbixHost',
    'ZabbixHostInterface',
    'ZabbixHostInterfaceSNMP',
    'ZabbixHostMacro',
)

# A Zabbix user macro: {$NAME} or {$NAME:context}
MACRO_RE = re.compile(r'^\{\$[A-Z0-9_.]+(:.*)?\}$', re.DOTALL)


def _blank(field):
    return Q(**{f'{field}__isnull': True}) | Q(**{field: ''})


def _set(field):
    return Q(**{f'{field}__isnull': False}) & ~Q(**{field: ''})


class ZabbixHostGroup(ZabbixID, PrimaryModel):
    name = models.CharField(
        max_length=255,
        verbose_name=_('Name'),
    )
    server = models.ForeignKey(
        to=ZabbixServer,
        on_delete=models.CASCADE,
        related_name='host_groups',
        verbose_name=_('Zabbix Server'),
    )

    class Meta:
        ordering = ('name',)
        verbose_name = 'Host Group'
        verbose_name_plural = 'Host Groups'
        constraints = [
            models.UniqueConstraint(
                fields=('server', 'zid'),
                name='%(app_label)s_%(class)s_server_zid_unique',
            ),
            models.UniqueConstraint(
                fields=('server', 'name'),
                name='%(app_label)s_%(class)s_server_name_unique',
            ),
        ]

    def __str__(self):
        return f'{self.name}'

    @classmethod
    def get_zid_field_name(cls):
        return 'groupid'


class ZabbixHost(JobsMixin, ZabbixID, PrimaryModel):
    server = models.ForeignKey(
        to=ZabbixServer,
        on_delete=models.CASCADE,
        related_name='hosts',
        verbose_name=_('Zabbix Server'),
    )
    status = models.CharField(
        choices=ZabbixHostStatusChoices,
        max_length=20,
        default=ZabbixHostStatusChoices.MONITORED,
        verbose_name=_('Status'),
    )
    proxy = models.ForeignKey(
        to=ZabbixProxy,
        on_delete=models.SET_NULL,
        related_name='hosts',
        verbose_name=_('Zabbix Proxy'),
        blank=True,
        null=True,
    )
    proxy_group = models.ForeignKey(
        to=ZabbixProxyGroup,
        on_delete=models.SET_NULL,
        related_name='hosts',
        verbose_name=_('Zabbix Proxy Group'),
        blank=True,
        null=True,
    )
    groups = models.ManyToManyField(
        to='ZabbixHostGroup',
        related_name='hosts',
        verbose_name=_('Host Groups'),
        blank=True,
    )
    templates = models.ManyToManyField(
        to='netbox_zabbix.ZabbixTemplate',
        related_name='hosts',
        verbose_name=_('Templates'),
        blank=True,
    )
    assigned_object_type = models.ForeignKey(
        to=ContentType,
        limit_choices_to=ZABBIX_ASSIGNMENT_MODELS,
        on_delete=models.CASCADE,
        related_name='+',
        blank=True,
        null=True,
    )
    assigned_object_id = models.PositiveBigIntegerField(blank=True, null=True)
    assigned_object = GenericForeignKey(
        ct_field='assigned_object_type', fk_field='assigned_object_id'
    )
    last_synced = models.DateTimeField(
        null=True,
        blank=True,
        help_text=_('Last synchronization timestamp'),
    )
    discovered = models.BooleanField(
        default=False,
        editable=False,
        verbose_name=_('Discovered'),
        help_text=_(
            'Created in Zabbix from a host prototype by low-level discovery. Discovered hosts are pulled from Zabbix; '
            'only changes to their macros made in NetBox are pushed.'
        ),
    )
    host_rule = models.ForeignKey(
        to='netbox_zabbix.ZabbixHostRule',
        on_delete=models.SET_NULL,
        related_name='hosts',
        verbose_name=_('Host Rule'),
        help_text=_('The host rule which created this host. It is deleted when it no longer matches.'),
        blank=True,
        null=True,
        editable=False,
    )

    class Meta:
        ordering = (
            'server',
            'assigned_object_type',
            'assigned_object_id',
        )
        verbose_name = 'Host'
        verbose_name_plural = 'Hosts'
        constraints = [
            models.UniqueConstraint(
                fields=(
                    'server',
                    'zid',
                ),
                name='%(app_label)s_%(class)s_server_zid_unique',
            ),
            models.UniqueConstraint(
                fields=(
                    'server',
                    'assigned_object_type',
                    'assigned_object_id',
                ),
                name='%(app_label)s_%(class)s_server_assigned_object_unique',
                nulls_distinct=False,
            ),
            models.CheckConstraint(
                name='%(app_label)s_%(class)s_assigned_object_not_null',
                condition=models.Q(assigned_object_type__isnull=False)
                & models.Q(assigned_object_id__isnull=False),
                violation_error_message=_('The assigned object cannot be null'),
            ),
            models.CheckConstraint(
                name='%(app_label)s_%(class)s_proxy_or_proxy_group',
                condition=models.Q(proxy__isnull=True)
                | models.Q(proxy_group__isnull=True),
                violation_error_message=_(
                    'A host may be monitored by a proxy or a proxy group, but not both'
                ),
            ),
        ]

    @classmethod
    def get_query_flags(cls):
        return {
            'output': 'extend',
            'selectHostGroups': 'extend',
            'selectInterfaces': 'extend',
            'selectParentTemplates': 'extend',
        }

    @classmethod
    def get_name_field_name(cls):
        return 'host'

    @classmethod
    def get_name_filter(cls, entry):
        name = entry.get(cls.get_name_field_name())
        if not name:
            return None
        return (
            Q(devices__name=name)
            | Q(vdcs__name=name)
            | Q(virtual_machines__name=name)
            | Q(virtual_chassis__name=name)
        )

    def __str__(self):
        if self.assigned_object_type and self.assigned_object_id:
            return f'{self.assigned_object.name}'
        return ''

    @property
    def name(self):
        return str(self)

    @classmethod
    def pending_changes_q(cls):
        """
        Q object matching hosts which have been modified in NetBox (directly, or via one of their interfaces, SNMP
        settings or macros) since they were last synchronized with Zabbix. Only the macros of discovered hosts are
        pushed, so only changes to their macros are pending.
        """
        return (
            Q(discovered=False) & (
                Q(last_synced__isnull=True)
                | Q(last_updated__gt=F('last_synced'))
                | Q(interfaces__last_updated__gt=F('last_synced'))
                | Q(interfaces__snmp__last_updated__gt=F('last_synced'))
                | Q(macros__last_updated__gt=F('last_synced'))
            )
        ) | (
            Q(discovered=True, zid__isnull=False) & Q(macros__last_updated__gt=F('last_synced'))
        )

    @property
    def has_pending_changes(self):
        """
        True if this host (or any of its interfaces) has been modified in NetBox since the last successful sync.
        """
        if self.pk is None:
            return True
        return ZabbixHost.objects.filter(pk=self.pk).filter(self.pending_changes_q()).exists()

    @property
    def zabbix_host(self):
        return self

    def get_sync_error(self):
        """
        Return the reason this host cannot be synchronized on demand, or None if it can.
        """
        if not self.server.enabled:
            return _('The Zabbix server for this host is disabled.')
        if not self.has_pending_changes:
            return _('This host has no pending changes.')
        return None

    def get_pending_objectchanges(self):
        """
        Return the change records of this host, its interfaces, SNMP settings and macros made since it was last
        synchronized with Zabbix. Only the macros of discovered hosts are pushed, so only their changes are pending.
        """
        from core.models import ObjectChange

        if self.pk is None:
            return ObjectChange.objects.none()
        if self.discovered:
            objects = ((ZabbixHostMacro, self.macros.values('pk')),)
        else:
            interfaces = self.interfaces.values_list('pk', flat=True)
            objects = (
                (ZabbixHost, [self.pk]),
                (ZabbixHostInterface, interfaces),
                (ZabbixHostInterfaceSNMP, ZabbixHostInterfaceSNMP.objects.filter(interface__host=self).values('pk')),
                (ZabbixHostMacro, self.macros.values('pk')),
            )
        query = Q()
        for model, pks in objects:
            query |= Q(changed_object_type=ContentType.objects.get_for_model(model), changed_object_id__in=pks)
        queryset = ObjectChange.objects.filter(query)
        if self.last_synced is not None:
            queryset = queryset.filter(time__gt=self.last_synced)
        return queryset.order_by('-time')

    def clean(self):
        super().clean()
        errors = {}
        if self.proxy and self.proxy_group:
            errors['proxy_group'] = _(
                'A host may be monitored by a proxy or a proxy group, but not both.'
            )
        if self.server_id:
            if self.proxy and self.proxy.server_id != self.server_id:
                errors['proxy'] = _(
                    'The proxy must belong to the same Zabbix server as the host.'
                )
            if self.proxy_group and self.proxy_group.server_id != self.server_id:
                errors['proxy_group'] = _(
                    'The proxy group must belong to the same Zabbix server as the host.'
                )
        if errors:
            raise ValidationError(errors)


class ZabbixHostInterface(JobsMixin, ZabbixID, PrimaryModel):
    host = models.ForeignKey(
        to=ZabbixHost,
        on_delete=models.CASCADE,
        related_name='interfaces',
        verbose_name=_('Host'),
    )
    type = models.CharField(
        choices=ZabbixHostInterfaceTypeChoices,
        max_length=10,
        verbose_name=_('Interface Type'),
    )
    main = models.BooleanField(
        default=True,
        verbose_name=_('Default'),
        help_text=_('Whether this is the default interface of its type on the host'),
    )
    connection = models.CharField(
        choices=ZabbixHostInterfaceConnectionChoices,
        max_length=3,
        verbose_name=_('Connect via'),
    )
    ip = models.ForeignKey(
        to=IPAddress,
        on_delete=models.SET_NULL,
        related_name='zabbix_host_interfaces',
        verbose_name=_('IP Address'),
        blank=True,
        null=True,
    )
    dns = models.CharField(
        max_length=255,
        verbose_name=_('DNS Name'),
        blank=True,
        null=True,
    )
    port = models.CharField(
        max_length=64,
        verbose_name=_('Port'),
        help_text=_('Port number or Zabbix user macro'),
        blank=True,
        null=True,
    )
    interface_rule = models.ForeignKey(
        to='netbox_zabbix.ZabbixInterfaceRule',
        on_delete=models.SET_NULL,
        related_name='interfaces',
        verbose_name=_('Interface Rule'),
        help_text=_('The interface rule which created this interface. It is deleted when it no longer matches.'),
        blank=True,
        null=True,
        editable=False,
    )

    class Meta:
        ordering = ('host', 'type', 'connection', 'ip', 'id')
        verbose_name = 'Host Interface'
        verbose_name_plural = 'Host Interfaces'
        constraints = [
            models.UniqueConstraint(
                fields=('host', 'zid'),
                name='%(app_label)s_%(class)s_host_zid_unique',
            ),
        ]

    @classmethod
    def get_query_flags(cls):
        return {'output': 'extend'}

    @classmethod
    def get_zid_field_name(cls):
        return 'interfaceid'

    @classmethod
    def instantiate(cls, server, entry, key_field):
        try:
            host = ZabbixHost.objects.get(zid=entry.get('hostid'), server=server)
            return cls(host=host, zid=entry.get(key_field))
        except ZabbixHost.DoesNotExist:
            return None

    @classmethod
    def get_server_filter(cls, server):
        return {'host__server': server}

    @classmethod
    def get_name_filter(cls, entry):
        return None

    def __str__(self):
        if self.host_id:
            return f'{self.host} ({self.type})'
        return ''

    @property
    def zabbix_host(self):
        return self.host

    def clean(self):
        super().clean()
        if (
            self.connection == ZabbixHostInterfaceConnectionChoices.IP
            and not self.ip
        ):
            raise ValidationError(
                {'ip': _('An IP address is required when connecting via IP.')}
            )
        if (
            self.connection == ZabbixHostInterfaceConnectionChoices.DNS
            and not self.dns
        ):
            raise ValidationError(
                {'dns': _('A DNS name is required when connecting via DNS.')}
            )


class ZabbixHostMacro(JobsMixin, ZabbixID, PrimaryModel):
    host = models.ForeignKey(
        to=ZabbixHost,
        on_delete=models.CASCADE,
        related_name='macros',
        verbose_name=_('Host'),
    )
    macro = models.CharField(
        max_length=255,
        verbose_name=_('Macro'),
        help_text=_('Macro name, e.g. {$SNMP_COMMUNITY} or {$IF.MONITOR:"Gi0/1"}'),
    )
    value = models.TextField(
        verbose_name=_('Value'),
        blank=True,
    )
    type = models.CharField(
        choices=ZabbixHostMacroTypeChoices,
        max_length=10,
        default=ZabbixHostMacroTypeChoices.TEXT,
        verbose_name=_('Type'),
    )
    rule = models.ForeignKey(
        to='netbox_zabbix.ZabbixRule',
        on_delete=models.SET_NULL,
        related_name='macros',
        verbose_name=_('Rule'),
        help_text=_('The rule which manages this macro. It is deleted when no longer matched by the rule.'),
        blank=True,
        null=True,
        editable=False,
    )

    class Meta:
        ordering = ('host', 'macro', 'id')
        verbose_name = 'Host Macro'
        verbose_name_plural = 'Host Macros'
        constraints = [
            models.UniqueConstraint(
                fields=('host', 'zid'),
                name='%(app_label)s_%(class)s_host_zid_unique',
            ),
            models.UniqueConstraint(
                fields=('host', 'macro'),
                name='%(app_label)s_%(class)s_host_macro_unique',
            ),
        ]

    @classmethod
    def get_query_flags(cls):
        return {'output': 'extend'}

    @classmethod
    def get_api_name(cls):
        return 'usermacro'

    @classmethod
    def get_zid_field_name(cls):
        return 'hostmacroid'

    @classmethod
    def get_name_field_name(cls):
        return 'macro'

    @classmethod
    def instantiate(cls, server, entry, key_field):
        host = ZabbixHost.objects.filter(zid=entry.get('hostid'), server=server).first()
        if host is None:
            return None
        return cls(host=host, zid=entry.get(key_field))

    @classmethod
    def get_server_filter(cls, server):
        return {'host__server': server}

    @classmethod
    def get_name_filter(cls, entry):
        if not entry.get('macro') or not entry.get('hostid'):
            return None
        return Q(host__zid=entry.get('hostid'), macro=entry.get('macro'))

    def __str__(self):
        return f'{self.macro}'

    @property
    def zabbix_host(self):
        return self.host

    @property
    def display_value(self):
        """
        The value, masked for secret macros.
        """
        if self.type == ZabbixHostMacroTypeChoices.SECRET and self.value:
            return '********'
        return self.value

    def clean(self):
        super().clean()
        if self.macro and not MACRO_RE.match(self.macro):
            raise ValidationError({
                'macro': _('Invalid macro name. Use {$NAME} or {$NAME:context}, where NAME consists of uppercase '
                           'letters, digits, underscores and dots.')
            })


class ZabbixHostInterfaceSNMP(NetBoxModel):
    interface = models.OneToOneField(
        to=ZabbixHostInterface,
        on_delete=models.CASCADE,
        related_name='snmp',
        verbose_name=_('Interface'),
    )
    version = models.CharField(
        choices=ZabbixHostInterfaceSNMPVersionChoices,
        max_length=3,
        verbose_name=_('SNMP Version'),
    )
    bulk = models.BooleanField(
        default=True,
        verbose_name=_('Use bulk requests'),
    )
    max_repetitions = models.PositiveIntegerField(
        default=10,
        verbose_name=_('Max repetitions'),
        help_text=_('Max repetition count for native SNMP bulk requests'),
    )
    community = models.CharField(
        max_length=255,
        verbose_name=_('Community String'),
        blank=True,
        null=True,
    )
    context_name = models.CharField(
        max_length=255,
        verbose_name=_('Context Name'),
        blank=True,
        null=True,
    )
    security_name = models.CharField(
        max_length=255,
        verbose_name=_('Security Name'),
        blank=True,
        null=True,
    )
    security_level = models.CharField(
        choices=ZabbixHostInterfaceSNMPSecurityChoices,
        max_length=15,
        verbose_name=_('Security Level'),
        blank=True,
        null=True,
    )
    auth_protocol = models.CharField(
        choices=ZabbixHostInterfaceSNMPAuthProtocolChoices,
        max_length=10,
        verbose_name=_('Authentication Protocol'),
        blank=True,
        null=True,
    )
    auth_passphrase = models.CharField(
        max_length=255,
        verbose_name=_('Authentication Passphrase'),
        blank=True,
        null=True,
    )
    priv_protocol = models.CharField(
        choices=ZabbixHostInterfaceSNMPPrivacyProtocolChoices,
        max_length=10,
        verbose_name=_('Privacy Protocol'),
        blank=True,
        null=True,
    )
    priv_passphrase = models.CharField(
        max_length=255,
        verbose_name=_('Privacy Passphrase'),
        blank=True,
        null=True,
    )

    class Meta:
        ordering = ('interface',)
        verbose_name = 'Host Interface SNMP'
        verbose_name_plural = 'Host Interface SNMP'
        constraints = [
            # SNMPv1/v2c: no SNMPv3 attributes may be set
            models.CheckConstraint(
                name='%(app_label)s_%(class)s_v1_v2_fields',
                condition=~Q(
                    version__in=(
                        ZabbixHostInterfaceSNMPVersionChoices.V1,
                        ZabbixHostInterfaceSNMPVersionChoices.V2,
                    )
                )
                | (
                    _blank('context_name')
                    & _blank('security_name')
                    & _blank('security_level')
                    & _blank('auth_protocol')
                    & _blank('auth_passphrase')
                    & _blank('priv_protocol')
                    & _blank('priv_passphrase')
                ),
                violation_error_message=_(
                    'SNMPv3 attributes cannot be set for SNMPv1/v2c interfaces'
                ),
            ),
            # SNMPv3: no community, security level required
            models.CheckConstraint(
                name='%(app_label)s_%(class)s_v3_fields',
                condition=~Q(version=ZabbixHostInterfaceSNMPVersionChoices.V3)
                | (_blank('community') & _set('security_level')),
                violation_error_message=_(
                    'SNMPv3 interfaces require a security level and cannot have a community'
                ),
            ),
            models.CheckConstraint(
                name='%(app_label)s_%(class)s_security_level_fields',
                condition=(
                    _blank('security_level')
                    | (
                        Q(
                            security_level=ZabbixHostInterfaceSNMPSecurityChoices.NANP
                        )
                        & _blank('auth_protocol')
                        & _blank('auth_passphrase')
                        & _blank('priv_protocol')
                        & _blank('priv_passphrase')
                    )
                    | (
                        Q(
                            security_level=ZabbixHostInterfaceSNMPSecurityChoices.ANP
                        )
                        & _set('auth_protocol')
                        & _blank('priv_protocol')
                        & _blank('priv_passphrase')
                    )
                    | (
                        Q(
                            security_level=ZabbixHostInterfaceSNMPSecurityChoices.AP
                        )
                        & _set('auth_protocol')
                        & _set('priv_protocol')
                    )
                ),
                violation_error_message=_(
                    'Authentication/privacy attributes do not match the security level'
                ),
            ),
        ]

    def __str__(self):
        return f'{self.interface}'

    def get_absolute_url(self):
        return self.interface.get_absolute_url()

    @property
    def zabbix_host(self):
        return self.interface.host
