async function controls(main, staff) {
  const route = staff ? "platform" : "control";
  main.innerHTML = '<p role="status">Loading controls…</p>';
  const form = (op, fields, label) =>
    `<form data-control="${op}">${fields}${submit(label)}</form>`;
  const hidden = (k, v) =>
    `<input type="hidden" name="${k}" value="${esc(v)}">`;
  const dump = (v) =>
    `<pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(JSON.stringify(v, null, 2))}</pre>`;
  const choice = (k, title, values) =>
    select(
      k,
      title,
      values.map((x) => [x, x]),
    );
  let html =
    "<h1>" +
    (staff ? "Platform status" : "Help & controls") +
    '</h1><section role="status" tabindex="-1" id="answer"></section>';
  try {
    if (staff) {
      const { tenants, retries } = await api(route);
      for (const r of retries)
        html += form(
          "retryProvision",
          hidden("id", r.retry),
          "Retry verified signup " + esc(r.retry),
        );
      html += tenants.length ? "" : "No commercial workspaces";
      for (const tenant of tenants) {
        for (const plan of tenant.plans)
          html += form(
            "plan",
            hidden("brand", tenant.b) + hidden("id", plan.id) + dump(plan),
            "Apply requested plan for " + esc(tenant.t),
          );
        html += `<article class="panel"><h2>Workspace ${esc(tenant.t)}</h2>${dump(tenant.health)}`;
        html += form(
          "incident",
          hidden("brand", tenant.b) +
            choice("component", "Service", [
              "worker",
              "billing",
              "publication",
              "provider",
            ]) +
            choice("status", "Incident status", [
              "investigating",
              "recovering",
              "resolved",
            ]),
          "Update status",
        );
        for (const c of tenant.cases)
          html +=
            c.expires && Date.parse(c.expires) > Date.now()
              ? form("diagnose", hidden("id", c.id), "Inspect " + c.purpose)
              : "<p>Awaiting approval or expired</p>";
        html += "</article>";
      }
    } else {
      html +=
        "<p>Start with a brand and rights-cleared assets. Save a revision, render a proof and request review. For a stalled render, copy the job ID from Jobs.</p>" +
        form(
          "feedback",
          choice("category", "Experience", [
            "confusing",
            "slow",
            "broken",
            "helpful",
          ]),
          "Send feedback",
        );
      if (state.role === "owner") {
        const x = await api(route);
        html +=
          "<h2>Service health</h2>" +
          dump(x.health) +
          "<h2>Incident notifications</h2>" +
          dump(x.notifications) +
          "<h2>Support</h2><p>Only job status, attempts, type, time and trace are shared. Approval lasts 15 minutes.</p>" +
          form("diagnose", input("job", "Job ID"), "Export diagnostics");
        if (!state.private)
          html += form(
            "case",
            input("job", "Affected job") +
              input("staff", "Assigned staff ID", "", "number") +
              choice("purpose", "Purpose", ["delay", "failure", "retry"]),
            "Request support",
          );
        if (!state.private)
          html += form(
            "requestPlan",
            choice("product", "Requested plan", ["team", "enterprise"]) +
              hidden("catalogVersion", "1") +
              input("from", "Start (UTC ISO date and time)") +
              input("to", "End (UTC ISO date and time)"),
            "Send plan request to platform",
          );
        html +=
          "<details><summary>Render traces</summary>" +
          dump(x.traces) +
          "</details>";
        html += "<h2>Access</h2>" + form("audit", "", "Export audit");
        for (const c of x.credentials) {
          html += '<article class="panel">' + dump(c);
          if (!c.revoked) {
            if (c.kind === "service" && x.destinations.length) {
              const topics = c.data.scopes.filter((k) =>
                ["campaigns", "renders"].includes(k),
              );
              if (topics.length)
                html += form(
                  "subscribe",
                  hidden("id", c.id) +
                    choice("destination", "Loopback receiver", x.destinations) +
                    choice("topics", "Event", [...topics, "unsubscribe"]),
                  "Save event subscription",
                );
            }
            if (c.kind === "case" && !c.expires)
              html += form(
                "approve",
                hidden("id", c.id),
                "Approve for 15 minutes",
              );
            html += form("revoke", hidden("id", c.id), "Revoke access");
          }
          html += "</article>";
        }
        html +=
          "<h2>Private worker</h2><p>Keys are shown once and expire in one day. Restricted media stays local.</p>" +
          form("enroll", "", "Enroll worker") +
          form(
            "sync",
            input("worker", "Worker ID") +
              input("ref", "Local filename without extension") +
              input("base", "Base SHA-256") +
              choice("location", "Location", ["local", "hybrid", "cloud"]) +
              choice("restricted", "Restricted to this device", [
                "true",
                "false",
              ]) +
              input(
                "asset",
                "Server asset ID for hybrid or cloud",
                "",
                "text",
                "",
              ) +
              choice("task", "Output", ["preview", "render"]) +
              input("width", "Render width", "1080", "number") +
              input("height", "Render height", "1080", "number"),
            "Approve worker job",
          );
        for (const r of x.transfers) {
          html += dump(r);
          if (r.state === "conflict")
            html += form(
              "resolve",
              hidden("id", r.id) +
                choice("choice", "Keep version", ["server", "local"]),
              "Queue selected version",
            );
          if (["campaigns", "renders"].includes(r.kind))
            html += form("replay", hidden("id", r.id), "Replay to local sink");
        }
        html +=
          "<h2>Governance</h2>" +
          form(
            "hold",
            input("asset", "Asset ID") +
              choice("active", "Legal hold", ["true", "false"]),
            "Update hold",
          ) +
          form(
            "retain",
            input("asset", "Retention asset ID") +
              input("days", "Days", "", "number"),
            "Set retention",
          );
        if (x.enterprise) {
          html +=
            "<h3>Enterprise identity</h3>" +
            dump(x.policy) +
            form(
              "identity",
              input("actor", "Member ID", "", "number") +
                input("subject", "Verified provider subject"),
              "Link identity",
            ) +
            form(
              "policy",
              choice("region", "Processing region", ["local", "eu", "us"]) +
                input(
                  "seconds",
                  "Session seconds",
                  900,
                  "number",
                  'required min="300" max="3600"',
                ) +
                choice("mfa", "Require provider MFA", ["true", "false"]),
              "Update session policy",
            ) +
            form(
              "deprovision",
              input("actor", "Employee ID", "", "number"),
              "Revoke employee access",
            );
          if (x.directory)
            html += form(
              "directoryKey",
              choice("manage", "Allow creation and reactivation", [
                "false",
                "true",
              ]),
              "Issue directory key",
            );
        }
        if (!state.private) {
          html +=
            "<h2>Developer API</h2>" +
            form(
              "flag",
              hidden("enabled", String(!x.enabled)),
              x.enabled ? "Disable API" : "Enable API",
            ) +
            form("rollback", "", "Roll back last flag change");
          if (x.enabled)
            html += form(
              "issue",
              choice("scopes", "Key permission", [
                "campaigns",
                "assets",
                "renders",
                "approvals",
                "metrics",
              ]),
              "Create key",
            );
          html +=
            "<details><summary>Explore synthetic requests</summary>" +
            form(
              "example",
              choice("path", "Resource", [
                "campaigns",
                "renders",
                "assets",
                "approvals",
                "metrics",
              ]),
              "Show example",
            ) +
            "</details>";
        }
        html += "<h2>Support access history</h2>" + dump(x.history);
      }
    }
    main.innerHTML = html;
    main.onsubmit = async (e) => {
      e.preventDefault();
      e.stopPropagation();
      const f = e.target,
        d = Object.fromEntries(new FormData(f)),
        op = f.dataset.control;
      const out = main.querySelector("#answer");
      f.querySelector("button").disabled = true;
      try {
        if (op === "example") {
          const fixture = {
            campaigns: { id: "demo", name: "Sample draft", version: 1 },
            renders: { id: "demo", state: "queued", progress: 0 },
            approvals: { id: "demo", r: "revision", state: "pending" },
            assets: { id: "demo", hash: "0".repeat(64) },
          };
          out.innerHTML =
            "<p>Synthetic GET /v1/developer/" +
            esc(d.path) +
            "</p>" +
            dump(
              d.path === "metrics"
                ? { current: { views: 25 } }
                : { items: [fixture[d.path]], nextOffset: null },
            );
          return;
        }
        for (const k of [
          "days",
          "staff",
          "catalogVersion",
          "width",
          "height",
          "seconds",
          "actor",
        ])
          if (d[k]) d[k] = Number(d[k]);
        if (d.topics) d.topics = d.topics === "unsubscribe" ? [] : [d.topics];
        for (const k of ["active", "enabled", "restricted", "mfa", "manage"])
          if (d[k]) d[k] = d[k] === "true";
        if (d.scopes) d.scopes = [d.scopes];
        const result = await api(route, { op, ...d });
        if (["diagnose", "audit"].includes(op))
          out.innerHTML =
            dump(result) +
            `<a download="report.json" href="data:application/json,${encodeURIComponent(JSON.stringify(result))}">Download report</a>`;
        else if (result.token)
          out.innerHTML =
            "<p>Copy now, then refresh to hide this credential.</p>" +
            dump(result);
        else {
          await controls(main, staff);
          say("Saved");
          return;
        }
      } catch (err) {
        out.textContent = err.message + " Check permissions and retry.";
      } finally {
        f.querySelector("button").disabled = false;
        out.focus();
      }
    };
  } catch (err) {
    main.innerHTML =
      '<p role="alert">' +
      esc(err.message) +
      '</p><a href="/' +
      route +
      '">Retry</a>';
  }
}
