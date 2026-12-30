from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("studio", "0006_concepts")]
    operations = [
        migrations.RunSQL("""
    CREATE TABLE workflow_queue(
      t uuid,b uuid,kind text DEFAULT 'workflow' CHECK(kind='workflow'),id uuid,
      version int, actor int NOT NULL,created timestamptz DEFAULT clock_timestamp(),
      PRIMARY KEY(t,b,id,version),
      FOREIGN KEY(t,b,kind,id,version) REFERENCES production);
    ALTER TABLE workflow_queue ENABLE ROW LEVEL SECURITY;
    ALTER TABLE workflow_queue FORCE ROW LEVEL SECURITY;
    CREATE POLICY produce ON workflow_queue FOR INSERT TO studio_app WITH CHECK(
        t=nullif(current_setting('studio.tenant',true),'')::uuid AND
        b=nullif(current_setting('studio.brand',true),'')::uuid AND actor=studio_actor());
    GRANT INSERT ON workflow_queue TO studio_app;
    -- The loopback worker can take just one identifier. No tenant content
    -- crosses this boundary. Transaction rollback restores the queue row.
    CREATE FUNCTION take_workflow() RETURNS SETOF workflow_queue
    LANGUAGE SQL SECURITY DEFINER SET search_path=pg_catalog,public AS $$
        DELETE FROM public.workflow_queue WHERE ctid=(
          SELECT ctid FROM public.workflow_queue ORDER BY created FOR UPDATE SKIP LOCKED LIMIT 1
        ) RETURNING *
    $$;
    REVOKE ALL ON FUNCTION take_workflow() FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION take_workflow() TO studio_gateway;
    """)
    ]
