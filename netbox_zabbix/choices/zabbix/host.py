from utilities.choices import ChoiceSet


__all__ = (
    'ZabbixHostStatusChoices',
    'ZabbixHostInterfaceTypeChoices',
    'ZabbixHostInterfaceConnectionChoices',
    'ZabbixHostInterfaceSNMPVersionChoices',
    'ZabbixHostInterfaceSNMPSecurityChoices',
    'ZabbixHostInterfaceSNMPAuthProtocolChoices',
    'ZabbixHostInterfaceSNMPPrivacyProtocolChoices',
    'ZabbixHostMacroTypeChoices',
)


class ZabbixChoiceSet(ChoiceSet):
    """
    ChoiceSet with a bidirectional mapping to the values used by the Zabbix API.
    """

    CHOICES = ()
    MAPPING = {}

    @classmethod
    def from_zabbix(cls, value):
        if value is None:
            return None
        return cls.MAPPING.get(str(value))

    @classmethod
    def to_zabbix(cls, value):
        for zabbix_value, netbox_value in cls.MAPPING.items():
            if netbox_value == value:
                return zabbix_value
        return None


class ZabbixHostStatusChoices(ZabbixChoiceSet):
    """
    Choices for Zabbix host status.
    """

    MONITORED = 'monitored'
    UNMONITORED = 'unmonitored'

    CHOICES = (
        (MONITORED, 'Monitored', 'green'),
        (UNMONITORED, 'Unmonitored', 'red'),
    )

    MAPPING = {
        '0': MONITORED,
        '1': UNMONITORED,
    }


class ZabbixHostInterfaceTypeChoices(ZabbixChoiceSet):
    """
    Choices for Zabbix host interface types.
    """

    AGENT = 'Agent'
    IPMI = 'IPMI'
    JMX = 'JMX'
    SNMP = 'SNMP'

    CHOICES = (
        (AGENT, 'Agent'),
        (IPMI, 'IPMI'),
        (JMX, 'JMX'),
        (SNMP, 'SNMP'),
    )

    MAPPING = {
        '1': AGENT,
        '2': SNMP,
        '3': IPMI,
        '4': JMX,
    }


class ZabbixHostInterfaceConnectionChoices(ChoiceSet):
    """
    Choices for Zabbix host interface connection types.
    """

    DNS = 'DNS'
    IP = 'IP'

    CHOICES = (
        (DNS, 'DNS'),
        (IP, 'IP Address'),
    )


class ZabbixHostInterfaceSNMPVersionChoices(ZabbixChoiceSet):
    """
    Choices for Zabbix SNMP interface versions (values match the Zabbix API).
    """

    V1 = '1'
    V2 = '2'
    V3 = '3'

    CHOICES = (
        (V1, 'SNMP v1'),
        (V2, 'SNMP v2c'),
        (V3, 'SNMP v3'),
    )

    MAPPING = {
        '1': V1,
        '2': V2,
        '3': V3,
    }


class ZabbixHostInterfaceSNMPSecurityChoices(ZabbixChoiceSet):
    """
    Choices for Zabbix SNMPv3 security levels.
    """

    NANP = 'noAuthNoPriv'
    ANP = 'authNoPriv'
    AP = 'authPriv'

    CHOICES = (
        (NANP, 'No Authentication and No Privacy'),
        (ANP, 'Authentication and No Privacy'),
        (AP, 'Authentication and Privacy'),
    )

    MAPPING = {
        '0': NANP,
        '1': ANP,
        '2': AP,
    }


class ZabbixHostInterfaceSNMPAuthProtocolChoices(ZabbixChoiceSet):
    """
    Choices for Zabbix SNMPv3 authentication protocols.
    """

    MD5 = 'MD5'
    SHA1 = 'SHA1'
    SHA224 = 'SHA224'
    SHA256 = 'SHA256'
    SHA384 = 'SHA384'
    SHA512 = 'SHA512'

    CHOICES = (
        (MD5, 'MD5'),
        (SHA1, 'SHA1'),
        (SHA224, 'SHA224'),
        (SHA256, 'SHA256'),
        (SHA384, 'SHA384'),
        (SHA512, 'SHA512'),
    )

    MAPPING = {
        '0': MD5,
        '1': SHA1,
        '2': SHA224,
        '3': SHA256,
        '4': SHA384,
        '5': SHA512,
    }


class ZabbixHostInterfaceSNMPPrivacyProtocolChoices(ZabbixChoiceSet):
    """
    Choices for Zabbix SNMPv3 privacy protocols.
    """

    DES = 'DES'
    AES128 = 'AES128'
    AES192 = 'AES192'
    AES256 = 'AES256'
    AES192C = 'AES192C'
    AES256C = 'AES256C'

    CHOICES = (
        (DES, 'DES'),
        (AES128, 'AES128'),
        (AES192, 'AES192'),
        (AES256, 'AES256'),
        (AES192C, 'AES192C'),
        (AES256C, 'AES256C'),
    )

    MAPPING = {
        '0': DES,
        '1': AES128,
        '2': AES192,
        '3': AES256,
        '4': AES192C,
        '5': AES256C,
    }


class ZabbixHostMacroTypeChoices(ZabbixChoiceSet):
    """
    Choices for Zabbix user macro types.
    """

    TEXT = 'text'
    SECRET = 'secret'
    VAULT = 'vault'

    CHOICES = (
        (TEXT, 'Text'),
        (SECRET, 'Secret text'),
        (VAULT, 'Vault secret'),
    )

    MAPPING = {
        '0': TEXT,
        '1': SECRET,
        '2': VAULT,
    }
