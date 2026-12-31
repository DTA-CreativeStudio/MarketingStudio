from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("studio", "0010_expiry")]
    operations = [
        migrations.RunSQL("""
    -- Draft exports stay actor-private. A submitted proof is readable only
    -- through its exact job ID after the author shares it for review.
    CREATE FUNCTION submitted_proof(job_id uuid)
    RETURNS TABLE(source uuid,version integer,fmt text,checksum text,artifact bytea)
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT e.source,e.version,e.fmt,e.checksum,e.artifact
    FROM public.draft_export e JOIN public.membership m ON m.t=e.t AND m.actor=public.studio_actor()
    WHERE e.id=job_id AND e.state='succeeded' AND e.fmt IN ('png','jpeg','mp4')
    AND e.t=nullif(current_setting('studio.tenant',true),'')::uuid
    AND e.b=nullif(current_setting('studio.brand',true),'')::uuid
    AND (m.limited IS NULL OR m.limited=e.b) AND (m.until_at IS NULL OR m.until_at>now())
    AND (e.actor=m.actor OR (m.role IN ('reviewer','owner','admin','publisher') AND EXISTS(
      SELECT FROM public.production p WHERE p.t=e.t AND p.b=e.b AND p.kind='publication' AND p.data->>'job'=e.id::text AND p.actor=e.actor)))
    $$;
    REVOKE ALL ON FUNCTION submitted_proof(uuid) FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION submitted_proof(uuid) TO studio_app;
    """)
    ]
