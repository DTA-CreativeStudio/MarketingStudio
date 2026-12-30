-- Account discovery is limited to the authenticated actor before choosing a tenant.
CREATE FUNCTION studio_actor() RETURNS integer LANGUAGE sql STABLE AS $$
 SELECT nullif(current_setting('studio.actor', true),'')::int
$$;
ALTER POLICY membership_lookup ON membership USING (actor=studio_actor() AND role<>'revoked' AND (until_at IS NULL OR until_at>now()));
ALTER POLICY tenant_lookup ON tenant USING (EXISTS (SELECT 1 FROM membership m WHERE m.t=tenant.id AND m.actor=studio_actor()));
ALTER POLICY brand_lookup ON brand USING (EXISTS (SELECT 1 FROM membership m WHERE m.t=brand.t AND m.actor=studio_actor() AND (limited IS NULL OR limited=brand.id)));
ALTER POLICY accept_invite ON invite USING (username=(SELECT username FROM auth_user WHERE id=studio_actor()) AND token=nullif(current_setting('studio.invitation',true),''));
REVOKE INSERT ON membership,audit FROM studio_gateway;
REVOKE UPDATE(version) ON tenant FROM studio_gateway;
ALTER TABLE invite ADD COLUMN id uuid UNIQUE NOT NULL DEFAULT gen_random_uuid(),
 ADD COLUMN origin uuid, ADD FOREIGN KEY(t,origin) REFERENCES brand, ADD COLUMN issuer integer REFERENCES auth_user, ADD COLUMN canceled boolean NOT NULL DEFAULT false;
ALTER TABLE membership ADD CONSTRAINT valid_role CHECK(role IN ('owner','admin','strategist','creator','reviewer','publisher','analyst','guest','billing','support','revoked') AND (role!='support' OR until_at IS NOT NULL) AND (role!='owner' OR limited IS NULL));
ALTER TABLE asset ADD COLUMN uploader integer REFERENCES auth_user;
ALTER TABLE asset ADD CONSTRAINT hash_snapshot UNIQUE(t,b,id,hash);
ALTER TABLE asset ADD CONSTRAINT valid_asset CHECK ((state='quarantine' AND hash IS NULL) OR (state='ready' AND hash IS NOT NULL));
ALTER TABLE blob ADD COLUMN preview_hash text GENERATED ALWAYS AS (encode(sha256(preview),'hex')) STORED;
ALTER TABLE blob ADD CONSTRAINT valid_content CHECK (hash=encode(sha256(bytes),'hex'));
ALTER TABLE result ADD CONSTRAINT valid_result CHECK (hash=encode(sha256(bytes),'hex'));
ALTER TABLE result ADD COLUMN preview bytea;
ALTER TABLE review ADD COLUMN requested_by integer REFERENCES auth_user, ADD COLUMN requested_at timestamptz DEFAULT now(), ADD COLUMN evidence_job uuid, ADD COLUMN destination text DEFAULT 'private', ADD COLUMN action text DEFAULT 'review-draft', ADD FOREIGN KEY(t,b,evidence_job) REFERENCES job;
ALTER TABLE review ADD FOREIGN KEY(actor) REFERENCES auth_user;
ALTER TABLE job ADD FOREIGN KEY(actor) REFERENCES auth_user, ADD COLUMN error_code text, ADD COLUMN generation integer NOT NULL DEFAULT 1;
ALTER TABLE outbox ADD COLUMN generation integer NOT NULL DEFAULT 1;
-- A revision pins immutable image and logo versions, even after replacement.
ALTER TABLE revision ADD COLUMN image_id uuid GENERATED ALWAYS AS ((scene->>'image')::uuid) STORED,
 ADD COLUMN logo_id uuid GENERATED ALWAYS AS ((scene->>'logo')::uuid) STORED,
 ADD COLUMN image_hash text, ADD COLUMN logo_hash text;
UPDATE revision r SET image_hash=(SELECT hash FROM asset a WHERE a.t=r.t AND a.b=r.b AND a.id=r.image_id),
 logo_hash=(SELECT hash FROM asset a WHERE a.t=r.t AND a.b=r.b AND a.id=r.logo_id);
