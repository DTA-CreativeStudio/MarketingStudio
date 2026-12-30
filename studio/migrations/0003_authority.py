from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("studio", "0002_runtime")]
    operations = [
        migrations.RunSQL("""
 GRANT UPDATE(dual,version) ON tenant TO studio_app;
 CREATE POLICY review_authority ON tenant FOR UPDATE TO studio_app
 USING(id=nullif(current_setting('studio.tenant',true),'')::uuid AND NOT private);
 """)
    ]
