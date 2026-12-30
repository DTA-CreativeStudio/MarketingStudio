// Canvas selection, zoom, history and in-flight requests never enter the scene.
async function layers(main, p) {
  main.innerHTML = "<p>Opening layers…</p>";
  const projectPath = "projects/" + p.id + "/",
    key = "draft:" + me.user + ":" + brand + ":" + p.id,
    scopeEpoch = epoch;
  const [initial, work] = await Promise.all([
    api("production", { op: "migrate", scene: p.scene }),
    api(
      "production" +
        (state.private && state.policies.length
          ? "?policy=" + (state.active || state.policies[0].id)
          : ""),
    ),
  ]);
  const presets = work.presets,
    policy = state.active || (state.private ? state.policies[0]?.id : null);
  let scene = initial.scene,
    base = p.head,
    pageIndex = 0,
    selected = 0,
    zoom = 1,
    saveTimer,
    saving = false,
    dirty = false,
    conflict = false,
    serial = 0,
    drag;
  const past = [],
    future = [],
    images = new Map(),
    clone = structuredClone;
  const page = () => scene.pages[pageIndex],
    list = () => page().layers,
    current = () => list()[selected];
  const pick = (name, label, values) =>
    select(
      name,
      label,
      values.map((v) => [v, v]),
    );
  const tool = (name, label) =>
    '<button type="button" data-tool="' + name + '">' + label + "</button>";
  const tools = {
    undo: "Undo",
    redo: "Redo",
    duplicate: "Duplicate",
    group: "Group with next",
    ungroup: "Ungroup",
    lock: "Lock / unlock",
    align: "Center",
    up: "Raise",
    down: "Lower",
    path: "Add shape",
    add: "Add text",
    remove: "Remove",
    page: "Duplicate page",
    minus: "Zoom −",
    plus: "Zoom +",
    save: "Save now",
    history: "Restore revision",
    proof: "Preview page",
    deletePage: "Remove page",
    guides: "Toggle guides",
    left: "Align left",
    right: "Align right",
    vertical: "Center vertically",
  };
  main.innerHTML =
    "<h1>" +
    esc(p.name) +
    '</h1><div class="tools">' +
    Object.entries(tools)
      .map(([k, v]) => tool(k, v))
      .join("") +
    '<label><input type="checkbox" id="snap" checked> Snap</label></div><p id="sync" role="status">Ready</p><div id="conflict"></div><div class="split"><div class="stage"><canvas id="board" tabindex="0" aria-label="Artwork. Arrow keys move. Shift plus arrow resizes."></canvas></div><section class="panel" id="properties"></section></div><section class="panel" id="adapt"><h2>Adaptive layout</h2>' +
    pick("template", "Layout", presets.templates) +
    pick(
      "size",
      "Canvas size",
      presets.sizes.map((x) => x.join(" × ")),
    ) +
    pick("style", "Style", presets.styles) +
    pick("theme", "Theme", Object.keys(presets.themes)) +
    input("font", "Font", "Studio") +
    input("title", "Template name", p.name) +
    select("claim", "Verified statistic", [
      ["", "No claim"],
      ...work.claim.filter((r) => r.data.clear).map((r) => [r.id, r.data.text]),
    ]) +
    tool("layout", "Reflow") +
    tool("template", "Save template") +
    select(
      "saved",
      "Brand templates",
      work.template.map((r) => [r.id, r.data.title + " · " + r.data.state]),
    ) +
    tool("apply", "Apply template") +
    '<p id="warnings"></p></section>' +
    btn("render", "Render saved PNG") +
    '<div id="output">' +
    output() +
    "</div>";
  const canvas = $("#board"),
    sync = $("#sync"),
    props = $("#properties"),
    notice = $("#conflict"),
    ctx = canvas.getContext("2d");
  let guides = true;
  const draft = sessionStorage.getItem(key);
  if (draft) {
    const recovered = JSON.parse(draft);
    if (JSON.stringify(recovered.scene) !== JSON.stringify(scene)) {
      scene = recovered.scene;
      dirty = true;
      if (recovered.base !== base) showConflict();
      else queue();
    } else sessionStorage.removeItem(key);
  }
  function showConflict() {
    conflict = true;
    sync.textContent = "The saved revision changed. Compare before continuing.";
    notice.innerHTML =
      tool("compare", "Compare revisions") +
      tool("remote", "Use saved version") +
      tool("local", "Keep local as new revision");
  }
  function queue() {
    serial++;
    dirty = true;
    clearTimeout(saveTimer);
    if (!conflict) sync.textContent = "Unsaved changes";
    const proof = $("#output");
    if (proof) proof.hidden = true;
    saveTimer = setTimeout(
      () =>
        save().catch(
          (e) => (sync.textContent = e.message + " · Retry with Save now"),
        ),
      900,
    );
    sessionStorage.setItem(key, JSON.stringify({ scene, base }));
  }
  async function save() {
    if (
      !dirty ||
      saving ||
      conflict ||
      scopeEpoch !== epoch ||
      !main.isConnected
    )
      return;
    saving = true;
    sync.textContent = "Saving…";
    const seq = serial;
    try {
      const result = await api(projectPath + "revisions", { base, scene });
      base = result.id;
      p.head = base;
      if (seq === serial) {
        sessionStorage.removeItem(key);
        dirty = false;
        sync.textContent = "Saved";
        p.scene = clone(scene);
        p.proof = null;
        p.state = null;
        p.evidence_job = null;
        $("#output").innerHTML = "";
        $("#output").hidden = false;
      } else queue();
    } catch (e) {
      if (e.status === 409) showConflict();
      else throw e;
    } finally {
      saving = false;
    }
  }
  function remember() {
    past.push(clone(scene));
    if (past.length > 60) past.shift();
    future.length = 0;
  }
  function draw() {
    const pg = page();
    canvas.width = pg.width;
    canvas.height = pg.height;
    canvas.style.width = zoom * 100 + "%";
    ctx.fillStyle = scene.background;
    ctx.fillRect(0, 0, pg.width, pg.height);
    for (const a of list()) {
      const [x, y, w, h] = a.box;
      ctx.save();
      ctx.translate(x + w / 2, y + h / 2);
      ctx.rotate((a.rotation * Math.PI) / 180);
      ctx.translate(-w / 2, -h / 2);
      if (a.clip) {
        ctx.beginPath();
        ctx.rect(0, 0, w, h);
        ctx.clip();
      }
      ctx.fillStyle = a.style.color || "#ffffff";
      if (a.type === "asset") {
        let img = images.get(a.asset);
        if (!img) {
          img = new Image();
          images.set(a.asset, img);
          img.onload = draw;
          img.onerror = () =>
            (sync.textContent = "Asset unavailable. Check rights.");
          img.src = "/v1/assets/" + encodeURIComponent(a.asset) + "/preview";
        }
        if (img.naturalWidth) {
          const scale = (a.role === "logo" ? Math.min : Math.max)(
            w / img.naturalWidth,
            h / img.naturalHeight,
          );
          const iw = img.naturalWidth * scale,
            ih = img.naturalHeight * scale;
          ctx.drawImage(
            img,
            (w - iw) * a.crop[0],
            (h - ih) * a.crop[1],
            iw,
            ih,
          );
        }
      } else if (a.type === "path") {
        ctx.beginPath();
        for (const [u, v] of a.points) ctx.lineTo(u * w, v * h);
        ctx.fill();
      } else {
        const size = a.style.size;
        ctx.font = size + "px Arial";
        ctx.textBaseline = "top";
        let row = 0,
          pos = 0;
        const colors = (a.runs || []).flatMap((run) =>
          Array(run.text.length).fill(run.color),
        );
        function paintLine(line) {
          const y = row++ * size * 1.25;
          if (!colors.length) {
            ctx.fillText(line, 0, y);
            return;
          }
          pos = a.text.indexOf(line, pos);
          let width = 0;
          for (const ch of line) {
            ctx.fillStyle = colors[pos] || a.style.color;
            ctx.fillText(ch, width, y);
            width += ctx.measureText(ch).width;
            pos += ch.length;
          }
        }
        for (const para of a.text.split("\n")) {
          let line = "";
          for (const word of para.split(" ")) {
            if (line && ctx.measureText(line + " " + word).width > w) {
              paintLine(line);
              line = "";
            }
            if (a.role === "text" && ctx.measureText(word).width > w) {
              for (const ch of word) {
                if (line && ctx.measureText(line + ch).width > w) {
                  paintLine(line);
                  line = "";
                }
                line += ch;
              }
            } else line += (line ? " " : "") + word;
          }
          paintLine(line);
        }
      }
      ctx.restore();
    }
    const [x, y, w, h] = current().box;
    ctx.lineWidth = 3;
    ctx.strokeStyle = "#00bfff";
    ctx.strokeRect(x, y, w, h);
    ctx.fillStyle = "#00bfff";
    ctx.fillRect(x + w - 12, y + h - 12, 24, 24);
    if (!guides) return;
    ctx.setLineDash([9, 8]);
    ctx.beginPath();
    for (const f of [0.06, 0.5, 0.94]) {
      ctx.moveTo(pg.width * f, 0);
      ctx.lineTo(pg.width * f, pg.height);
      ctx.moveTo(0, pg.height * f);
      ctx.lineTo(pg.width, pg.height * f);
    }
    ctx.stroke();
  }
  function refreshTools() {
    pageIndex = Math.min(pageIndex, scene.pages.length - 1);
    selected = Math.min(selected, list().length - 1);
    const a = current();
    props.innerHTML =
      select(
        "page",
        "Page",
        scene.pages.map((v, i) => [i, i + 1]),
        pageIndex,
      ) +
      select(
        "layer",
        "Layer",
        list().map((v, i) => [
          i,
          i + 1 + " · " + v.role + (v.locked ? " · Locked" : ""),
        ]),
        selected,
      ) +
      "<fieldset " +
      (a.locked ? "disabled" : "") +
      ">" +
      ["X", "Y", "Width", "Height"]
        .map((k, i) => input(k, k, a.box[i], "number"))
        .join("") +
      input("rotation", "Rotation", a.rotation, "number") +
      ["horizontal", "vertical"]
        .map((axis) =>
          select(
            axis,
            axis + " constraint",
            ["start", "center", "end", "stretch", "scale"].map((v) => [v, v]),
            a.constraints[axis],
          ),
        )
        .join("") +
      select(
        "clip",
        "Clip",
        [
          [1, "On"],
          [0, "Off"],
        ],
        Number(a.clip),
      ) +
      (a.type === "asset"
        ? select(
            "asset",
            "Original asset",
            [
              [a.asset, "Current original"],
              ...state.assets
                .filter((v) => v.availability === "ready" && v.id !== a.asset)
                .map((v) => [v.id, v.name]),
            ],
            a.asset,
          )
        : "") +
      (a.type === "path"
        ? '<label>Vector points<textarea name="points">' +
          esc(JSON.stringify(a.points)) +
          "</textarea></label>"
        : "") +
      (a.type === "text"
        ? '<label>Text<textarea name="content">' +
          esc(a.text) +
          "</textarea></label>" +
          input("size", "Font size", a.style.size, "number") +
          input("color", "Color", a.style.color, "color") +
          input("accent", "Selection color", "#f29b35", "color") +
          tool("highlight", "Color selected text")
        : "") +
      (a.type === "asset"
        ? input("cx", "Focal X (%)", a.crop[0] * 100, "number") +
          input("cy", "Focal Y (%)", a.crop[1] * 100, "number")
        : "") +
      '<label>Layer JSON<textarea rows="6" name="json">' +
      esc(JSON.stringify(a)) +
      "</textarea></label>" +
      tool("reset", "Use layout defaults") +
      "</fieldset>";
    draw();
  }
  function move(dx, dy, resize = false) {
    const a = current();
    if (a.locked) return;
    for (const b of list()) {
      if (b.locked || !(a === b || (!resize && a.group && a.group === b.group)))
        continue;
      for (const [i, delta] of [dx, dy].entries()) {
        const k = i + (resize ? 2 : 0);
        b.box[k] = Math.max(
          resize ? 1 : -4096,
          Math.min(4096, b.box[k] + delta),
        );
      }
      b.override = true;
    }
  }
  props.onchange = action(async (e) => {
    const a = current(),
      { name, value } = e.target;
    if (name === "layer") selected = +value;
    else if (name === "page") {
      pageIndex = +value;
      selected = 0;
    } else if (!a.locked) {
      remember();
      if (name === "accent") return;
      if (name === "asset") {
        const asset = state.assets.find(
          (v) => v.id === value && v.availability === "ready",
        );
        if (!asset) throw Error("Choose a ready asset");
        if (["image", "logo"].includes(a.role)) {
          if (
            scene.pages.some((pg) =>
              pg.layers.some((b) => b.role === a.role && b.locked),
            )
          )
            throw Error("Unlock this asset on every page");
          scene[a.role] = asset.id;
          for (const pg of scene.pages)
            for (const b of pg.layers)
              if (b.role === a.role)
                Object.assign(b, { asset: asset.id, hash: asset.hash });
        } else Object.assign(a, { asset: asset.id, hash: asset.hash });
      } else if (name === "horizontal" || name === "vertical")
        a.constraints[name] = value;
      else if (name === "clip") a.clip = value === "1";
      else if (name === "points") {
        const points = JSON.parse(value);
        if (
          !Array.isArray(points) ||
          points.length < 2 ||
          !points.every(
            (v) =>
              Array.isArray(v) &&
              v.length === 2 &&
              v.every((n) => typeof n === "number" && n >= 0 && n <= 1),
          )
        )
          throw Error("Use pairs between zero and one");
        a.points = points;
      } else if (name === "json") {
        const b = JSON.parse(value);
        if (b.id !== a.id || b.type !== a.type || b.role !== a.role)
          throw Error("Keep the existing layer ID and type");
        const test = clone(scene);
        test.pages[pageIndex].layers[selected] = b;
        await api("production", { op: "migrate", scene: test });
        scene = test;
      } else if (name === "content") {
        a.text = value;
        delete a.runs;
      } else if (name === "rotation") a.rotation = +value;
      else if (name === "size") a.style.size = +value;
      else if (name === "color") a.style.color = value;
      else if (name === "cx" || name === "cy")
        a.crop[name === "cx" ? 0 : 1] = +value / 100;
      else a.box[["X", "Y", "Width", "Height"].indexOf(name)] = +value;
      current().override = true;
      queue();
    }
    refreshTools();
  });
  function point(e) {
    const r = canvas.getBoundingClientRect();
    return [
      Math.round(((e.clientX - r.left) * canvas.width) / r.width),
      Math.round(((e.clientY - r.top) * canvas.height) / r.height),
    ];
  }
  canvas.onpointerdown = (e) => {
    const [x, y] = point(e);
    const [l, t, w, h] = current().box,
      resize = Math.abs(x - l - w) < 24 && Math.abs(y - t - h) < 24;
    const hit = resize
      ? selected
      : list().findLastIndex(
          ({ box: [l, t, w, h] }) =>
            x >= l && x <= l + w && y >= t && y <= t + h,
        );
    if (hit < 0) return;
    selected = hit;
    refreshTools();
    canvas.focus();
    if (!current().locked) {
      canvas.setPointerCapture(e.pointerId);
      drag = { x, y, resize };
    }
  };
  canvas.onpointermove = (e) => {
    if (!drag) return;
    const [x, y] = point(e),
      grid = $("#snap").checked ? 8 : 1;
    const offset = drag.resize ? 2 : 0;
    const [a, b] = current().box.slice(offset);
    const snap = (delta, origin) =>
      Math.abs(delta) < grid / 2
        ? 0
        : Math.round((origin + delta) / grid) * grid - origin;
    const dx = snap(x - drag.x, a),
      dy = snap(y - drag.y, b);
    if (!dx && !dy) return;
    if (!drag.changed) remember();
    drag.changed = true;
    move(dx, dy, drag.resize);
    drag.x += dx;
    drag.y += dy;
    draw();
  };
  canvas.onpointerup = canvas.onpointercancel = () => {
    if (drag?.changed) queue();
    drag = null;
    refreshTools();
  };
  canvas.onkeydown = (e) => {
    const step = {
      ArrowLeft: [-1, 0],
      ArrowRight: [1, 0],
      ArrowUp: [0, -1],
      ArrowDown: [0, 1],
    }[e.key];
    if (step && !current().locked) {
      e.preventDefault();
      remember();
      move(...step, e.shiftKey);
      queue();
      refreshTools();
    }
    if (e.ctrlKey && ["z", "y", "d"].includes(e.key)) {
      e.preventDefault();
      main
        .querySelector(
          "[data-tool=" + { z: "undo", y: "redo", d: "duplicate" }[e.key] + "]",
        )
        .click();
    }
  };
  main.onclick = action(async (e) => {
    const op = e.target.dataset.tool;
    if (!op) {
      if (
        e.target.closest("[data-op=render],[data-op=review]") &&
        (dirty || conflict || saving)
      ) {
        e.stopPropagation();
        say("Save all changes first");
      }
      return;
    }
    if (op === "guides") {
      guides = !guides;
      draw();
      return;
    }
    if (op === "proof") {
      const r = await api("production", {
        op: "proof",
        scene,
        page: pageIndex,
      });
      showPanel(
        '<img alt="Measured page proof" style="max-width:100%" src="data:image/png;base64,' +
          r.png +
          '">',
      );
      return;
    }
    const a = current(),
      arr = list();
    if (op === "save") return save();
    if (op === "minus" || op === "plus") {
      zoom = Math.max(0.25, Math.min(4, zoom + (op === "plus" ? 0.25 : -0.25)));
      return draw();
    }
    if (["compare", "remote", "local", "history"].includes(op)) {
      const rows = (await api(projectPath + "history")).items;
      if (op === "compare")
        return showPanel(
          "<h2>Saved and local</h2><pre>" +
            esc(JSON.stringify([rows[0].scene, scene], null, 2)) +
            "</pre>",
        );
      if (op === "history") {
        notice.innerHTML =
          select(
            "revision",
            "Restore as new revision",
            rows.map((r, i) => [i, r.created + " · " + r.digest.slice(0, 8)]),
          ) + '<button type="button">Restore</button>';
        notice.querySelector("button").onclick = action(async () => {
          const r = rows[notice.querySelector("select").value];
          const response = await api("production", {
            op: "migrate",
            scene: r.scene,
          });
          remember();
          scene = response.scene;
          notice.innerHTML = "";
          queue();
          refreshTools();
        });
        return;
      }
      base = rows[0].id;
      conflict = false;
      notice.innerHTML = "";
      if (op === "remote") {
        sessionStorage.removeItem(key);
        location.reload();
        return;
      }
      return queue();
    }
    if (["layout", "template", "apply"].includes(op)) {
      const field = (k) => $("#adapt [name=" + k + "]").value;
      if (op === "apply") {
        const r = work.template.find((r) => r.id === field("saved"));
        if (!r) throw Error("Choose a template first");
        remember();
        scene = (
          await api("production", { op: "migrate", scene: r.data.scene })
        ).scene;
      } else {
        const r = await api("production", {
          op,
          scene,
          policy,
          template: field("template"),
          size: presets.sizes[$("#adapt [name=size]").selectedIndex],
          style: field("style"),
          theme: field("theme"),
          font: field("font"),
          title: field("title"),
          claim: field("claim"),
        });
        if (op === "template") {
          const saved = (await api("production")).template.find(
            (a) => a.id === r.id,
          );
          work.template.push(saved);
          const picker = $("#adapt [name=saved]");
          picker.add(new Option(saved.data.title, r.id));
          picker.value = r.id;
          say("Template saved");
          return;
        }
        remember();
        scene = r.scene;
        $("#warnings").textContent = r.warnings.join(" · ") || "Fits safe area";
      }
    } else if (op === "undo" || op === "redo") {
      const from = op === "undo" ? past : future;
      if (!from.length) return;
      (op === "undo" ? future : past).push(clone(scene));
      scene = from.pop();
    } else {
      if (a.locked && !["lock", "page", "add", "path"].includes(op))
        throw Error("Unlock the layer first");
      remember();
      if (op === "deletePage") {
        if (scene.pages.length === 1) throw Error("Keep at least one page");
        scene.pages.splice(pageIndex, 1);
      }
      if (op === "highlight") {
        const field = props.querySelector("[name=content]"),
          color = props.querySelector("[name=accent]").value;
        if (field.selectionStart === field.selectionEnd)
          throw Error("Select text first");
        const colors = (
          a.runs || [{ text: a.text, color: a.style.color }]
        ).flatMap((r) => Array(r.text.length).fill(r.color));
        colors.fill(color, field.selectionStart, field.selectionEnd);
        a.runs = [];
        for (let i = 0; i < a.text.length; i++) {
          if (a.runs.at(-1)?.color !== colors[i])
            a.runs.push({ color: colors[i], text: "" });
          a.runs.at(-1).text += a.text[i];
        }
        a.override = true;
      }
      if (op === "lock") {
        if (a.locked && a.role === "footer" && scene.provenance.policy)
          throw Error("Contact details are protected");
        a.locked = !a.locked;
      }
      if (op === "left") move(Math.round(page().width * 0.06) - a.box[0], 0);
      if (op === "right")
        move(Math.round(page().width * 0.94) - a.box[0] - a.box[2], 0);
      if (op === "vertical")
        move(0, Math.round((page().height - a.box[3]) / 2) - a.box[1]);
      if (op === "reset") a.override = false;
      if (op === "duplicate") {
        const b = clone(a);
        b.id = crypto.randomUUID();
        b.group = "";
        arr.push(b);
        selected = arr.length - 1;
        move(16, 16);
      }
      if (op === "page") {
        if (scene.pages.length >= 24) throw Error("Page limit reached");
        const pg = clone(page());
        pg.id = crypto.randomUUID();
        pg.layers.forEach((b) => (b.id = crypto.randomUUID()));
        scene.pages.push(pg);
        pageIndex = scene.pages.length - 1;
      }
      if (op === "group") {
        const next = arr[selected + 1];
        if (!next || next.locked)
          throw Error("Choose two adjacent unlocked layers");
        a.group = next.group = crypto.randomUUID();
      }
      if (op === "ungroup") {
        const id = a.group;
        arr.forEach((b) => {
          if (b.group === id) b.group = "";
        });
      }
      if (op === "align")
        move(Math.round((page().width - a.box[2]) / 2) - a.box[0], 0);
      if (op === "remove" && arr.length > 1) arr.splice(selected, 1);
      if (op === "up" || op === "down") {
        const n = Math.min(
          arr.length - 1,
          Math.max(0, selected + (op === "up" ? 1 : -1)),
        );
        arr.splice(selected, 1);
        arr.splice(n, 0, a);
        selected = n;
      }
      if (op === "add" || op === "path") {
        arr.push({
          id: crypto.randomUUID(),
          role: "custom",
          type: op === "add" ? "text" : "path",
          box: [80, 80, 400, 150],
          style: { color: "#ffffff", size: 40, font: "Studio" },
          locked: false,
          group: "",
          rotation: 0,
          clip: true,
          constraints: {},
          ...(op === "add"
            ? { text: "Your text" }
            : {
                points: [
                  [0, 1],
                  [0.5, 0],
                  [1, 1],
                ],
              }),
        });
        selected = arr.length - 1;
      }
    }
    queue();
    refreshTools();
  });
  refreshTools();
}
