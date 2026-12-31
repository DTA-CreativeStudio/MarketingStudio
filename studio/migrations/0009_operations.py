from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("studio", "0008_exports")]
    operations = [
        migrations.RunSQL("""
    CREATE FUNCTION next_publication() RETURNS TABLE(t uuid,b uuid,id uuid,actor int)
    LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    WITH latest AS (SELECT DISTINCT ON(t,b,id) * FROM public.production WHERE kind='publication' ORDER BY t,b,id,version DESC)
    SELECT t,b,id,coalesce((data->>'sender')::int,actor) FROM latest
    WHERE (data->>'state'='queued' AND (data->>'at')::timestamptz<=now())
    OR (data->>'state'='in review' AND NOT data ? 'reminder' AND (data->>'due')::timestamptz<=now())
    ORDER BY (data->>'at')::timestamptz,created LIMIT 1
    $$;
    REVOKE ALL ON FUNCTION next_publication() FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION next_publication() TO studio_gateway;
    CREATE TABLE journal(t uuid REFERENCES tenant,b uuid,actor int REFERENCES auth_user,seq bigint GENERATED ALWAYS AS IDENTITY,
        kind text,ref text,data jsonb NOT NULL,created timestamptz DEFAULT clock_timestamp(),
        PRIMARY KEY(t,seq),FOREIGN KEY(t,b) REFERENCES brand);
    CREATE INDEX journal_kind ON journal(t,kind,ref);
    ALTER TABLE journal ENABLE ROW LEVEL SECURITY;
    ALTER TABLE journal FORCE ROW LEVEL SECURITY;
    CREATE POLICY tenant_events ON journal TO studio_app USING(t=nullif(current_setting('studio.tenant',true),'')::uuid)
    WITH CHECK(t=nullif(current_setting('studio.tenant',true),'')::uuid AND b=nullif(current_setting('studio.brand',true),'')::uuid AND actor=studio_actor());
    GRANT SELECT,INSERT ON journal TO studio_app;
    CREATE FUNCTION invoice_scope(reference text) RETURNS TABLE(t uuid,b uuid,actor int)
    LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT t,b,actor FROM public.journal WHERE kind='order' AND ref=reference
    $$;
    REVOKE ALL ON FUNCTION invoice_scope(text) FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION invoice_scope(text) TO studio_gateway;
    CREATE TABLE signup(email text PRIMARY KEY, token text UNIQUE, password text, organization text, brand text, expires timestamptz);
    GRANT SELECT,INSERT,UPDATE ON signup TO studio_gateway;
    CREATE FUNCTION activate_company(code text) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    DECLARE r public.signup; u integer; company uuid; workspace uuid;
    BEGIN
    DELETE FROM public.signup WHERE token=code AND expires>now() RETURNING * INTO r;
    IF NOT FOUND THEN RETURN NULL; END IF;
    INSERT INTO public.auth_user(username,email,password,is_superuser,is_staff,is_active,date_joined,first_name,last_name)
    VALUES(r.email,r.email,r.password,false,false,true,now(),'','') RETURNING id INTO u;
    INSERT INTO public.tenant(name) VALUES(r.organization) RETURNING id INTO company;
    INSERT INTO public.membership(t,actor,role) VALUES(company,u,'owner');
    INSERT INTO public.brand(t,name) VALUES(company,r.brand) RETURNING id INTO workspace;
    INSERT INTO public.journal(t,b,actor,kind,ref,data) VALUES(company,workspace,u,'lifecycle','trial',jsonb_build_object('state','active','until',now()+interval '14 days'));
    RETURN company;
    END $$;
    REVOKE ALL ON FUNCTION activate_company(text) FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION activate_company(text) TO studio_gateway;
    """)
    ]
