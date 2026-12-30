// Production records stay in the current brand, including revision selectors.
async function production(main, buffer = new Map()) {
  const [, , tab = "sources"] = location.pathname.split("/");
  const sections = {
    sources: "Knowledge",
    schedule: "Calendar",
    brief: "Briefs",
    claim: "Research",
    prompt: "Prompts",
    request: "Providers",
    workflow: "Concepts",
    copy: "Copy",
    template: "Templates",
  };
  main.innerHTML =
    '<h1>Production</h1><div class="tools">' +
    Object.entries(sections)
      .map(([k, label]) => link("production/" + k, label))
      .join("") +
    '</div><section id="work" aria-live="polite">Loading…</section>';
  const root = $("#work"),
    params = new URLSearchParams(location.search);
  let data;
  try {
    data = await api("production?" + params);
  } catch (e) {
    root.innerHTML = esc(e.message) + ' <a href="">Retry</a>';
    return;
  }
  const items = data[tab] || [],
    actions = [],
    forms = [];
  const pretty = (v) => "<pre>" + esc(JSON.stringify(v, null, 2)) + "</pre>";
  const view = (title, v) =>
    "<details><summary>" + esc(title) + "</summary>" + pretty(v) + "</details>";
  const choices = (list, value) => ({ list, value });
  const options = (list) => choices(list.map((k) => [k, k]));
  const pick = (kind) =>
    choices(
      data[kind].map(({ id, data: x }) => [
        id,
        (x.title || x.text || x.scope || x.state || kind) +
          " · " +
          id.slice(0, 6),
      ]),
    );
  const channels = Object.keys(data.channels),
    policy = choices(
      state.policies.map((p) => [p.id, p.digest.slice(0, 10)]),
      state.active,
    );
  function button(label, fn) {
    return (
      '<button type="button" data-work="' +
      (actions.push(fn) - 1) +
      '">' +
      esc(label) +
      "</button>"
    );
  }
  async function send(payload, preview = false, path = "production") {
    const r = await api(path, payload);
    if (preview) {
      showPanel(pretty(r));
      return;
    }
    // Saving one channel must not discard another channel's unsaved form.
    const drafts = new Map();
    if (tab === "copy") {
      for (const field of root.querySelectorAll("form[data-entry]")) {
        const { op, fixed } = forms[field.dataset.entry];
        if (op !== "editCopy") continue;
        const key = fixed.id + "/" + fixed.channel;
        const changed = Object.fromEntries(
          [...field.elements]
            .filter((el) => el.name && el.value !== el.defaultValue)
            .map((el) => [el.name, el.value]),
        );
        if (fixed.id === payload.id && fixed.channel === payload.channel) {
          if (payload.op === "editCopy") continue;
          if (payload.op === "caption") delete changed.caption;
        }
        if (Object.keys(changed).length) drafts.set(key, changed);
      }
    }
    await production(main, drafts);
    say("Saved");
  }
  function form(
    label,
    op,
    fields = {},
    fixed = {},
    preview = false,
    open = false,
  ) {
    const id = forms.push({ op, fields, fixed, preview }) - 1;
    return (
      '<details class="entry" ' +
      (open ? "open" : "") +
      "><summary>" +
      esc(label) +
      '</summary><form data-entry="' +
      id +
      '">' +
      Object.entries(fields)
        .map(([k, v]) => {
          const name = esc(k.replace(/([A-Z])/g, " $1"));
          if (v?.list && !Array.isArray(v))
            return select(k, name, v.list, v.value);
          if (
            typeof v === "object" ||
            [
              "text",
              "body",
              "fragment",
              "csv",
              "caption",
              "constraints",
              "objective",
              "result",
            ].includes(k)
          )
            return (
              "<label>" +
              name +
              (typeof v === "object" ? " (JSON)" : "") +
              '<textarea name="' +
              k +
              '" rows="3">' +
              esc(typeof v === "object" ? JSON.stringify(v) : v) +
              "</textarea></label>"
            );
          return input(
            k,
            name,
            v,
            typeof v === "number" ? "number" : "text",
            "",
          );
        })
        .join("") +
      submit(label) +
      "</form></details>"
    );
  }
  const edit = can("edit"),
    review = can("review"),
    manage = can("policy");
  let top = "",
    cards = "";
  const now = new Date().toISOString().slice(0, 10);
  const source = {
    title: "",
    text: "",
    publisher: "",
    url: "",
    visibility: options(manage ? ["team", "portable", "restricted"] : ["team"]),
    date: now,
    from: now,
    until: "2099-12-31",
    snapshot: false,
    quoteLimit: 100,
    metadata: {},
  };
  const prompt = {
    title: "",
    task: "graphic",
    fragment: "For {{audience}}",
    requires: ["text"],
    variables: {},
    channels: {},
    schema: { type: "object" },
    constraints: [],
    negative: [],
    examples: [],
    visibility: options(["team", "portable"]),
  };
  if (tab === "sources") {
    top =
      '<form id="lookup">' +
      input("q", "Search sources", params.get("q"), "search", "") +
      '<label><input type="checkbox" name="related" value="1" ' +
      (params.get("related") === "1" ? "checked" : "") +
      "> Include concept aliases from metadata</label>" +
      submit("Find sources") +
      "</form>" +
      link("production/sources?all=1", "Include inactive");
    if (edit) top += form("Add source", "source", source);
    if (manage && !state.private) {
      top += form(
        "Export selected assets, policies and portable records",
        "export",
        {
          assets: state.assets
            .filter((a) => a.availability === "ready")
            .map((a) => a.id),
          policies: state.policies.map((p) => p.id),
          permission: options(["No", "Yes"]),
        },
      );
      top +=
        '<label>Preview signed archive<input id="bundle" type="file" accept=".json"></label><div id="transfer"></div>';
    }
  }
  if (tab === "schedule") {
    if (edit)
      top = form("Plan four weeks", "plan", {
        objective: "",
        persona: "",
        industry: "",
        offer: "",
        service: "",
        pain: "",
        cta: "",
        metric: "",
        budget: 0,
        owner: data.user,
        start: now + "T09:00",
        zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        ...(state.private && state.policies.length ? { policy } : {}),
        ...(manage
          ? {
              rules: items[0]?.data.rules || {
                ...data.rules,
                ...(state.private && data.presets.styles.length === 6
                  ? { styles: data.presets.styles }
                  : {}),
              },
            }
          : {}),
      });
    top += ["board", "calendar", "list"]
      .map((k) => link("production/schedule?view=" + k, k))
      .join(" · ");
  }
  if (tab === "brief" && edit) {
    const common = {
      scope: options(["single", "campaign", "batch"]),
      mode: options(["manual", "assisted", "automated"]),
      risk: options(["low", "medium", "high"]),
      constraints: "",
      rights: "",
      success: "",
      sources: [],
      campaign: "",
      limit: 20,
    };
    top =
      form(
        "Guided brief",
        "brief",
        {
          ...common,
          objective: "",
          audience: "",
          channel: options(channels),
          owner: data.user,
        },
        { form: "guided" },
      ) +
      form(
        "Expert brief",
        "brief",
        {
          ...common,
          items: [
            { objective: "", audience: "", channel: "X", owner: data.user },
          ],
        },
        { form: "expert" },
      ) +
      form(
        "Preview CSV",
        "brief",
        {
          ...common,
          scope: options(["batch"]),
          csv: "objective,audience,channel,owner\n",
        },
        { form: "expert" },
      );
  }
  const claim = {
    brief: pick("brief"),
    text: "",
    kind: options(["fact", "illustration", "opinion"]),
    client: "",
    refs: [],
  };
  if (tab === "claim") {
    top += form(
      "Search evidence",
      "research",
      { brief: pick("brief"), query: "" },
      {},
      true,
    );
    if (edit) top += form("Map claim", "claim", claim);
    top +=
      view(
        "Source references for mapping",
        data.sources.map(({ id, version, data: x }) => ({
          id,
          version,
          publisher: x.publisher,
          title: x.title,
        })),
      ) +
      ["all", "review", "conflict", "stale"]
        .map((k) => link("production/claim?queue=" + k, k))
        .join(" · ");
  }
  if (tab === "prompt" && manage)
    top =
      form("New fragment", "prompt", prompt) +
      (state.private
        ? form("Import private modules", "modules", { policy })
        : "");
  if (tab === "request") {
    const fields = {
      modality: options(data.providers.studio.capabilities),
      budget: 2,
      input: "",
      classification: options(["internal", "restricted", "public"]),
      credential: options(manage ? ["none", "tenant", "platform"] : ["none"]),
      provider: options(
        can("manage") ? ["", ...Object.keys(data.providers)] : [""],
      ),
    };
    top =
      "<p>Offline simulation · no charges. Live adapters disabled.</p>" +
      view("Capabilities and rates", data.providers) +
      view("Settled local usage", data.usage) +
      form("Estimate", "estimate", fields, {}, true) +
      form("Submit", "submit", fields);
  }
  if (tab === "workflow" && edit) {
    top =
      form("Start workflow", "workflow", {
        brief: pick("brief"),
        row: 1,
        budget: 6,
        prompt: {
          id: "",
          base: 2,
          inputs: { audience: "", channel: "X", task: "graphic", budget: 6 },
          claims: [],
        },
      }) +
      view(
        "Approved prompt versions",
        data.prompt
          .filter((r) => r.data.state !== "draft")
          .map((r) => ({ id: r.id, base: r.version, task: r.data.task })),
      );
  }
  if (tab === "template")
    top =
      "<p>Open a saved project’s layer editor to create or apply a template.</p>" +
      view("Available layouts", data.presets);
  for (const { id, version: base, data: x } of items) {
    let body = "",
      title = x.title || x.text || x.scope || x.state || sections[tab];
    const ref = { id, base },
      act = (label, op, extra = {}) =>
        button(label, () => send({ op, ...ref, ...extra }));
    if (tab === "schedule") {
      const mode = params.get("view") || "list";
      const groups = {};
      const iso = (slot) =>
        new Date(slot.at).toLocaleDateString("sv-SE", { timeZone: slot.zone });
      const month =
        params.get("month") || x.items.map(iso).sort()[0].slice(0, 7);
      const months = [
        ...new Set(x.items.map((a) => iso(a).slice(0, 7))),
      ].sort();
      if (mode === "calendar")
        top +=
          "<p>" +
          months
            .map((m) => link("production/schedule?view=calendar&month=" + m, m))
            .join(" / ") +
          "</p>";

      for (const slot of [...x.items].sort((a, b) =>
        a.at.localeCompare(b.at),
      )) {
        if (mode === "calendar" && !iso(slot).startsWith(month)) continue;
        const date = new Date(slot.at).toLocaleString("en-GB", {
          timeZone: slot.zone,
        });
        const key =
          mode === "calendar"
            ? iso(slot)
            : mode === "board"
              ? slot.channel
              : "Publication order";
        const r = { id: slot.id, base: slot.version };
        groups[key] =
          (groups[key] || "") +
          '<section class="slot"><strong>' +
          esc(
            (slot.order ? "#" + slot.order + " " : "") +
              slot.channel +
              " · " +
              date,
          ) +
          "</strong><p>" +
          esc(
            [
              slot.zone,
              slot.state,
              slot.art.style,
              slot.art.theme,
              slot.art.pillar,
              slot.art.human ? "Human" : "Non-human",
            ].join(" · "),
          ) +
          "</p>" +
          (slot.review || slot.scheduleReview ? "Review required" : "") +
          (slot.state === "canceled"
            ? ""
            : ((slot.state === "approved" ? review : edit)
                ? form("Reschedule", "move", { at: slot.at }, r)
                : "") +
              (review && !state.private
                ? slot.review
                  ? view("Suggested art", slot.suggested) +
                    form(
                      "Resolve conflict",
                      "approveSlot",
                      { resolution: options(["retain", "replace"]) },
                      r,
                    )
                  : act("Approve", "approveSlot", r)
                : "") +
              ((slot.state === "approved" ? review : edit)
                ? act("Cancel", "cancelSlot", r)
                : "")) +
          "</section>";
      }
      if (mode === "calendar" && months.includes(month)) {
        const start = new Date(month + "-01T00:00:00Z");
        const days = new Date(
          Date.UTC(start.getUTCFullYear(), start.getUTCMonth() + 1, 0),
        ).getUTCDate();
        const cells = Array.from({ length: days }, (_, i) => {
          const key = month + "-" + String(i + 1).padStart(2, "0");
          return (
            '<div class="day" style="' +
            (!i
              ? "grid-column-start:" + (((start.getUTCDay() + 6) % 7) + 1)
              : "") +
            '"><strong>' +
            esc(key) +
            "</strong>" +
            (groups[key] || "") +
            "</div>"
          );
        });
        body =
          view("Quarterly objectives", x.campaigns) +
          '<div class="month">' +
          ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
            .map((d) => "<strong>" + d + "</strong>")
            .join("") +
          cells.join("") +
          "</div>";
      } else
        body =
          view("Quarterly objectives", x.campaigns) +
          '<div class="' +
          (mode === "list" ? "" : "compare") +
          '">' +
          Object.entries(groups)
            .map(([key, v]) => "<div><h3>" + esc(key) + "</h3>" + v + "</div>")
            .join("") +
          "</div>";
    }
    if (tab === "sources")
      body =
        "<p>" +
        esc(x.text) +
        "</p><small>" +
        esc([x.publisher, x.date, x.url].join(" · ")) +
        "</small>" +
        (edit
          ? form(
              "Revise",
              "source",
              Object.fromEntries(
                Object.keys(source).map((k) => [k, x[k] ?? source[k]]),
              ),
              ref,
            ) + act("Delete source", "delete")
          : "");
    if (tab === "sources" && review)
      body += form(
        "Review source",
        "sourceReview",
        { decision: options(["accepted", "disputed"]), note: "" },
        ref,
      );
    if (tab === "brief") {
      body = x.items
        .map(
          (a) =>
            "<p>" +
            esc(
              [
                a.row,
                a.fields.objective,
                a.fields.channel,
                a.owner,
                a.state,
                a.estimate == null
                  ? "Estimate pending"
                  : a.estimate + " local units",
                ...a.errors,
              ].join(" · "),
            ) +
            "</p>",
        )
        .join("");
      if (edit && x.state === "draft" && (manage || x.author === data.user)) {
        body += form(
          "Resume brief",
          "brief",
          {
            scope: x.scope,
            mode: x.mode,
            risk: x.risk,
            limit: x.limit,
            rights: x.rights || "",
            constraints: x.constraints || "",
            success: x.success || "",
            sources: x.sources || [],
            campaign: x.campaign || "",
            items: x.items.map((a) => ({ ...a.fields, owner: a.owner })),
          },
          { ...ref, form: x.form },
        );
      }
      const valid = x.items
        .filter((a) => a.state === "draft" && (manage || a.owner === data.user))
        .map((a) => a.row);
      const pending = x.items.filter(
        (a) =>
          ["draft", "invalid"].includes(a.state) &&
          (manage || a.owner === data.user),
      );
      if (edit && pending.length)
        body +=
          form("Process valid rows", "process", { rows: valid }, ref) +
          form(
            "Correct rows",
            "correct",
            {
              rows: pending.map((a) => a.row),
              corrections: Object.fromEntries(
                pending.map((a) => [a.row, { ...a.fields, owner: a.owner }]),
              ),
            },
            ref,
          ) +
          form(
            "Cancel rows",
            "cancelItems",
            { rows: pending.map((a) => a.row) },
            ref,
          );
    }
    if (tab === "brief" && edit) {
      const ready = x.items.filter(
        (a) =>
          ["ready", "manual"].includes(a.state) &&
          (manage || a.owner === data.user),
      );
      if (ready.length)
        body += form(
          "Cancel processed rows",
          "cancelItems",
          { rows: ready.map((a) => a.row) },
          ref,
        );
    }
    if (tab === "claim") {
      const q = params.get("queue");
      if (
        q &&
        q !== "all" &&
        (q === "review" ? x.clear : !x.issues.includes(q))
      )
        continue;
      body =
        "<p>" +
        esc(x.clear ? "Verified" : x.issues.join(", ") || "Needs review") +
        "</p>" +
        view("Citations", x.citations) +
        (edit || review
          ? form(
              "Rewrite or replace evidence",
              "claim",
              {
                ...claim,
                text: x.text,
                refs: x.refs,
                client: x.client || "",
                brief: x.brief,
                kind: x.kind,
              },
              ref,
            )
          : "") +
        (review ? form("Verify", "verify", { consent: "" }, ref) : "");
    }
    if (tab === "prompt") {
      body = form(
        "Test compilation",
        "compile",
        {
          inputs: { audience: "", channel: "X", budget: 6, task: x.task },
          claims: [],
          capabilities: ["text"],
          ...(state.policies.length ? { policy } : {}),
        },
        ref,
        true,
      );
      if (manage)
        body +=
          form(
            "Edit fragment",
            "prompt",
            Object.fromEntries(Object.keys(prompt).map((k) => [k, x[k]])),
            ref,
          ) +
          act("Branch", "branch") +
          form("Revert", "revert", { revision: 1 }, ref) +
          (x.state === "approved" ? act("Pin", "pin") : "");
      if (review && !state.private && x.state === "draft")
        body += act("Approve", "approvePrompt");
    }
    if (tab === "request") {
      if (["queued", "unknown"].includes(x.state))
        body = act("Poll / reconcile", "poll") + act("Cancel", "cancelRequest");
      if (x.result?.base64)
        body +=
          '<a download="simulation" href="data:' +
          esc(x.result.mime) +
          ";base64," +
          esc(x.result.base64) +
          '">Save simulated output</a>';
    }
    if (tab === "workflow") {
      body = pretty(x.tasks);
      if (x.state === "selection")
        body +=
          '<div class="compare">' +
          x.concepts
            .map(
              (a) =>
                "<div>" +
                pretty(a) +
                act("Lock metaphor", "choose", { concept: a.id }) +
                "</div>",
            )
            .join("") +
          "</div>" +
          act("Reject concepts", "reject");
      if (["running", "handoff"].includes(x.state))
        body +=
          x.mode === "manual"
            ? form("Hand off", "advance", { result: "" }, ref)
            : x.mode === "automated"
              ? button("Run to checkpoint", async () => {
                  await api("production", { op: "run", id, base });
                  say("Queued. You can leave this page.");
                  for (let n = 0; n < 15 && root.isConnected; n++) {
                    await new Promise((resolve) => setTimeout(resolve, 1100));
                    if (!root.isConnected) return;
                    const current = (await api("production")).workflow.find(
                      (v) => v.id === id,
                    );
                    if (current?.data.state !== "running") break;
                  }
                  if (root.isConnected) await production(main);
                }) + act("Run next step", "advance")
              : act("Run next step", "advance");
      if (x.selected)
        body += form("Branch variant", "variant", { angle: "" }, ref);
      if (x.state === "draft")
        body += act("Create five drafts", "drafts", { workflow: id });
      else if (!["canceled", "rejected"].includes(x.state))
        body += act("Stop", "stop");
    }
    if (tab === "copy")
      body =
        '<div class="compare">' +
        Object.entries(x.channels)
          .map(([channel, c]) => {
            const {
              hook,
              body,
              cta,
              caption,
              disclosures,
              order,
              alt,
              links,
              executive,
            } = c;
            return (
              "<section><h3>" +
              esc(channel) +
              "</h3><p>" +
              (c.verified ? "Signed" : esc(c.review || "Review required")) +
              "</p>" +
              view(
                "Verified claim references",
                data.claim
                  .filter((r) => r.data.clear)
                  .map((r) => ({
                    id: r.id,
                    version: r.version,
                    text: r.data.text,
                    citations: r.data.citations,
                  })),
              ) +
              (edit
                ? form(
                    "Save " + channel,
                    "editCopy",
                    {
                      hook,
                      body,
                      cta,
                      caption,
                      disclosures,
                      order,
                      alt,
                      links,
                      executive,
                      claims: c.claims || [],
                    },
                    { ...ref, channel },
                    false,
                    true,
                  ) + act("Regenerate caption", "caption", { channel })
                : pretty(c)) +
              (review && !state.private
                ? form(
                    "Sign off",
                    "signoff",
                    { permission: "", protected: c.protected },
                    { ...ref, channel },
                  )
                : "") +
              "</section>"
            );
          })
          .join("") +
        "</div>";
    if (tab === "template" && review && !state.private && x.state === "draft")
      body += act("Approve snapshot", "approveTemplate");
    if (
      ["sources", "claim", "prompt", "template", "workflow", "copy"].includes(
        tab,
      )
    )
      body += button("History", () =>
        send(
          { op: "history", kind: tab === "sources" ? "source" : tab, id },
          true,
        ),
      );
    cards +=
      '<article class="panel"><h2>' +
      esc(title) +
      "</h2><small>" +
      esc(id + " · v" + base + " · " + (x.state || "")) +
      "</small>" +
      body +
      view("Inspect", x) +
      "</article>";
  }
  root.innerHTML =
    '<div class="panel">' +
    top +
    "</div>" +
    (cards || "<p>No matching records yet.</p>");
  for (const field of root.querySelectorAll("form[data-entry]")) {
    const { op, fixed } = forms[field.dataset.entry];
    if (op !== "editCopy") continue;
    const values = buffer.get(fixed.id + "/" + fixed.channel);
    for (const [k, v] of Object.entries(values || {}))
      field.elements.namedItem(k).value = v;
  }
  async function pending(el, fn) {
    if (el.disabled) return;
    el.disabled = true;
    try {
      await fn();
    } catch (e) {
      say(e.message + " · Check inputs and retry");
    } finally {
      el.disabled = false;
    }
  }
  root.onclick = (e) => {
    const b = e.target.closest("[data-work]");
    if (b) pending(b, actions[b.dataset.work]);
  };
  root.onsubmit = (e) => {
    e.preventDefault();
    e.stopPropagation();
    const f = e.target,
      values = Object.fromEntries(new FormData(f));
    if (f.id === "lookup") {
      location.search = new URLSearchParams(values);
      return;
    }
    pending(f.querySelector("button"), async () => {
      const { op, fields, fixed, preview } = forms[f.dataset.entry];
      for (const [k, v] of Object.entries(fields)) {
        if (typeof v === "boolean") values[k] = values[k] === "true";
        if (typeof v === "number") values[k] = Number(values[k]);
        if (v !== null && typeof v === "object" && !v.list)
          values[k] = JSON.parse(values[k]);
      }
      if (fixed.form === "guided" && !values.items) {
        const { objective, audience, channel, owner } = values;
        values.items = [{ objective, audience, channel, owner }];
      }
      const payload = { op, ...values, ...fixed };
      if (op === "editCopy") return send({ op, changes: values, ...fixed });
      if (op === "export") {
        const bundle = await api("production", {
          ...payload,
          permission: values.permission === "Yes",
        });
        const a = document.createElement("a");
        a.href = URL.createObjectURL(new Blob([JSON.stringify(bundle)]));
        a.download = "brand.json";
        a.click();
        URL.revokeObjectURL(a.href);
        return;
      }
      return send(payload, preview);
    });
  };
  if ($("#bundle"))
    $("#bundle").onchange = (e) =>
      pending(e.target, async () => {
        const bundle = JSON.parse(await e.target.files[0].text());
        const r = await api("knowledge/imports", { bundle });
        $("#transfer").innerHTML =
          pretty(r) +
          button("Import as new drafts", () =>
            send(
              { bundle, confirm: r.digest, conflict: "copy" },
              false,
              "knowledge/imports",
            ),
          );
      });
}
