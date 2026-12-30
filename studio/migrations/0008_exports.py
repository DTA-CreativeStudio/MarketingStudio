from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("studio", "0007_workflow_queue")]
    operations = [
        migrations.RunSQL("""
 CREATE TABLE draft_export(
 t uuid,b uuid,id uuid DEFAULT gen_random_uuid(),kind text DEFAULT 'draft' CHECK(kind='draft'),
 source uuid NOT NULL,version int NOT NULL,actor int NOT NULL,fmt text NOT NULL,
 created timestamptz DEFAULT clock_timestamp(),state text DEFAULT 'queued',attempt int DEFAULT 0,
 lease timestamptz,progress int DEFAULT 0,error text,artifact bytea,checksum text,
 PRIMARY KEY(t,b,id),FOREIGN KEY(t,b,kind,source,version) REFERENCES production);
 ALTER TABLE draft_export ENABLE ROW LEVEL SECURITY;
 ALTER TABLE draft_export FORCE ROW LEVEL SECURITY;
 CREATE POLICY drafts ON draft_export TO studio_app USING (
 t=nullif(current_setting('studio.tenant',true),'')::uuid AND
 b=nullif(current_setting('studio.brand',true),'')::uuid AND actor=studio_actor());
 GRANT SELECT,INSERT,UPDATE(state,lease,progress,error,artifact,checksum) ON draft_export TO studio_app;
 CREATE FUNCTION take_export() RETURNS TABLE(t uuid,b uuid,id uuid,actor integer,attempt integer)
 LANGUAGE SQL SECURITY DEFINER SET search_path=pg_catalog,public AS $$
 UPDATE public.draft_export e SET lease=now()+interval '5 minutes',attempt=e.attempt+1,
 state=CASE WHEN e.attempt>=3 THEN 'failed' ELSE 'running' END,progress=5
 WHERE e.ctid=(SELECT q.ctid FROM public.draft_export q WHERE q.state='queued' OR
 (q.state='running' AND q.lease<now()) ORDER BY q.created FOR UPDATE SKIP LOCKED LIMIT 1)
 RETURNING e.t,e.b,e.id,e.actor,e.attempt
 $$;
 REVOKE ALL ON FUNCTION take_export() FROM PUBLIC;
 GRANT EXECUTE ON FUNCTION take_export() TO studio_gateway;
 """)
    ]
