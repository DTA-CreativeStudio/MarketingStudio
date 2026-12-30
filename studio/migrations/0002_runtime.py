from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("studio", "0001_initial"), ("sessions", "0001_initial")]
    operations = [
        migrations.RunSQL("""
 DO $$ BEGIN CREATE ROLE studio_gateway NOINHERIT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
 DO $$ BEGIN CREATE ROLE studio_dispatch NOINHERIT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
 GRANT studio_app TO studio_gateway;
 GRANT SELECT,UPDATE(last_login,password) ON auth_user TO studio_gateway;
 GRANT SELECT,INSERT,UPDATE,DELETE ON django_session TO studio_gateway;
 GRANT SELECT ON django_migrations,tenant,membership,brand,invite TO studio_gateway;
 GRANT UPDATE(used) ON invite TO studio_gateway;
 GRANT INSERT ON membership,audit TO studio_gateway;
 GRANT UPDATE(version) ON membership TO studio_gateway;
 CREATE POLICY membership_lookup ON membership TO studio_gateway USING(true);
 CREATE POLICY brand_lookup ON brand FOR SELECT TO studio_gateway USING(true);
 CREATE POLICY accept_invite ON invite TO studio_gateway USING(true);
 CREATE POLICY record_acceptance ON audit FOR INSERT TO studio_gateway WITH CHECK(true);
 ALTER TABLE tenant ENABLE ROW LEVEL SECURITY;
 ALTER TABLE tenant FORCE ROW LEVEL SECURITY;
 CREATE POLICY tenant_lookup ON tenant FOR SELECT TO studio_gateway USING(true);
 CREATE POLICY tenant_scope ON tenant FOR SELECT TO studio_app USING(id=nullif(current_setting('studio.tenant',true),'')::uuid);
 GRANT UPDATE(version) ON tenant TO studio_gateway;
 GRANT SELECT ON outbox,job TO studio_dispatch;
 GRANT UPDATE(sent) ON outbox TO studio_dispatch;
 CREATE POLICY dispatch_events ON outbox TO studio_dispatch USING(true);
 CREATE POLICY dispatch_jobs ON job FOR SELECT TO studio_dispatch USING(true);
 CREATE INDEX pending_dispatch ON outbox(t,j) WHERE sent IS NULL;
 CREATE INDEX recent_jobs ON job(t,b,created DESC);
 CREATE INDEX recent_projects ON project(t,b,updated DESC);
 CREATE INDEX recent_assets ON asset(t,b,created DESC);
 -- Stable resource identity survives policy changes and retries.
 CREATE FUNCTION protect_key() RETURNS trigger LANGUAGE plpgsql AS $$
 BEGIN
 IF OLD.t IS DISTINCT FROM NEW.t OR OLD.id IS DISTINCT FROM NEW.id THEN
 RAISE EXCEPTION 'Immutable identifier'; END IF;
 RETURN NEW; END $$;
 DO $$ DECLARE tbl text; BEGIN
 FOREACH tbl IN ARRAY ARRAY['brand','campaign','project','job','outbox','policy','asset','review'] LOOP
 EXECUTE format('CREATE TRIGGER immutable_key BEFORE UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION protect_key()',tbl);
 END LOOP; END $$;
 """)
    ]
