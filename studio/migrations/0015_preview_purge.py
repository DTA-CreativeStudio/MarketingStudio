from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("studio", "0014_lifecycle")]
    operations = [
        migrations.RunSQL("""
        CREATE TABLE preview_purge(
          t uuid NOT NULL,b uuid NOT NULL,hash text NOT NULL,preview_hash text NOT NULL,
          due timestamptz NOT NULL DEFAULT now(),attempts int NOT NULL DEFAULT 0,
          PRIMARY KEY(t,b,hash,preview_hash), FOREIGN KEY(t,b) REFERENCES brand);
        ALTER TABLE preview_purge ENABLE ROW LEVEL SECURITY;
        ALTER TABLE preview_purge FORCE ROW LEVEL SECURITY;
        CREATE POLICY purge_scope ON preview_purge TO studio_app USING(
          t=nullif(current_setting('studio.tenant',true),'')::uuid AND
          b=nullif(current_setting('studio.brand',true),'')::uuid);
        GRANT SELECT,INSERT,DELETE,UPDATE(due,attempts) ON preview_purge TO studio_app;
        CREATE FUNCTION purge_scopes() RETURNS TABLE(t uuid,b uuid)
        LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
          SELECT p.t,p.b FROM public.preview_purge p WHERE p.due<=now()
          GROUP BY p.t,p.b ORDER BY min(p.due) LIMIT 16
        $$;
        REVOKE ALL ON FUNCTION purge_scopes() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION purge_scopes() TO studio_gateway;
        """)
    ]
