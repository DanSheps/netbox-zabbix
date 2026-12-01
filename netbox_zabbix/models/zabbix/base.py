from django.db import models
from django.db.models import Q
from django.utils.translation import gettext as _


class ZabbixID(models.Model):
    zid = models.PositiveBigIntegerField(
        verbose_name=_('Zabbix Object ID'),
        help_text=_('The unique identifier for this object in Zabbix.'),
        null=True,
        blank=True,
    )

    class Meta:
        abstract = True

    @classmethod
    def instantiate(cls, server, entry, key_field):
        return cls(
            zid=entry.get(key_field),
            server=server,
        )

    @classmethod
    def get_server_filter(cls, server):
        """
        Return the queryset filter which scopes this model to a single Zabbix server.
        """
        return {'server': server}

    @classmethod
    def get_additional_filter_query_params(cls, server, entry):
        return cls.get_server_filter(server)

    @classmethod
    def get_name_filter(cls, entry):
        """
        Return a Q object matching an existing NetBox object to a Zabbix API entry by name, or None if the entry
        cannot be matched by name.
        """
        name = entry.get(cls.get_name_field_name())
        if not name:
            return None
        return Q(name=name)

    @classmethod
    def get_model_name(cls):
        return cls._meta.model_name.replace('zabbix', '')

    @classmethod
    def get_zid_field_name(cls):
        return f'{cls.get_model_name()}id'

    @classmethod
    def get_name_field_name(cls):
        return 'name'

    @classmethod
    def get_query_flags(cls):
        return {}

    @classmethod
    def get_api_name(cls):
        return f'{cls.get_model_name()}'
