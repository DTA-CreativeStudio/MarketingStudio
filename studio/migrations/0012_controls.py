from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("studio", "0011_shared_proofs")]
    operations = [
        migrations.RunSQL("""
    -- Exclude blocked successors from the candidate set so other tenants
    -- keep making progress while a receipt is being reconciled.
    CREATE OR REPLACE FUNCTION next_publication() RETURNS TABLE(t uuid,b uuid,id uuid,actor int)
    LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    WITH latest AS MATERIALIZED (
      SELECT DISTINCT ON(p.t,p.b,p.id) p.* FROM public.production p
      WHERE p.kind='publication' ORDER BY p.t,p.b,p.id,p.version DESC
    )
    SELECT p.t,p.b,p.id,coalesce((p.data->>'sender')::int,p.actor)
    FROM latest p
    LEFT JOIN latest prior ON (prior.t,prior.b,prior.id)=(p.t,p.b,(p.data->>'after')::uuid)
    WHERE (p.data->>'state'='queued' AND (p.data->>'at')::timestamptz<=now()
        AND (p.data->>'after' IS NULL OR prior.data->>'state'='confirmed'))
       OR (p.data->>'state'='in review' AND NOT p.data ? 'reminder'
           AND (p.data->>'due')::timestamptz<=now())
    ORDER BY coalesce(p.data->>'at',p.data->>'due')::timestamptz,p.created LIMIT 1
    $$;
    CREATE TABLE channel_secret(t uuid,b uuid,id uuid,secret bytea NOT NULL,
      PRIMARY KEY(t,b,id),FOREIGN KEY(t,b) REFERENCES brand);
    ALTER TABLE channel_secret ENABLE ROW LEVEL SECURITY;
    ALTER TABLE channel_secret FORCE ROW LEVEL SECURITY;
    CREATE POLICY channel_scope ON channel_secret TO studio_app USING(
       t=nullif(current_setting('studio.tenant',true),'')::uuid AND b=nullif(current_setting('studio.brand',true),'')::uuid);
    GRANT SELECT,INSERT,DELETE ON channel_secret TO studio_app;
    CREATE INDEX journal_latest ON journal(t,kind,seq DESC);
    CREATE UNIQUE INDEX unique_payment_reference ON journal(ref) WHERE kind='order';
    CREATE UNIQUE INDEX callback_once ON journal(t,ref) WHERE kind='callback';
    CREATE OR REPLACE FUNCTION invoice_scope(reference text) RETURNS TABLE(t uuid,b uuid,actor int)
    LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT j.t,j.b,m.actor FROM public.journal j JOIN public.membership m ON j.t=m.t
    WHERE j.kind IN ('order','paymentAlias') AND j.ref=reference AND m.role='owner'
    AND m.limited IS NULL AND (m.until_at IS NULL OR m.until_at>now())
    ORDER BY j.seq DESC,m.actor LIMIT 1
    $$;
    CREATE UNIQUE INDEX unique_payment_alias ON journal(ref) WHERE kind='paymentAlias';
    """)
    ]
