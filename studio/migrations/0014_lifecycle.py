from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("studio", "0013_platform")]
    operations = [
        migrations.RunSQL("""
    -- A retry is only visible after the customer has proved possession of the
    -- verification token. Neither that token nor the email leaves the gateway.
    ALTER TABLE signup ADD COLUMN retry uuid UNIQUE;
    GRANT UPDATE(retry) ON signup TO studio_gateway;
    ALTER TABLE directory_entry ADD COLUMN managed boolean NOT NULL DEFAULT false;
    ALTER TABLE directory_entry ADD COLUMN disabled boolean NOT NULL DEFAULT false;
    GRANT UPDATE(disabled) ON directory_entry TO studio_app;
    ALTER TABLE relay ADD COLUMN due timestamptz;
    CREATE INDEX due_callbacks ON relay(due) WHERE due IS NOT NULL;
    CREATE UNIQUE INDEX service_receipt ON relay(credential,(data->>'ref')) WHERE kind IN ('campaigns','renders');

    CREATE FUNCTION directory_create(address text,identity_hash text) RETURNS integer
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    DECLARE account integer; company uuid:=nullif(current_setting('studio.tenant',true),'')::uuid;
    BEGIN
      IF NOT EXISTS(SELECT FROM public.membership WHERE t=company AND actor=public.studio_actor()
        AND role='owner' AND limited IS NULL AND (until_at IS NULL OR until_at>now())) THEN RETURN NULL; END IF;
      INSERT INTO public.auth_user(username,email,password,is_superuser,is_staff,is_active,date_joined,first_name,last_name)
        VALUES(address,address,'!',false,false,true,now(),'','') RETURNING id INTO account;
      INSERT INTO public.membership(t,actor,role) VALUES(company,account,'guest');
      INSERT INTO public.directory_entry(t,actor,subject,managed) VALUES(company,account,identity_hash,true);
      RETURN account;
    END $$;
    REVOKE ALL ON FUNCTION directory_create(text,text) FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION directory_create(text,text) TO studio_app;

    -- Delete only orphan content after the row-level retention policy and all
    -- referential constraints have permitted the asset deletion.
    CREATE FUNCTION collect_orphan() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    BEGIN
      DELETE FROM public.blob WHERE t=OLD.t AND hash=OLD.hash AND NOT EXISTS
        (SELECT FROM public.asset a WHERE a.t=OLD.t AND a.hash=OLD.hash);
      RETURN OLD;
    END $$;
    CREATE TRIGGER orphan_cleanup AFTER DELETE ON asset FOR EACH ROW EXECUTE FUNCTION collect_orphan();

    CREATE FUNCTION pending_maintenance() RETURNS TABLE(t uuid,b uuid,actor int,id uuid,kind text)
    LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
      SELECT r.t,r.b,c.actor,r.id,'callback' FROM public.relay r JOIN public.capability c ON r.credential=c.id
      JOIN public.membership m ON m.t=r.t AND m.actor=c.actor
      WHERE r.due<=now() AND NOT c.revoked AND c.expires>now() AND m.role='owner'
      AND (m.until_at IS NULL OR m.until_at>now()) AND c.kind='service'
      UNION ALL
      SELECT a.t,a.b,m.actor,a.id,'expiry' FROM public.asset a
      JOIN LATERAL (SELECT actor FROM public.membership WHERE t=a.t AND role='owner' AND
        (until_at IS NULL OR until_at>now()) ORDER BY actor LIMIT 1) m ON true
      WHERE a.created+(SELECT (j.data->>'days')::int FROM public.journal j WHERE j.t=a.t AND j.b=a.b AND
        j.kind='retain' AND j.ref=a.id::text ORDER BY seq DESC LIMIT 1)*interval '1 day'<=now()
      AND NOT coalesce((SELECT (j.data->>'active')::boolean FROM public.journal j WHERE j.t=a.t AND j.b=a.b
        AND j.kind='hold' AND j.ref=a.id::text ORDER BY seq DESC LIMIT 1),false)
      AND NOT EXISTS(SELECT FROM public.audit h WHERE h.t=a.t AND h.b=a.b AND h.action='retention/blocked'
       AND h.target=a.id::text AND h.created>now()-interval '1 hour')
    $$;
    REVOKE ALL ON FUNCTION pending_maintenance() FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION pending_maintenance() TO studio_gateway;
    CREATE FUNCTION monitoring_scopes() RETURNS TABLE(t uuid,b uuid,actor int)
    LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT b.t,b.id,min(m.actor) FROM public.brand b JOIN public.membership m ON m.t=b.t
      WHERE m.role='owner' AND (m.until_at IS NULL OR m.until_at>now()) GROUP BY b.t,b.id
    $$;
    REVOKE ALL ON FUNCTION monitoring_scopes() FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION monitoring_scopes() TO studio_gateway;
    """)
    ]
