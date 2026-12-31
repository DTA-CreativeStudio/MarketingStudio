async function operations(main, query = "") {
  main.innerHTML = '<p role="status">Loading operations…</p>';
  const form = (op, fields, label, id = "") =>
    `<form data-action="${op}" data-ref="${esc(id)}">${fields}${submit(label)}</form>`;
  const download = (data, name) =>
    `<a download="${name}" href="data:text/plain;charset=utf-8,${encodeURIComponent(data)}">Download ${name}</a>`;
  const detail = (label, x) =>
    `<details><summary>${label}</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(JSON.stringify(x, null, 2))}</pre></details>`;
  const opts = (values) => values.map((v) => [v, v]);
  try {
    const data = await api("operations" + query);
    const owner = state.role === "owner";
    const channel =
      select("channel", "Channel", opts(Object.keys(data.channels || {}))) +
      input("account", "Exact account");
    let html = `<h1>Operations</h1><p>${esc(data.state)} · ${esc(data.plan.name)} · ${esc(data.plan.currency)} · Illustrative terms</p>${detail("Plan and entitlements", data.plan)}`;
    if (data.export)
      html += download(JSON.stringify(data.export), "workspace.json");
    if (data.pilots) {
      html +=
        '<section class="panel"><h2>Private rehearsal</h2><p>Owner only. Original marks, type and presenter rights are pending. Distribution is blocked.</p>' +
        form(
          "openPilot",
          input("run", "Local pilot run ID"),
          "Inspect rehearsal",
        );
      for (const { id, data: p } of data.pilots) {
        html += detail("Rehearsal " + esc(p.run) + " / " + esc(p.state), p);
        if (p.state === "review")
          html += form(
            "reviewStage",
            "<h3>" +
              esc(p.stages[p.decisions.length]) +
              "</h3>" +
              select(
                "decision",
                "Stage decision",
                opts(["changes", "accept"]),
              ) +
              input("notes", "Files inspected, fixes and defects") +
              input("fixes", "Number of manual fixes", 0, "number"),
            "Record stage",
            id,
          );
        if (p.state === "awaiting owner")
          html += form(
            "signPilot",
            "<p>" +
              esc(p.contacts) +
              "</p>" +
              input("confirmedContacts", "Re-enter the verified contact line") +
              '<label><input type="checkbox" name="inspected" required> I reviewed every file, slide and clip. Approve internal simulation only.</label>',
            "Sign internal rehearsal",
            id,
          );
        if (p.state === "approved internally")
          html += form("simulatePilot", "", "Simulate five local receipts", id);
      }
      html += "</section>";
    }
    if (data.publications) {
      html +=
        '<section class="panel"><h2>Review and delivery</h2><p>Simulation only. Live permissions and app reviews are outstanding.</p>';
      if (owner && !state.private)
        html +=
          form("connect", channel, "Connect test account") +
          data.accounts
            .map(
              ({ data: a }) =>
                `<p>${esc(a.channel)} · ${esc(a.account)} · ${esc(a.expires)}</p>` +
                ["refresh", "disconnect"]
                  .map((op) =>
                    form(
                      op,
                      `<input type="hidden" name="channel" value="${esc(a.channel)}"><input type="hidden" name="account" value="${esc(a.account)}">`,
                      op,
                    ),
                  )
                  .join(""),
            )
            .join("");
      if (can("edit")) {
        const assignment = state.private
          ? `<input type="hidden" name="steps" value="${state.actor}">`
          : input(
              "steps",
              "Reviewer IDs · commas for parallel, then / for next stage",
              "",
              "text",
              "",
            );
        if (can("manage") && !state.private)
          html += form(
            "reviewFlow",
            input("name", "Workflow name") + assignment,
            "Save workflow",
          );
        const jobs = state.jobs.filter(
          (j) => j.kind === "render" && j.state === "succeeded",
        );
        jobs.push(...(data.exports || []));
        html += jobs.length
          ? form(
              "review",
              select(
                "job",
                "Rendered proof",
                jobs.map((j) => [j.id, (j.fmt || "png") + " ? " + j.id]),
              ) +
                channel +
                input("caption", "Final caption") +
                select("after", "Sequence after", [
                  ["", "Independent post"],
                  ...data.publications.map((r) => [
                    r.id,
                    r.data.channel +
                      " / " +
                      r.data.account +
                      " / " +
                      r.data.caption.slice(0, 35),
                  ]),
                ]) +
                input(
                  "claims",
                  "Verified claim IDs, comma separated",
                  "",
                  "text",
                  "",
                ) +
                select("flow", "Review workflow", [
                  ["", "Custom assignments"],
                  ...data.flows.map((r) => [
                    r.id,
                    r.data.title + " v" + r.version,
                  ]),
                ]) +
                assignment +
                input(
                  "due",
                  "Due with UTC offset",
                  new Date(Date.now() + 86400000).toISOString(),
                ),
              "Request review",
            )
          : "<p>Render a project to request review.</p>";
      }
      html +=
        data.publications
          .map(({ id, data: x }) => {
            let item = `<article><h3>${esc(x.channel)} · ${esc(x.account)} · ${esc(x.state)}</h3><p>${esc(x.caption)}</p><p>${esc(x.reminder || x.error || "")} · Due ${esc(x.due)}</p>${detail("Assignments, comments and decisions", x)}`;
            if (
              [
                "approved",
                "in review",
                "queued",
                "confirmed",
                "unknown",
              ].includes(x.state)
            )
              item += form("preview", "", "Preview and package", id);
            if (x.state === "in review") {
              item += form(
                "comment",
                select(
                  "anchor",
                  "Anchor",
                  opts(["slide", "layer", "timecode"]),
                ) +
                  input("position", "Position") +
                  input("text", "Comment"),
                "Comment",
                id,
              );
              if (can("review"))
                item +=
                  form(
                    "decide",
                    select(
                      "decision",
                      "Decision",
                      opts(["approve", "changes", "reject"]),
                    ) +
                      input("for", "Delegating reviewer ID", "", "number", ""),
                    "Record decision",
                    id,
                  ) +
                  form(
                    "delegate",
                    input("actor", "Delegate ID", "", "number") +
                      input("until", "Valid until with offset"),
                    "Delegate",
                    id,
                  );
            }
            if (
              can("review") &&
              ["in review", "approved", "queued"].includes(x.state)
            )
              item += form("revoke", "", "Revoke review", id);
            if (owner || state.role === "publisher") {
              if (["approved", "failed"].includes(x.state))
                item += form(
                  "schedule",
                  input("zone", "Time zone", "UTC") +
                    input(
                      "at",
                      "Scheduled local time",
                      new Date().toISOString(),
                    ) +
                    select("manual", "Delivery", [
                      ["yes", "Manual package"],
                      ["no", "Simulate direct"],
                    ]),
                  "Schedule",
                  id,
                );
              if (x.state === "queued")
                item += form("cancel", "", "Cancel delivery", id);
              if (x.state === "unknown")
                item += form(
                  "reconcile",
                  x.manual ? input("evidence", "Handoff receipt") : "",
                  "Reconcile",
                  id,
                );
            }
            return item + "</article>";
          })
          .join("") || "<p>No reviews yet.</p>";
      html +=
        detail("Delivery receipts", data.receipts) +
        detail("History", data.history) +
        "</section>";
    }
    if (data.metrics) {
      const dims = ["campaign", "channel", "variant", "utm", "from", "to"];
      html +=
        '<section class="panel"><h2>Outcomes</h2>' +
        form(
          "filter",
          dims
            .map((k) =>
              input(k, k, new URLSearchParams(query).get(k) || "", "text", ""),
            )
            .join(""),
          "Compare periods",
        ) +
        `<p>${esc(data.metrics.model)}</p><table><thead><tr><th>Measure</th><th>Selected</th><th>Previous</th></tr></thead><tbody>${Object.entries(
          data.metrics.current,
        )
          .map(
            ([k, v]) =>
              `<tr><th>${esc(k)}</th><td>${v ?? "Unknown"}</td><td>${data.metrics.previous[k] ?? "Unknown"}</td></tr>`,
          )
          .join("")}</tbody></table>` +
        detail("Metric definitions", data.metrics.definitions) +
        download(data.csv, "metrics.csv") +
        form(
          "metrics",
          '<label>CSV with offset timestamps<textarea name="csv" required>source,event,at,campaign,channel,variant,utm,measure,count,outcome\n</textarea></label>',
          "Import metrics",
        );
      if (can("manage") && data.sources.length)
        html += form(
          "forget",
          select(
            "id",
            "Withdraw evidence",
            data.sources.map((r) => [r.id, r.source + " / " + r.id]),
          ),
          "Withdraw source event",
        );
      html += form(
        "importEvents",
        select(
          "origin",
          "Local source",
          opts(["platformMetrics", "crmEvent", "webConversion"]),
        ) +
          '<label>JSON event array<textarea required name="events"></textarea></label><label><input type="checkbox" name="permitted" required> I have permission to import these events.</label>',
        "Import local events",
      );
      html +=
        "<h2>Experiments</h2>" +
        form(
          "experiment",
          [
            "campaign",
            "hypothesis",
            "unit",
            "variants",
            "from",
            "to",
            "primary",
            "stop",
          ]
            .map((k) =>
              input(k, k === "variants" ? "Variants separated by commas" : k),
            )
            .join(""),
          "Register experiment",
        );
      for (const e of data.experiments)
        html += form(
          "suggest",
          esc(e.data.hypothesis),
          "Compare variants",
          e.id,
        );
      for (const r of data.suggestions) {
        const op = {
          proposed: "approveSuggestion",
          approved: "stage",
          staged: "promote",
          live: "rollback",
        }[r.data.state];
        html += detail("Evidence · " + esc(r.data.state), r.data);
        if (op && can("manage")) html += form(op, "", op, r.id);
        if (op === "promote" && can("manage"))
          html += form("rollback", "", "Stop staged rollout", r.id);
      }
      html += "</section>";
    }
    if (data.balance) {
      const b = data.balance;
      html +=
        `<section class="panel"><h2>Usage and billing</h2><p>${b.available} available · ${b.held} reserved · ${b.spent} settled ${b.alert ? "· Low balance" : ""}</p>` +
        download(data.usageCSV, "usage.csv") +
        detail("Reconciliation by currency", data.finance) +
        detail("Subscription history", data.subscriptions) +
        detail("Finance exceptions", data.exceptions);
      if (owner)
        for (const r of data.exceptions)
          html += form(
            "resolveException",
            input("reason", "Resolution for " + esc(r.ref)),
            "Resolve exception",
            r.seq,
          );
      if (b.alert)
        html +=
          '<p role="status">Less than or equal to 20% of this allowance remains.</p>';
      const pending = new Set();
      for (const u of data.usage) {
        if (pending.has(u.job)) continue;
        pending.add(u.job);
        if (u.event === "review")
          html += form(
            "reconcileCost",
            detail("Charge under review", u) +
              select(
                "settlement",
                "Disposition",
                opts(["capture", "release"]),
              ) +
              input("price", "Approved price", 0, "number") +
              input("cost", "Actual provider cost", 0, "number") +
              input("reason", "Evidence"),
            "Reconcile usage",
            u.job,
          );
      }
      if (owner && !state.private) {
        const fields =
          input("name", "Illustrative plan name") +
          input("from", "Effective from", new Date().toISOString()) +
          input(
            "to",
            "Effective until",
            new Date(Date.now() + 2592000000).toISOString(),
          ) +
          select("catalog", "Catalog terms", [
            ["", "Custom illustrative"],
            ...data.catalog
              .filter((r) => r.product !== "trial")
              .map((r) => [
                r.product + "/" + r.catalogVersion,
                r.name + " v" + r.catalogVersion,
              ]),
          ]) +
          select(
            "currency",
            "Currency",
            opts(["NGN", "USD", "GHS", "ZAR", "JPY", "KWD"]),
          ) +
          input("rates", "Minor units per operation (JSON)", "{}") +
          input("limits", "Operation limits (JSON)", "{}") +
          input("subscription", "Subscription in minor units", 0, "number") +
          input("seats", "Seat limit", 10, "number") +
          input("credits", "Credits", 100, "number") +
          input(
            "capabilities",
            "Allowed operations",
            "render,generate,publish",
          ) +
          '<label><input name="prepaid" type="checkbox"> Prepaid</label><label><input name="enterprise" type="checkbox"> Enterprise</label>';
        html +=
          "<details><summary>Change illustrative plan</summary>" +
          form("previewPlan", fields, "Preview proration") +
          "</details>";
        html += form("invoice", "", "Create illustrative invoice");
        const seen = new Set();
        for (const i of data.invoices) {
          html += detail(esc(i.ref + " · " + i.data.state), i.data);
          if (seen.has(i.ref)) continue;
          seen.add(i.ref);
          if (i.data.state === "open" && i.data.enterprise)
            html += form(
              "enterpriseInvoice",
              input("customer", "Test customer code"),
              "Create draft without sending",
              i.ref,
            );
          if (i.data.state === "open")
            html += form(
              "checkout",
              input("email", "Test billing email", "", "email") +
                '<label><input type="checkbox" name="recurring"> Use configured Paystack test plan</label>',
              "Paystack test checkout",
              i.ref,
            );
          html += form("sync", "", "Verify transaction", i.ref);
          if (i.data.state === "success" && i.data.processorPlan)
            html += form(
              "cancelSubscription",
              input("code", "Test subscription code"),
              "Cancel test renewal",
              i.ref,
            );
          if (i.data.state === "success")
            html += form("refund", "", "Request test refund", i.ref);
        }
      }
      html += "</section>";
    }
    if (owner && !state.private)
      html +=
        '<section class="panel"><h2>Workspace</h2>' +
        (["active", "grace"].includes(data.state)
          ? detail("Brand setup history", data.guide) +
            form(
              "setupBrand",
              input("audience", "Primary audience") +
                input("voice", "Brand voice") +
                input("accent", "Accent colour", "#19372f", "color"),
              "Save draft brand guide",
            ) +
            form(
              "transfer",
              input("actor", "Unrestricted team member ID", "", "number"),
              "Transfer ownership",
            ) +
            form(
              "brand",
              input("name", "Brand name") +
                '<label><input type="checkbox" name="sample"> Include sample project</label>',
              "Add brand",
            )
          : "") +
        (data.transitions?.length
          ? form(
              "lifecycle",
              select(
                "state",
                "Workspace status",
                data.transitions.map((k) => [
                  k,
                  k === "active"
                    ? "Resume with existing billing restrictions"
                    : k,
                ]),
              ),
              "Update status",
            )
          : "") +
        "</section>";
    main.innerHTML = html;
    main.onsubmit = action(async (e) => {
      e.preventDefault();
      e.stopPropagation();
      const f = e.target,
        op = f.dataset.action,
        id = f.dataset.ref,
        d = Object.fromEntries(new FormData(f));
      if (op === "filter")
        return operations(
          main,
          "?" + new URLSearchParams(Object.entries(d).filter(([, v]) => v)),
        );
      if (op === "preview") {
        const r = await api("operations?bundle=" + id),
          fmt = r.target.binding.format,
          url =
            "data:" +
            (fmt === "mp4" ? "video/mp4" : "image/" + fmt) +
            ";base64," +
            r.preview;
        const box = $("dialog");
        box.innerHTML =
          btn("close", "Close") +
          `<h2>${esc(r.target.channel)} · ${esc(r.target.account)}</h2><p>${esc(r.target.caption)}</p>${fmt === "mp4" ? `<video controls width="360" src="${url}"></video>` : `<img width="360" alt="Final rendered proof" src="${url}">`}<p>${r.package ? `<a href="data:application/zip;base64,${r.package}" download="handoff-${id}.zip">Download manual package</a>` : "Review only"}</p>`;
        box.showModal();
        return;
      }
      if (op === "previewPlan") {
        d.rates = JSON.parse(d.rates);
        d.limits = JSON.parse(d.limits);
        if (d.catalog) {
          const [product, version] = d.catalog.split("/");
          d.product = product;
          d.catalogVersion = Number(version);
        }
        delete d.catalog;
        for (const key of ["credits", "seats", "subscription"])
          d[key] = Number(d[key]);
        d.capabilities = d.capabilities.split(",").map((k) => k.trim());
        d.enterprise = !!d.enterprise;
        d.prepaid = !!d.prepaid;
        const preview = await api("operations", { op, ...d });
        if (
          confirm(
            "Apply illustrative plan with prorated subscription of " +
              preview.proration +
              " " +
              preview.currency +
              " minor units?",
          )
        ) {
          await api("operations", { op: "plan", ...d });
          return operations(main);
        }
        return;
      }
      if (
        ["refund", "cancelSubscription"].includes(op) &&
        !confirm("Confirm this Paystack test operation?")
      )
        return;
      if (
        op === "transfer" &&
        !confirm("Transfer ownership and become an administrator?")
      )
        return;
      if (
        op === "forget" &&
        !confirm("Withdraw this event and invalidate dependent suggestions?")
      )
        return;
      if (id) d.id = id;
      if (op === "resolveException") d.seq = Number(id);
      if (op === "reconcileCost") {
        d.op = d.settlement;
        delete d.settlement;
        delete d.id;
        d.job = id;
        d.price = Number(d.price);
        d.cost = Number(d.cost);
      }
      if (op === "importEvents") {
        d.op = d.origin;
        d.events = JSON.parse(d.events);
        d.permitted = !!d.permitted;
      }
      if ("claims" in d)
        d.claims = d.claims
          .split(",")
          .map((x) => x.trim())
          .filter(Boolean);
      if (["reviewStage", "signPilot", "simulatePilot"].includes(op)) {
        const r = data.pilots.find((p) => p.id === id);
        Object.assign(d, {
          base: r.version,
          run: r.data.run,
          digest: r.data.digest,
          stage: r.data.stages[r.data.decisions.length],
          fixes: Number(d.fixes || 0),
          inspected: !!d.inspected,
        });
      }
      if (d.flow)
        d.flowVersion = data.flows.find((r) => r.id === d.flow).version;
      if (d.steps)
        d.steps = d.steps
          .split("/")
          .map((g) => ({ reviewers: g.split(",").map(Number) }));
      if (d.manual) d.manual = d.manual === "yes";
      if (d.variants) d.variants = d.variants.split(",").map((v) => v.trim());
      if (d.actor) d.actor = Number(d.actor);
      if (d.for) d.for = Number(d.for);
      else delete d.for;
      f.querySelector("button").disabled = true;
      try {
        const result = await api("operations", { op, ...d });
        if (result.url) {
          location.assign(result.url);
          return;
        }
        if (op === "brand") return boot();
        if (["lifecycle", "transfer", "sync"].includes(op)) return refresh();
        await operations(main, query);
        say("Saved");
      } finally {
        f.querySelector("button").disabled = false;
      }
    });
  } catch (e) {
    main.innerHTML = `<p role="alert">${esc(e.message)}</p><a href="/operations">Retry</a>`;
  }
}
