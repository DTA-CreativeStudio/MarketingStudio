const $ = (s) => document.querySelector(s),
  app = $("#app"),
  esc = (v) =>
    String(v ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt() + ";");
let epoch = 0,
  me,
  state,
  brand,
  project,
  timer,
  streams,
  jobTimer;
const logo = `<div class="word"><span class="mark">✳</span> Marketing Studio</div>`;
function say(s) {
  clearTimeout(timer);
  $("#status").textContent = s;
  timer = setTimeout(() => ($("#status").textContent = ""), 4500);
}
async function api(path, body) {
  const n = epoch,
    raw = body instanceof File;
  const options = {
    method: body ? "POST" : "GET",
    headers: {
      "X-CSRFToken":
        document.cookie.split("csrftoken=")[1]?.split(";")[0] || "",
      ...(body ? { "Idempotency-Key": crypto.randomUUID() } : {}),
      "X-Brand": brand || "",
      "Content-Type": raw ? "application/octet-stream" : "application/json",
    },
    body: raw ? body : JSON.stringify(body),
  };
  let res;
  try {
    res = await fetch("/v1/" + path, options);
  } catch (error) {
    // Replay the same request key after a lost response. Never replay credentials.
    if (
      epoch !== n ||
      !body ||
      ["accept", "login", "logout", "scopes", "control", "platform"].includes(
        path,
      )
    )
      throw error;
    res = await fetch("/v1/" + path, options);
  }
  const data = await res.json().catch(() => ({ error: "Request failed" }));
  if (n !== epoch) throw Error("Workspace changed");
  if (res.status === 403 && path.startsWith("state")) {
    login();
  }
  if (!res.ok) throw Object.assign(Error(data.error), { status: res.status });
  return data;
}
const link = (path, label) =>
  `<a href="/${path}" class="${location.pathname === "/" + path ? "on" : ""}">${esc(label)}</a>`;
const btn = (op, title, id = "", primary = false) =>
  `<button type="button" data-op="${op}" data-id="${esc(id)}" class="${primary ? "primary" : ""}">${esc(title)}</button>`;
const input = (name, title, value = "", type = "text", extra = "required") =>
  `<label>${title}<input name="${name}" type="${type}" value="${esc(value)}" ${extra}></label>`;
const submit = (s) => `<button class="primary">${s}</button>`;
const select = (name, label, list, value) =>
  `<label>${label}<select name="${name}">${list.map(([id, title]) => `<option value="${esc(id)}" ${id == value ? "selected" : ""}>${esc(title)}</option>`).join("")}</select></label>`;
