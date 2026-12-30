from django.db import migrations
from pathlib import Path


class Migration(migrations.Migration):
    dependencies = [("studio", "0003_authority")]
    operations = [
        migrations.RunSQL(Path(__file__).with_name("boundaries.sql").read_text())
    ]
