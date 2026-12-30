from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("studio", "0004_boundaries")]
    operations = [
        migrations.RunSQL("""
    CREATE TABLE production(
      t uuid,b uuid,kind text,id uuid,version int CHECK(version>0),
      actor integer NOT NULL,created timestamptz DEFAULT clock_timestamp(),
      data jsonb NOT NULL,
      search tsvector GENERATED ALWAYS AS
        (to_tsvector('english',coalesce(data->>'title','') || ' ' || coalesce(data->>'text',''))) STORED,
      PRIMARY KEY(t,b,kind,id,version),FOREIGN KEY(t,b) REFERENCES brand);
    CREATE INDEX source_text ON production USING gin(search) WHERE kind='source';
    ALTER TABLE production ENABLE ROW LEVEL SECURITY;
    ALTER TABLE production FORCE ROW LEVEL SECURITY;
    CREATE POLICY workspace ON production TO studio_app USING(
      t=nullif(current_setting('studio.tenant',true),'')::uuid AND
      b=nullif(current_setting('studio.brand',true),'')::uuid);
    GRANT SELECT,INSERT ON production TO studio_app;
    """)
    ]
