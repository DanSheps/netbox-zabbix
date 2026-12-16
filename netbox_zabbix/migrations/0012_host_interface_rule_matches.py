import django.db.models.deletion
from django.db import migrations, models


def forwards(apps, schema_editor):
    ZabbixHost = apps.get_model('netbox_zabbix', 'ZabbixHost')
    ZabbixHostInterface = apps.get_model('netbox_zabbix', 'ZabbixHostInterface')
    ZabbixHostRuleMatch = apps.get_model('netbox_zabbix', 'ZabbixHostRuleMatch')
    ZabbixInterfaceRuleMatch = apps.get_model('netbox_zabbix', 'ZabbixInterfaceRuleMatch')

    ZabbixHostRuleMatch.objects.bulk_create([
        ZabbixHostRuleMatch(rule_id=host.host_rule_id, host_id=host.pk)
        for host in ZabbixHost.objects.exclude(host_rule_id=None)
    ])
    ZabbixInterfaceRuleMatch.objects.bulk_create([
        ZabbixInterfaceRuleMatch(rule_id=iface.interface_rule_id, host_id=iface.host_id, interface_id=iface.pk)
        for iface in ZabbixHostInterface.objects.exclude(interface_rule_id=None)
    ])


def backwards(apps, schema_editor):
    ZabbixHost = apps.get_model('netbox_zabbix', 'ZabbixHost')
    ZabbixHostInterface = apps.get_model('netbox_zabbix', 'ZabbixHostInterface')
    ZabbixHostRuleMatch = apps.get_model('netbox_zabbix', 'ZabbixHostRuleMatch')
    ZabbixInterfaceRuleMatch = apps.get_model('netbox_zabbix', 'ZabbixInterfaceRuleMatch')

    for match in ZabbixHostRuleMatch.objects.order_by('pk'):
        ZabbixHost.objects.filter(pk=match.host_id, host_rule_id=None).update(host_rule_id=match.rule_id)
    for match in ZabbixInterfaceRuleMatch.objects.order_by('pk'):
        ZabbixHostInterface.objects.filter(pk=match.interface_id, interface_rule_id=None).update(
            interface_rule_id=match.rule_id
        )


class Migration(migrations.Migration):

    dependencies = [
        ('netbox_zabbix', '0011_zabbixrule_match_discovered'),
    ]

    operations = [
        migrations.CreateModel(
            name='ZabbixHostRuleMatch',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False)),
                ('created', models.DateTimeField(auto_now_add=True)),
                (
                    'host',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='host_rule_matches',
                        to='netbox_zabbix.zabbixhost',
                    ),
                ),
                (
                    'rule',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='matches',
                        to='netbox_zabbix.zabbixhostrule',
                    ),
                ),
            ],
            options={
                'verbose_name': 'Host Rule Match',
                'verbose_name_plural': 'Host Rule Matches',
                'ordering': ('rule', 'host'),
                'constraints': [
                    models.UniqueConstraint(
                        fields=('rule', 'host'),
                        name='netbox_zabbix_zabbixhostrulematch_unique',
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name='ZabbixInterfaceRuleMatch',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False)),
                ('created', models.DateTimeField(auto_now_add=True)),
                (
                    'host',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='interface_rule_matches',
                        to='netbox_zabbix.zabbixhost',
                    ),
                ),
                (
                    'interface',
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='rule_match',
                        to='netbox_zabbix.zabbixhostinterface',
                    ),
                ),
                (
                    'rule',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='matches',
                        to='netbox_zabbix.zabbixinterfacerule',
                    ),
                ),
            ],
            options={
                'verbose_name': 'Interface Rule Match',
                'verbose_name_plural': 'Interface Rule Matches',
                'ordering': ('rule', 'host'),
            },
        ),
        migrations.RunPython(forwards, backwards),
        migrations.RemoveField(
            model_name='zabbixhost',
            name='host_rule',
        ),
        migrations.RemoveField(
            model_name='zabbixhostinterface',
            name='interface_rule',
        ),
    ]