const can = (a) => state.actions.includes(a);
function login() {
  brand = null;
  const federation =
    '<details class="panel"><summary>Local federation test</summary><form id="challenge"><button>Request identity nonce</button><output id="nonce" aria-live="polite"></output></form><form id="federation"><label>Synthetic identity token<input type="password" autocomplete="off" name="id_token" required></label><button>Verify test identity</button></form></details>';
  app.innerHTML =
    `<form class="panel login" id="login">${logo}<h1>Welcome back</h1><p>Sign in to your local workspace.</p>${input("username", "Username")}${input("password", "Password", "", "password")}${submit("Sign in")}</form><details class="panel"><summary>Create a trial workspace</summary><form id="signup">${input("email", "Email", "", "email")}${input("password", "Password (12 or more characters)", "", "password")}${input("organization", "Organization")}${input("brand", "First brand")}${submit("Request verification")}</form><form id="verify">${input("token", "Local test mail token")}${submit("Verify email")}</form></details>` +
    federation;
}
async function boot() {
  try {
    me = await api("scopes");
    if (me.staff && location.pathname === "/platform") {
      app.innerHTML = '<main tabindex="-1"></main>' + btn("logout", "Sign out");
      return controls($("main"), true);
    }
    if (!me.choices.length) {
      app.innerHTML = `<form id="accept" class="login panel">${input("token", "Invitation token")}${submit("Accept invite")} ${btn("logout", "Sign out")}</form>`;
      return;
    }
    if (!me.choices.some((c) => c.b === me.current?.[1]))
      me = await api("scopes", me.choices[0]);
    brand = me.current[1];
    await refresh();
  } catch (e) {
    if (e.status === 403) login();
    else {
      app.innerHTML = btn("reload", "Retry");
      say(e.message);
    }
  }
}
async function refresh() {
  clearTimeout(jobTimer);
  state = await api("state" + pageQuery());
  streams = state.policies.find((x) => x.id === state.active)?.streams || [
    "Strategy",
    "Campaigns",
    "Concepts",
    "Visuals",
    "Professional social",
    "Photo stories",
    "Motion",
    "Performance",
  ];
  app.innerHTML = `<div class="layout"><aside>${logo}${select(
    "workspace",
    "Workspace / Brand",
    me.choices.map((x) => [x.b, x.name + " · " + x.label]),
    brand,
  )}<nav>${link("", "Projects")}${link("assets", "Asset library")}${can("edit") || can("review") ? link("production", "Production") : ""}${link("inbox", "Review inbox")}${link("brand", "Brand versions")}${link("settings", "Settings")}</nav><small>Workstreams</small><nav>${streams.map((s, i) => link("stream/" + i, s)).join("")}</nav></aside><div><header><input id="search" type="search" aria-label="Find a project" placeholder="Search projects   Ctrl K"><span class="pill">${esc(me.user)} · ${state.role}</span>${btn("jobs", "Jobs (" + state.jobs.length + ")")}${btn("logout", "Sign out")}</header><main tabindex="-1"></main></div></div><dialog></dialog>`;
  const [, page, id] = location.pathname.split("/");
  const main = $("main");
  project = state.projects.find((p) => p.id === id);
  if (can("edit") || can("review"))
    document
      .querySelector("aside nav")
      .insertAdjacentHTML("beforeend", link("formats", "Formats"));
  $("aside nav").insertAdjacentHTML(
    "beforeend",
    link("operations", "Operations") +
      link("control", "Help & controls") +
      (me.staff ? '<a href="/platform">Platform</a>' : ""),
  );
  if (page === "operations") return operations(main);
  if (page === "control") return controls(main, false);
  if (page === "formats") return formats(main);
  if (page === "production") return production(main);
  if (
    page === "project" &&
    project?.scene &&
    (project.scene.pages || location.search.includes("layers=1")) &&
    can("edit")
  ) {
    try {
      await layers(main, project);
    } catch (e) {
      main.innerHTML =
        "<h1>Layer editor unavailable</h1><p>" +
        esc(e.message) +
        "</p><p>Check original assets and rights, then retry.</p>" +
        link("assets", "Inspect assets") +
        ' <a href="">Retry</a>';
      return;
    }
    if (state.jobs.some((j) => ["queued", "running"].includes(j.state)))
      jobTimer = setTimeout(poll, 1400);
    return;
  }
  main.innerHTML =
    (state.private
      ? `<p class="panel">Private drafts only. Real release blocked pending original logo files, rights and final review.</p>`
      : "") +
    (page === "assets"
      ? assets()
      : page === "settings"
        ? settings()
        : page === "brand"
          ? policies()
          : page === "project"
            ? editor()
            : page === "new"
              ? newForm()
              : home(page, id));
  if ($("#scene")) {
    main.insertAdjacentHTML("afterbegin", details());
    main.insertAdjacentHTML(
      "beforeend",
      btn("revisions", "Revision history", project.id),
    );
    if (project?.scene && can("edit"))
      main.insertAdjacentHTML(
        "afterbegin",
        link("project/" + project.id + "?layers=1", "Layer editor"),
      );
    preview();
  }
  if (page !== "settings" && page !== "new" && page !== "project")
    main.insertAdjacentHTML(
      "beforeend",
      pager(
        page === "assets"
          ? "assets"
          : page === "brand"
            ? "policies"
            : "projects",
      ),
    );
  if (page === "assets") {
    const field = $("#find");
    field.value = new URLSearchParams(location.search).get("assetQuery") || "";
    field.insertAdjacentHTML("afterend", btn("findAll", "Search all assets"));
  }
  if (page === "settings" && can("manage"))
    $("#diff").insertAdjacentHTML(
      "beforebegin",
      btn("invitations", "Invitations"),
    );
  if (page === "settings" && can("audit"))
    $("#diff").insertAdjacentHTML(
      "beforebegin",
      btn("auditMore", "Older audit records"),
    );

  for (const canvas of document.querySelectorAll(".art canvas"))
    paint(
      canvas,
      state.projects.find((p) => p.id === canvas.dataset.project).scene,
    );
  if (state.jobs.some((j) => ["queued", "running"].includes(j.state)))
    jobTimer = setTimeout(poll, 1400);
}
async function poll() {
  try {
    const updated = await api("state" + pageQuery());
    state.jobs = updated.jobs;
    if (project) {
      const newer = updated.projects.find((p) => p.id === project.id);
      if (newer && (!$("#board") || newer.head === project.head))
        Object.assign(project, newer);
    }
    if ($("#output")) $("#output").innerHTML = output();
    if ($("dialog")?.open && $("dialog").dataset.mode === "jobs") jobs();
    if (state.jobs.some((j) => ["queued", "running"].includes(j.state)))
      jobTimer = setTimeout(poll, 1400);
    else {
      say("Job updated");
      if ($("#output")) $("#output").innerHTML = output();
    }
  } catch (e) {
    say(e.message);
  }
}
function home(page, id) {
  let list = state.projects.filter((p) =>
    page === "stream"
      ? p.stream == id
      : page === "inbox"
        ? p.state === "pending"
        : true,
  );
  return `<section class="hero"><div class="eyebrow">Creative workspace</div><h1>${esc(page === "stream" ? streams[id] : page === "inbox" ? "Review inbox" : "Projects")}</h1><p>${page === "inbox" ? "Check the rendered proof before deciding." : "Design, revise and review private drafts."}</p>${can("edit") ? `<a class="new" href="/new?stream=${Number(id) || 0}">＋ New project</a>` : ""}</section><h2>Recent work</h2><div class="grid">${list.map((p) => `<a class="card" href="/project/${p.id}"><div class="art">${p.scene ? `<canvas data-project="${p.id}"></canvas>` : "Blank brief"}</div><h3>${esc(p.name)}</h3><small>${esc(streams[p.stream])} · ${p.state || "Draft"}</small></a>`).join("") || "<p>No projects here yet.</p>"}</div>`;
}
function newForm() {
  return `<form class="panel" id="new"><h1>New brief</h1>${input("name", "Project title")}${select(
    "stream",
    "Workstream",
    streams.map((s, i) => [i, s]),
    new URLSearchParams(location.search).get("stream"),
  )}${submit("Create project")}</form>`;
}
const picker = (key, value, optional = false) =>
  select(
    key,
    key[0].toUpperCase() + key.slice(1),
    [
      ...(optional ? [["", "Unresolved"]] : []),
      ...state.assets
        .filter(
          (a) =>
            a.state === "ready" &&
            a.rights.consent &&
            a.rights.expiry >= new Date().toISOString().slice(0, 10),
        )
        .map((a) => [a.id, a.name + " · " + a.hash.slice(0, 7)]),
    ],
    value ||
      (!optional &&
        state.assets.find(
          (a) =>
            a.state === "ready" &&
            a.rights.consent &&
            a.name === "Orbit " + key,
        )?.id),
  );
