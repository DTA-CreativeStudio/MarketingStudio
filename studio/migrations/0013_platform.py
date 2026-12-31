from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("studio", "0012_controls")]
    operations = [
        migrations.RunSQL("""
    CREATE TABLE capability(
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(), t uuid NOT NULL,b uuid NOT NULL,
      actor int NOT NULL REFERENCES auth_user, kind text NOT NULL,
      secret text UNIQUE, data jsonb NOT NULL, expires timestamptz, revoked boolean DEFAULT false,UNIQUE(t,b,id),
      FOREIGN KEY(t,b) REFERENCES brand);
    CREATE TABLE relay(
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(), t uuid NOT NULL,b uuid NOT NULL,
      credential uuid NOT NULL REFERENCES capability, kind text NOT NULL,
      data jsonb NOT NULL, state text DEFAULT 'queued',attempt int DEFAULT 0,
      updated timestamptz DEFAULT now(), FOREIGN KEY(t,b) REFERENCES brand,
      FOREIGN KEY(t,b,credential) REFERENCES capability(t,b,id));
    CREATE TABLE directory_entry(
      t uuid REFERENCES tenant,actor int REFERENCES auth_user,subject text UNIQUE NOT NULL,
      PRIMARY KEY(t,actor));
    CREATE TABLE api_window(t uuid PRIMARY KEY REFERENCES tenant,minute timestamptz, used int);
    DO $$ DECLARE tab text; BEGIN
      FOREACH tab IN ARRAY ARRAY['capability','relay','directory_entry','api_window'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',tab);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',tab);
        EXECUTE format('CREATE POLICY tenant_boundary ON %I TO studio_app USING(t=nullif(current_setting(''studio.tenant'',true),'''')::uuid' ||
         CASE WHEN tab IN ('capability','relay') THEN ' AND b=nullif(current_setting(''studio.brand'',true),'''')::uuid' ELSE '' END || ')',tab);
        EXECUTE format('GRANT SELECT,INSERT ON %I TO studio_app',tab);
      END LOOP;
    END $$;
    GRANT UPDATE(revoked,expires) ON capability TO studio_app;
    GRANT UPDATE ON relay,api_window TO studio_app;
    GRANT SELECT ON capability,directory_entry TO studio_gateway;
    CREATE POLICY lookup_key ON capability FOR SELECT TO studio_gateway USING(
       secret=nullif(current_setting('studio.credential',true),'') OR (kind='case' AND actor=studio_actor()));
    CREATE POLICY lookup_identity ON directory_entry FOR SELECT TO studio_gateway USING(
       subject=nullif(current_setting('studio.subject',true),''));
    GRANT SELECT(id,is_staff,is_active) ON auth_user TO studio_app;
    CREATE FUNCTION verified_member(member_id int,domain text) RETURNS boolean
    LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
      SELECT EXISTS(SELECT FROM public.auth_user u JOIN public.membership m ON m.actor=u.id
        WHERE m.t=nullif(current_setting('studio.tenant',true),'')::uuid AND m.actor=member_id
        AND m.role!='revoked' AND u.is_active AND NOT u.is_staff AND lower(split_part(u.email,'@',2))=domain)
    $$;
    REVOKE ALL ON FUNCTION verified_member(int,text) FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION verified_member(int,text) TO studio_app;
    CREATE INDEX relay_queue ON relay(credential,state,updated);
    CREATE INDEX credential_scope ON capability(t,b,kind);
    CREATE FUNCTION public_scopes() RETURNS TABLE(t uuid,b uuid)
    LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
      SELECT b.t,b.id FROM public.brand b JOIN public.tenant x ON x.id=b.t
      WHERE NOT x.private AND EXISTS(SELECT FROM public.auth_user WHERE id=public.studio_actor() AND is_staff AND is_active)
    $$;
    REVOKE ALL ON FUNCTION public_scopes() FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION public_scopes() TO studio_gateway;
    GRANT DELETE ON asset TO studio_app;
    CREATE POLICY expired_asset ON asset AS RESTRICTIVE FOR DELETE TO studio_app USING(
      rights->>'consent'='false' AND NOT coalesce((SELECT (j.data->>'active')::boolean FROM journal j
      WHERE j.t=asset.t AND j.b=asset.b AND j.kind='hold' AND j.ref=asset.id::text ORDER BY seq DESC LIMIT 1),false)
      AND created+(SELECT (j.data->>'days')::int FROM journal j WHERE j.t=asset.t AND j.b=asset.b
      AND j.kind='retain' AND j.ref=asset.id::text ORDER BY seq DESC LIMIT 1)*interval '1 day'<=now());
    """)
    ]
