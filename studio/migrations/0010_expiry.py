from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("studio", "0009_operations")]
    operations = [
        migrations.RunSQL("""
    CREATE FUNCTION expired_hold() RETURNS TABLE(t uuid,b uuid,actor int,ref text)
    LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT j.t,j.b,j.actor,j.ref FROM public.journal j
    WHERE j.kind='usage' AND j.data->>'event'='reserve'
      AND (j.data->>'expires')::timestamptz<=now()
      AND NOT EXISTS(SELECT 1 FROM public.journal n WHERE n.t=j.t AND n.kind=j.kind AND n.ref=j.ref AND n.seq>j.seq)
    ORDER BY j.seq LIMIT 1
    $$;
    REVOKE ALL ON FUNCTION expired_hold() FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION expired_hold() TO studio_gateway;
    """)
    ]