function output() {
  const p = project,
    j = state.jobs.find(
      (x) => x.r === p.head && x.kind === "render" && x.state === "succeeded",
    );
  return j || p.proof
    ? `<h3>Rendered proof</h3><img alt="Saved PNG proof" width="230" src="/v1/jobs/${p.evidence_job || p.proof || j.id}/preview"><p><a href="/v1/jobs/${p.evidence_job || p.proof || j.id}/download">Download draft PNG</a></p>${!p.state && can("edit") ? btn("review", "Request review") : ""}${!state.private && p.state === "pending" && can("review") ? btn("approved", "Approve") + btn("rejected", "Reject") : ""}`
    : "";
}
function pageUrl(p, n) {
  return "/v1/projects/" + p.id + "/page?revision=" + p.head + "&page=" + n;
}
function editor() {
  if (project?.scene?.pages)
    return (
      "<h1>" +
      esc(project.name) +
      "</h1>" +
      project.scene.pages
        .map(
          (pg, n) =>
            '<img loading="lazy" style="max-width:100%" alt="Saved page ' +
            (n + 1) +
            '" src="' +
            pageUrl(project, n) +
            '">',
        )
        .join("") +
      '<div id="output">' +
      output() +
      "</div>"
    );

  if (!project) return "<p>Project unavailable in this workspace.</p>";
  const p = project,
    s = p.scene || {};
  return `<h1>${esc(p.name)}</h1><p>1080 × 1350 · ${p.state || "Draft"} · ${esc(p.digest?.slice(0, 12))}</p><div class="split"><div class="proof"><canvas aria-label="Live sketch"></canvas></div><div class="panel"><form id="scene"><fieldset ${can("edit") ? "" : "disabled"}><legend>Layers</legend>${input("text", "Headline", s.text, "text", "required maxlength=96")}${input("background", "Background", s.background || "#19372f", "color")}${picker("image", s.image)}${picker("logo", s.logo)}${input("footer", "Footer", s.footer, "text", "required maxlength=50")}${can("edit") ? submit("Save revision") : ""}</fieldset></form><p>Live sketch. Save before rendering. ${link("assets", "Manage assets")}</p>${p.head && can("jobs") ? btn("render", "Render saved PNG") : ""}<div id="output">${output()}</div></div></div>`;
}
async function paint(c, s) {
  if (s?.pages && c.dataset.project) {
    const p = state.projects.find((p) => p.id === c.dataset.project);
    const img = new Image();
    img.onload = () => {
      c.width = img.naturalWidth;
      c.height = img.naturalHeight;
      c.getContext("2d").drawImage(img, 0, 0);
    };
    img.onerror = () =>
      c.replaceWith(document.createTextNode("Preview unavailable"));
    img.src = pageUrl(p, 0);
    return;
  }
  c.width = 540;
  c.height = 675;
  const ctx = c.getContext("2d");
  ctx.fillStyle = s.background;
  ctx.fillRect(0, 0, 540, 675);
  const rgb = parseInt(s.background.slice(1), 16);
  ctx.fillStyle =
    (rgb >> 16) * 0.299 + ((rgb >> 8) & 255) * 0.587 + (rgb & 255) * 0.114 < 145
      ? "#fff"
      : "#111";
  ctx.font = "bold 40px sans-serif";
  ctx.fillText(s.text, 31, 156, 478);
  ctx.font = "16px sans-serif";
  ctx.fillText(s.footer, 31, 640, 478);
  await Promise.all(
    ["image", "logo"].map(async (k) => {
      if (!s[k]) return;
      const img = new Image();
      img.src = "/v1/assets/" + s[k] + "/preview";
      try {
        await img.decode();
        if (c.dataset.key === undefined || c.dataset.key === JSON.stringify(s))
          k === "logo"
            ? ctx.drawImage(img, 31, 25, 90, 58)
            : ctx.drawImage(img, 31, 270, 478, 335);
      } catch {
        say("Asset unavailable. Check rights.");
      }
    }),
  );
}
function preview() {
  const s = Object.fromEntries(new FormData($("#scene"))),
    c = $(".proof canvas");
  if (!can("edit"))
    return paint(
      c,
      project.scene || { background: "#ffffff", text: "", footer: "" },
    );
  c.dataset.key = JSON.stringify(s);
  paint(c, s);
}
function assets() {
  return `<h1>Asset library</h1>${can("edit") ? `<details><summary>Upload or replace an image</summary><form id="upload">${input("file", "Original", "", "file", "required accept='image/png,image/jpeg'")}${picker("parent", null, true)}<small>Choose a parent to create a replacement version.</small>${input("tags", "Tags", "", "text", "")}${["owner", "license", "territory", "expiry"].map((k) => input(k, k, k === "territory" ? "Worldwide" : "", k === "expiry" ? "date" : "text")).join("")}${input("consent", "Consent confirmed", "", "checkbox")}${submit("Upload")}</form></details>` : ""}<input id="find" placeholder="Filter assets or tags" aria-label="Filter assets"><div class="grid">${state.assets.map((a) => `<article class="card">${a.availability === "ready" ? `<div class="art"><img alt="" src="/v1/assets/${a.id}/preview"></div>` : ""}<h3>${esc(a.name)}</h3>${esc(a.tags)}<details><summary>${a.availability} · ${esc(a.rights.expiry)}</summary><pre>${esc(JSON.stringify(a.rights, null, 2))}</pre>${a.hash || ""}<p>Version ${a.id}<br>Parent ${a.parent || "Original"}</p>${btn("lineage", "Version history", a.id)}${rights(a)}<p>Preview hash ${a.preview_hash || "Unavailable"}</p>${can("edit") ? `<form id="tags-${a.id}">${input("tags", "Tags", a.tags, "text", "maxlength=300")}${submit("Update tags")}</form>` : ""}${a.state === "quarantine" && can("edit") ? `<form id="resume-${a.id}">${input("file", "Resume interrupted upload", "", "file")}${submit("Retry upload")}</form>` : a.rights.consent ? btn("download", "Download original", a.id) : "Consent revoked"}${can("edit") ? btn("revoke", "Revoke consent", a.id) : ""}</details></article>`).join("") || "No assets yet."}</div>`;
}
function policies() {
  return `<h1>Brand versions</h1>${can("policy") ? setupWizard() : ""}${state.policies.map((p) => `<section class="panel"><h3>${p.digest.slice(0, 10)} · ${p.id === state.active ? "Active" : p.state}</h3><p>${esc(p.created)} · Provisional defaults</p>${can("policy") || can("review") ? btn("compare", "Compare with active", p.id) : ""}${can("policy") ? btn("validate", "Validate policy", p.id) : ""}${!state.private && p.state === "draft" && can("review") ? btn("approve", "Approve policy", p.id) : !state.private && p.state === "approved" && can("policy") ? (state.active === p.id ? "" : btn("activate", state.active ? "Switch to this policy" : "Publish policy internally", p.id)) : ""}</section>`).join("") || "No versions yet."}<pre id="diff"></pre>`;
}
function limits() {
  return select("limited", "Limit to brand", [
    ["", "All brands"],
    ...me.choices
      .filter((x) => x.t === me.current[0])
      .map((x) => [x.b, x.label]),
  ]);
}
function settings() {
  return `<h1>Settings</h1><section class="panel">${can("billing") ? btn("usage", "Usage") : ""} Review rule · ${state.dual ? "Two people" : "Owner may self-review"}<p>${can("audit") ? btn("audit", "Audit trail") : ""}${can("manage") ? btn("members", "Members") : ""}</p>${
    can("manage")
      ? `${
          state.role === "owner"
            ? `<details><summary>Change member access</summary><form id="members">${input("actor", "Member number", "", "number")}${select(
                "role",
                "Access",
                [
                  "guest",
                  "creator",
                  "strategist",
                  "admin",
                  "reviewer",
                  "publisher",
                  "analyst",
                  "billing",
                  "support",
                  "owner",
                  "revoked",
                ].map((x) => [x, x]),
              )}${limits()}${input("reason", "Reason")}${submit("Update member")}</form></details>${state.private ? "" : btn("authority", state.dual ? "Allow owner self-review" : "Require two people")}`
            : ""
        }<form id="invite">${limits()}${input("username", "Existing username")}${select(
          "role",
          "Role",
          [
            "guest",
            "creator",
            "reviewer",
            "analyst",
            "publisher",
            "strategist",
            "billing",
          ].map((s) => [s, s]),
        )}${submit("Create invitation")}</form>`
      : ""
  }<form id="accept">${input("token", "Invite token")}${submit("Accept invite")}</form><pre id="diff"></pre></section>`;
}
function jobs() {
  const box = $("dialog");
  const focus = box.querySelector(":focus")?.dataset;
  box.dataset.mode = "jobs";
  box.innerHTML = `${btn("close", "Close")}<h2>Jobs</h2>${can("jobs") ? btn("thumbnail", "Test thumbnail") : ""}${state.jobs.map((j) => `<div class="panel"><strong>${j.kind} · ${j.state}</strong>${j.error_code ? `<p>${esc(j.error_code)} · attempt ${j.attempt}</p>` : ""}<p>${j.id}</p><progress value="${j.progress}" max="100"></progress> ${j.progress}%<p>${j.state === "succeeded" ? `<a href="/v1/jobs/${j.id}/download">Download PNG</a>` : can("jobs") && (j.actor === state.actor || can("manage")) ? (["dead", "canceled"].includes(j.state) ? btn("retry", "Retry", j.id) : btn("cancel", "Cancel", j.id)) : ""}</p></div>`).join("") || "<p>No jobs yet.</p>"}`;
  if (!box.open) box.showModal();
  if (focus)
    box
      .querySelector(`[data-op="${focus.op}"][data-id="${focus.id}"]`)
      ?.focus();
  if (state.next?.jobs)
    box.insertAdjacentHTML(
      "beforeend",
      btn("older", "Older jobs", state.next.jobs),
    );
}
function action(fn) {
  return async (e) => {
    try {
      await fn(e);
    } catch (err) {
      say(err.message);
      if (err.status === 403 && !brand) login();
    }
  };
}
document.onsubmit = action(async (e) => {
  e.preventDefault();
  const f = e.target,
    d = Object.fromEntries(new FormData(f));
  if (f.id.startsWith("resume-")) {
    await api("assets/" + f.id.slice(7) + "/upload", d.file);
    return refresh();
  }
  if (f.id.startsWith("tags-")) {
    const id = f.id.slice(5);
    await api("assets/" + id + "/metadata", {
      tags: d.tags,
      version: state.assets.find((a) => a.id === id).version,
    });
    return refresh();
  }
  if (f.id.startsWith("rights-")) {
    const id = f.id.slice(7),
      a = state.assets.find((x) => x.id === id);
    const { reason, ...values } = d;
    if (can("policy"))
      for (const k of ["presenter", "portable", "reference", "restricted"])
        values[k] = values[k] === "on";
    await api("assets/" + id + "/rights", {
      version: a.version,
      rights: { ...a.rights, ...values, consent: true },
      reason,
    });
    return refresh();
  }
  switch (f.id) {
    case "details":
      await api("projects/" + project.id + "/details", {
        name: d.name,
        stream: Number(d.stream),
        version: project.version,
        base: project.head,
      });
      break;
    case "signup":
      await api("signup", d);
      say("Check the local test mailbox for your verification token.");
      return;
    case "verify":
      if (!(await api("verify", d)).verified) {
        say("Verification received. Provisioning needs a staff retry.");
        return;
      }
      login();
      say("Verified. Sign in with your email.");
      return;
    case "login":
      await api("login", d);
      return boot();
    case "federation":
      await api("oidc", d);
      f.reset();
      return boot();
    case "challenge":
      $("#nonce").textContent = (await api("oidc", {})).nonce;
      return;
    case "new":
      d.stream = Number(d.stream);
      location.href = "/project/" + (await api("projects", d)).id;
      return;
    case "scene":
      await api("projects/" + project.id + "/revisions", {
        base: project.head,
        scene: d,
      });
      break;
    case "upload": {
      const id = (
        await api("assets", {
          name: d.file.name,
          tags: d.tags,
          parent: d.parent || null,
          rights: {
            owner: d.owner,
            license: d.license,
            territory: d.territory,
            expiry: d.expiry,
            consent: f.elements.consent.checked,
          },
        })
      ).id;
      await api("assets/" + id + "/upload", d.file);
      break;
    }
    case "policy": {
      const data = {
        base: state.policies[0]?.id,
        streams: streams.map((_, i) => d["s" + i]),
        logos: Object.fromEntries(
          ["light", "dark", "icon"].filter((k) => d[k]).map((k) => [k, d[k]]),
        ),
      };
      if (d.files?.name) {
        data.files = {};

        for (const file of f.elements.files.files)
          data.files[file.name] = await file.text();
      }
      await api("policies", data);
      break;
    }
    case "members":
      await api("members", {
        ...d,
        limited: d.limited || null,
        actor: Number(d.actor),
      });
      return boot();
    case "invite":
      d.limited = d.limited || null;
      $("#diff").textContent = (await api("invite", d)).token;
      return;
    case "accept":
      await api("accept", d);
      return boot();
  }
  say("Saved");
  await refresh();
});
document.onclick = action(async (e) => {
  const target = e.target.closest("[data-op]");
  if (!target) return;
  const { op, id } = target.dataset;
  switch (op) {
    case "stage": {
      if (id === "2" && $("#policy").elements.files?.files.length) {
        const files = {};
        for (const f of $("#policy").elements.files.files)
          files[f.name] = await f.text();
        const summary = await api("policies/inspect", { files });
        summary.streams.forEach(
          (value, i) => ($("#policy").elements["s" + i].value = value),
        );
        say(summary.changed.length + " changed sources");
      }
      for (const stage of document.querySelectorAll("[data-stage]"))
        stage.hidden = stage.dataset.stage !== id;
      $("#policy fieldset:not([hidden]) :is(input,select,button)")?.focus();
      return;
    }
    case "revisions":
      return showPanel(
        versionList((await api("projects/" + id + "/history")).items),
      );
    case "lineage":
      return showPanel(
        versionList((await api("assets/" + id + "/history")).items),
      );
    case "withdraw":
      await api("invitations/" + id + "/revoke", {});
      return manageList("invitations");
    case "endSessions":
      await api("sessions/revoke", { actor: Number(id) });
      say("Member sessions revoked");
      return;
    case "members":
    case "invitations":
      return manageList(op);
    case "older": {
      const page = await api("state?jobs=" + Number(id));
      state.jobs.push(...page.jobs);
      state.next.jobs = page.next.jobs;
      return jobs();
    }
    case "findAll":
      location.href =
        "/assets?assetQuery=" + encodeURIComponent($("#find").value);
      return;
    case "auditMore": {
      const panel = $("#diff");
      const offset = Number(panel.dataset.offset || 0) + 50;
      const data = await api("audit?offset=" + offset);
      if (data.items.length) {
        panel.dataset.offset = offset;
        panel.textContent = JSON.stringify(data, null, 2);
      } else say("No older records");
      return;
    }
    case "authority":
      await api("authority", { dual: !state.dual });
      break;
    case "logout":
      await api("logout", {});
      location.href = "/";
      return;
    case "reload":
      return boot();
    case "jobs":
      return jobs();
    case "close":
      return $("dialog").close();
    case "render":
    case "thumbnail":
      await api("jobs", {
        kind: op,
        revisionId: op === "render" ? project.head : null,
        idempotencyKey: op === "render" ? project.head : crypto.randomUUID(),
      });
      break;
    case "cancel":
    case "retry":
      await api("jobs/" + id + "/" + op, {});
      break;
    case "review":
      await api("projects/" + project.id + "/review", { base: project.head });
      break;
    case "approved":
    case "rejected":
      await api("reviews/" + project.review + "/decisions", {
        digest: project.digest,
        state: op,
      });
      break;
    case "revoke":
      await api("assets/" + id + "/revoke", {});
      break;
    case "download":
      location.href =
        "/v1/assets/" +
        id +
        "?token=" +
        encodeURIComponent((await api("assets/" + id + "/sign")).token);
      return;
    case "validate":
      $("#diff").textContent = JSON.stringify(
        await api("policies/validate", { id }),
        null,
        2,
      );
      return;
    case "compare": {
      const old = state.active
          ? (await api("policies/" + state.active)).data
          : {},
        draft = (await api("policies/" + id)).data;
      $("#diff").textContent = JSON.stringify(
        Object.fromEntries(
          Object.entries(draft)
            .filter(([k, v]) => JSON.stringify(old[k]) !== JSON.stringify(v))
            .map(([k, v]) => [k, { before: old[k], after: v }]),
        ),
        null,
        2,
      );
      return;
    }
    case "activate":
    case "approve":
      await api("policies/" + op, { id });
      break;
    case "usage":
    case "audit":
      $("#diff").dataset.offset = 0;
      $("#diff").textContent = JSON.stringify(await api(op), null, 2);
      return;
  }
  await refresh();
  if (["thumbnail", "cancel", "retry", "render"].includes(op)) jobs();
});
document.onchange = action(async (e) => {
  if (e.target.name === "workspace") {
    epoch++;
    clearTimeout(jobTimer);
    const choice = me.choices.find((x) => x.b === e.target.value);
    app.textContent = "Switching workspace…";
    await api("scopes", choice);
    location.href = "/";
  }
});
document.oninput = (e) => {
  const el = e.target;
  if (el.id === "search") searchCommands();
  if (el.closest("#scene")) preview();
  if (el.id === "find")
    document
      .querySelectorAll(".card")
      .forEach(
        (c) =>
          (c.hidden = !c.textContent
            .toLowerCase()
            .includes(el.value.toLowerCase())),
      );
};
document.onkeydown = (e) => {
  if (e.ctrlKey && e.key.toLowerCase() === "k") {
    e.preventDefault();
    $("#search")?.focus();
  }
  if (e.key === "Enter" && e.target.id === "find")
    $("[data-op=findAll]").click();
  if (e.key === "Enter" && e.target.id === "search") $("#results a")?.click();
  if (e.key === "Escape" && $("#results")) $("#results").replaceChildren();
};
function pageQuery() {
  const query = new URLSearchParams(location.search);
  const [, route, id] = location.pathname.split("/");
  if (route === "project") query.set("project", id);
  if (route === "stream") query.set("stream", id);
  if (route === "inbox") query.set("inbox", "1");
  return query.size ? "?" + query : "";
}
function pager(key) {
  const attr = key === "projects" ? "offset" : key;
  const query = new URLSearchParams(location.search),
    offset = Number(query.get(attr) || 0);
  function jump(n, label) {
    query.set(attr, n);
    return `<a href="?${esc(query.toString())}">${label}</a>`;
  }
  return `<nav class="row">${offset ? jump(Math.max(offset - 50, 0), "Previous") : ""}${state.next?.[key] ? jump(state.next[key], "Next") : ""}</nav>`;
}
function details() {
  if (!project || !can("edit")) return "";
  return `<details><summary>Project details</summary><form id="details">${input("name", "Project name", project.name)}${select(
    "stream",
    "Workstream",
    streams.map((x, i) => [i, x]),
    project.stream,
  )}${submit("Update project")}</form></details>`;
}
function rights(a) {
  if (!can("edit") || !a.rights.consent) return "";
  const flags = can("policy")
    ? ["presenter", "portable", "reference", "restricted"]
        .map((k) =>
          input(
            k,
            {
              presenter: "Approved presenter consent on file",
              portable: "Licensed for transfer",
              reference: "Reference use permitted",
              restricted: "Restricted",
            }[k],
            "on",
            "checkbox",
            (a.rights[k] ?? k === "reference") ? "checked" : "",
          ),
        )
        .join("")
    : "";
  return `<form id="rights-${a.id}">${["owner", "license", "territory", "expiry"].map((k) => input(k, k, a.rights[k], k === "expiry" ? "date" : "text")).join("")}${flags}${input("reason", "Reason for change")}${submit("Save rights")}</form>`;
}
let searchTimer,
  searchSeq = 0;
