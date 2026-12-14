from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('netbox_zabbix', '0007_rules_macros'),
    ]

    operations = [
        migrations.AddField(
            model_name='zabbixhost',
            name='discovered',
            field=models.BooleanField(
                default=False,
                editable=False,
                help_text=(
                    'Created in Zabbix from a host prototype by low-level discovery. Discovered hosts are only pulled '
                    'from Zabbix; changes made in NetBox are never pushed.'
                ),
                verbose_name='Discovered',
            ),
        ),
    ]
