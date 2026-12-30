from django.db import migrations
from pathlib import Path


class Migration(migrations.Migration):
    dependencies = [("auth", "0012_alter_user_first_name_max_length")]
    operations = [
        migrations.RunSQL(Path(__file__).with_name("initial.sql").read_text())
    ]