function searchCommands() {
  clearTimeout(searchTimer);
  const seq = ++searchSeq,
    field = $("#search"),
    q = field.value.trim();
  if (!$("#results"))
    field.insertAdjacentHTML(
      "afterend",
      '<nav id="results" aria-label="Search results"></nav>',
    );
  const menu = $("#results");
  menu.innerHTML = "";
  if (!q) return;
  searchTimer = setTimeout(async () => {
    const links = [
      ["", "Projects"],
      ["inbox", "Review inbox"],
      ["settings", "Settings"],
      ["brand", "Brand versions"],
      ["assets", "Asset library"],
      ...streams.map((s, i) => ["stream/" + i, s]),
    ];
    if (can("edit")) links.push(["new", "New project"]);
    const routes = links.filter(([, title]) =>
      title.toLowerCase().includes(q.toLowerCase()),
    );
    try {
      const hits = can("read")
        ? (await api("search?q=" + encodeURIComponent(q))).items
        : [];
      if (seq !== searchSeq) return;
      menu.innerHTML =
        [...hits.map((p) => ["project/" + p.id, p.name]), ...routes]
          .map(([path, title]) => link(path, title))
          .join("") || "No results";
    } catch (err) {
      if (seq === searchSeq) say(err.message);
    }
  }, 120);
}
function versionList(rows) {
  return (
    rows
      .map(
        (x) =>
          `<div class="panel"><strong>${esc(x.name || "Revision " + x.version)}</strong><p>${esc(x.created)}</p><small>${esc(x.hash || x.digest)}</small></div>`,
      )
      .join("") || "No versions yet."
  );
}
function showPanel(content) {
  const box = $("dialog");
  box.dataset.mode = "detail";
  box.innerHTML = btn("close", "Close") + content;
  if (!box.open) box.showModal();
}
async function manageList(op) {
  const rows = (await api(op)).items;
  const html = rows
    .map((r) =>
      op === "members"
        ? `<article class="panel">Member ${r.actor} · ${esc(r.role)}<p>${esc(r.limited || "All brands")} ${esc(r.until_at || "")}</p>${state.role === "owner" ? btn("endSessions", "Sign out member", r.actor) : ""}</article>`
        : `<article class="panel">${esc(r.username)} · ${esc(r.role)}<p>${esc(r.expires)}</p>${r.used ? "Accepted" : r.canceled ? "Revoked" : Date.parse(r.expires) < Date.now() ? "Expired" : btn("withdraw", "Revoke invitation", r.id)}</article>`,
    )
    .join("");
  showPanel(
    `<h2>${op === "members" ? "Members" : "Invitations"}</h2>` +
      (html || "No records yet."),
  );
}
function setupWizard() {
  const local = state.policies[0];
  return `<details><summary>Set up a brand draft</summary><form id="policy">
 <fieldset data-stage="1"><legend>1 · Source material</legend>${state.private ? input("files", "Five private source files", "", "file", "multiple") : "<p>Start with a blank commercial workspace.</p>"}
 ${btn("stage", "Continue", "2")}</fieldset>
 <fieldset data-stage="2" hidden><legend>2 · Workstreams</legend>${(local?.streams || streams).map((s, i) => input("s" + i, "Stream " + (i + 1), s)).join("")}${btn("stage", "Back", "1")}${btn("stage", "Continue", "3")}</fieldset>
 <fieldset data-stage="3" hidden><legend>3 · Original logos</legend>${["light", "dark", "icon"].map((k) => picker(k, local?.logos?.[k], true)).join("")}
 <p>Omitted originals stay unresolved. Saving creates a provisional draft.</p>${btn("stage", "Back", "2")}${submit("Validate and save draft")}</fieldset></form></details>`;
}

boot();