ALTER TABLE revision ALTER COLUMN image_id SET NOT NULL,ALTER COLUMN logo_id SET NOT NULL,
 ALTER COLUMN image_hash SET NOT NULL,ALTER COLUMN logo_hash SET NOT NULL,
 ADD FOREIGN KEY(t,b,image_id,image_hash) REFERENCES asset(t,b,id,hash),
 ADD FOREIGN KEY(t,b,logo_id,logo_hash) REFERENCES asset(t,b,id,hash);
CREATE FUNCTION bind_assets() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 SELECT hash INTO NEW.image_hash FROM asset WHERE t=NEW.t AND b=NEW.b AND id=(NEW.scene->>'image')::uuid;
 SELECT hash INTO NEW.logo_hash FROM asset WHERE t=NEW.t AND b=NEW.b AND id=(NEW.scene->>'logo')::uuid;
 RETURN NEW;
END $$;
CREATE TRIGGER bind_assets BEFORE INSERT ON revision FOR EACH ROW EXECUTE FUNCTION bind_assets();
CREATE TABLE receipt(t uuid,b uuid,actor integer REFERENCES auth_user,key text,fingerprint text NOT NULL,response jsonb NOT NULL,created timestamptz DEFAULT now(),PRIMARY KEY(t,b,actor,key),FOREIGN KEY(t,b) REFERENCES brand);
ALTER TABLE receipt ENABLE ROW LEVEL SECURITY;
ALTER TABLE receipt FORCE ROW LEVEL SECURITY;
CREATE POLICY scoped ON receipt TO studio_app USING(t=nullif(current_setting('studio.tenant',true),'')::uuid AND actor=studio_actor());
GRANT SELECT,INSERT ON receipt TO studio_app;
ALTER TABLE audit ADD COLUMN id uuid PRIMARY KEY DEFAULT gen_random_uuid();
ALTER TABLE audit ADD FOREIGN KEY(t,b) REFERENCES brand;
-- Legacy invite approvals may have no brand. Keep their history intact.
DO $$ DECLARE tbl text; BEGIN
FOREACH tbl IN ARRAY ARRAY['tenant','brand','membership','campaign','project','blob','outbox'] LOOP
 EXECUTE format('ALTER TABLE %I ADD COLUMN created timestamptz NOT NULL DEFAULT now()',tbl);
END LOOP;
FOREACH tbl IN ARRAY ARRAY['review','outbox','blob','result','usage_entry','audit','invite'] LOOP
 EXECUTE format('ALTER TABLE %I ADD COLUMN version integer NOT NULL DEFAULT 1',tbl);
END LOOP;
FOREACH tbl IN ARRAY ARRAY['campaign','project','revision','policy','asset','job','outbox','review','result','usage_entry','audit','receipt'] LOOP
 EXECUTE format('CREATE POLICY brand_scope ON %I AS RESTRICTIVE TO studio_app USING (b=nullif(current_setting(''studio.brand'',true),'''')::uuid)',tbl);
END LOOP; END $$;
CREATE POLICY brand_scope ON brand AS RESTRICTIVE TO studio_app USING(id=nullif(current_setting('studio.brand',true),'')::uuid);
CREATE POLICY original_scope ON blob AS RESTRICTIVE FOR SELECT TO studio_app USING(EXISTS(SELECT 1 FROM asset a WHERE a.t=blob.t AND a.hash=blob.hash));
REVOKE UPDATE ON job,project,brand,outbox FROM studio_app;
GRANT UPDATE(state,attempt,lease,progress,version,generation,error_code,actor) ON job TO studio_app;
GRANT UPDATE(head,updated,version,name,stream) ON project TO studio_app;
GRANT UPDATE(active,version) ON brand TO studio_app;
GRANT UPDATE(version) ON outbox TO studio_app;
-- Aggregation across brands is necessary only for tenant backpressure.
CREATE FUNCTION studio_load() RETURNS TABLE(active bigint,waiting bigint) LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
 SELECT count(*) FILTER(WHERE state='running' AND lease>now()),count(*) FILTER(WHERE state IN ('queued','running'))
 FROM public.job WHERE t=nullif(current_setting('studio.tenant',true),'')::uuid
$$;
REVOKE ALL ON FUNCTION studio_load() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION studio_load() TO studio_app;
CREATE INDEX pending_reviews ON review(t,b,state,requested_at);
CREATE INDEX recent_audit ON audit(t,b,created DESC);
