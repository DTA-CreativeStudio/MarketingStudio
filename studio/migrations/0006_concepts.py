from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("studio", "0005_production")]
    operations = [
        migrations.RunSQL(
            """
    CREATE INDEX production_alias ON production USING gin ((data->'metadata'->'concepts')) WHERE kind='source';
    CREATE INDEX production_latest ON production(t,b,kind,id,version DESC);
    """,
            "DROP INDEX production_alias; DROP INDEX production_latest;",
        )
    ]
