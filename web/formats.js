// Each family keeps an editable source separate from generated proofs.
function graphTemplate(template = "process") {
  const chart = template === "chart";
  const labels = {
    process: ["Review", "Approved", "Rejected"],
    architecture: ["Client", "API", "Storage"],
    comparison: ["Before", "After"],
    chart: ["Jan", "Feb", "Mar"],
  }[template];
  const nodes = labels.map((label, i) => ({
    id: "n" + i,
    label,
    x: 50 + i * 335,
    y: 190,
    value: 10 + i * 5,
  }));
  const edges =
    chart || template === "comparison"
      ? []
      : [
          {
            from: "n0",
            to: "n1",
            out: "right",
            in: "left",
            label: template === "process" ? "Yes" : "Send",
          },
          { from: "n1", to: "n2", out: "right", in: "left", label: "Store" },
        ];
  if (template === "process") {
    Object.assign(nodes[2], { x: 50, y: 440 });
    Object.assign(edges[1], {
      from: "n0",
      out: "bottom",
      in: "top",
      label: "No",
    });
  }
  return {
    template,
    nodes,
    edges,
    legend: template === "chart" ? "Hours per month" : template,
    units: "Hours",
    axis: "Month",
    illustrative: true,
    claim: "",
    version: 1,
  };
}
function formatTemplate(kind, option) {
  const x = {
    title: "Untitled " + kind,
    kind,
    width: 1080,
    height: 1350,
    share: false,
    tier: "routine",
    include: [],
  };
  const page = {
    heading: "How approvals work",
    items: ["Collect evidence", "Request review"],
    table: [
      ["Stage", "Owner", "Due"],
      ["Review", "Editor", "Today"],
    ],
    notes: "Explain each stage",
    asset: "",
    caption: "Source image",
    citation: "",
  };
  switch (kind) {
    case "art":
      return {
        ...x,
        provider: "fixture",
        subject: "City",
        style: "Documentary",
        composition: "Wide",
        lighting: "Daylight",
        space: 30,
        exclusions: "Text and logos",
        reference: "",
        permission: false,
        crop: [],
        mask: [],
        protect: [],
        acceptLowDetail: false,
      };
    case "scene":
      return {
        ...x,
        alpha: false,
        acceptLowDetail: false,
        quality: 90,
        compression: 6,
        page: 0,
      };
    case "carousel":
      return {
        ...x,
        background: "",
        tiles: [],
        seams: false,
        page: 0,
        slides: Array.from({ length: 9 }, (_, i) => ({
          text: "Step " + (i + 1),
          theme: "#132336",
          logo: "",
          footer: "Field notes / " + (i + 1),
          hint: "Next >",
        })),
      };
    case "diagram":
      return { ...x, height: 720, ...graphTemplate(option) };
    case "video":
      return {
        ...x,
        width: 640,
        height: 360,
        fps: 12,
        mp4: "libx264",
        webm: "libvpx-vp9",
        presenter: {
          kind: "fictional",
          adapter: "fixture",
          name: "Ayo",
          appearance: "Black African AI presenter",
          asset: "",
        },
        voice: "silent",
        tracks: {
          narration: true,
          bed: true,
          overlays: true,
          broll: true,
          captions: true,
        },
        language: "Neutral English",
        disclose: true,
        flagship: false,
        logo: "",
        reveal: false,
        outro: "Find out more",
        campaign: "",
        gain: 1,
        duck: true,
        audioPermission: "",
        shots: ["presenter", "diagram", "b-roll"].map((kind, i) => ({
          kind,
          script: ["Plan the work", "Check the data", "Review the results"][i],
          caption: ["Plan the work", "Check the data", "Review the results"][i],
          seconds: 3,
          trim: 0,
          trimEnd: 0,
          muted: false,
          transition: "fade",
          ease: "smooth",
          zoom: [1, 1.08],
          asset: "",
          ...(i === 1 ? { diagram: graphTemplate("chart") } : {}),
        })),
      };
    case "document":
    case "deck":
      return {
        ...x,
        width: kind === "deck" ? 1280 : 816,
        height: kind === "deck" ? 720 : 1056,
        theme: "#10334b",
        header: "Field notes",
        footer: "Draft",
        page: 0,
        pages: Array.from({ length: kind === "deck" ? 6 : 3 }, (_, i) =>
          i === 1
            ? { ...structuredClone(page), diagram: graphTemplate("chart") }
            : structuredClone(page),
        ),
      };
    default:
      return {
        ...x,
        tracking: "",
        theme: "#126068",
        ...(kind === "ads"
          ? {
              sizes: [
                [300, 250],
                [1080, 1080],
              ],
            }
          : {}),
        ...(kind === "email"
          ? { consent: false, unsubscribe: "https://example.org/unsubscribe" }
          : {}),
        blocks: [
          {
            heading: "Start here",
            body: "Explore the guide.",
            cta: "Read the guide",
            url: "https://example.org",
            asset: "",
            alt: "",
          },
        ],
      };
  }
}
async function formats(main) {
  main.innerHTML = "<h1>Formats</h1>Loading drafts…";
  let data = await api("formats"),
    source,
    row,
    paths = [],
    operations = [],
    urls = [],
    target;
  const post = (body) => api("formats", body);
  const buttons = (text, fn, primary = false) =>
    '<button type="button" class="' +
    (primary ? "primary" : "") +
    '" data-act="' +
    (operations.push(fn) - 1) +
    '">' +
    esc(text) +
    "</button>";
  const encodeFile = (file) =>
    new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result.split(",")[1]);
      reader.onerror = reject;
      reader.readAsDataURL(file);
    });
  const current = () => ({ id: row?.id, base: row?.version });
  function field(obj, k, path) {
    const value = obj[k],
      name = String(k),
      p = [...path, k],
      label = esc(
        {
          space: "Headline zone (%)",
          page: "Page index (starts at 0)",
          share: "Cleared for archive transfer",
          permission: "Reference use permitted",
          include: "Include drafts [{id, version}]",
          protect: "Protected rectangles [left, top, right, bottom]",
          mask: "Edit rectangles",
          crop: "Crop [left, top, right, bottom]",
          consent: "Outreach consent confirmed",
        }[name] || name,
      );
    const idx = paths.push({ obj, k, p }) - 1,
      attr = ' data-field="' + idx + '"';
    if (["audio", "kind", "template"].includes(k) && path.length === 0)
      return "";
    if (value && typeof value === "object") {
      if (
        [
          "mask",
          "crop",
          "protect",
          "include",
          "sizes",
          "table",
          "zoom",
          "keyframes",
          "tiles",
          "box",
          "points",
          "constraints",
          "provenance",
        ].includes(k)
      )
        return (
          "<label>" +
          label +
          "<textarea" +
          attr +
          ">" +
          esc(JSON.stringify(value)) +
          "</textarea></label>"
        );
      const array = Array.isArray(value);
      return (
        '<details class="entry" ' +
        (path.length === 0 || k === 0 ? "open" : "") +
        "><summary>" +
        label +
        (array ? " (" + value.length + ")" : "") +
        "</summary>" +
        Object.keys(value)
          .map((key) => {
            const i = array ? Number(key) : key;
            const controls = array
              ? buttons("↑", () => {
                  if (i) {
                    [value[i], value[i - 1]] = [value[i - 1], value[i]];
                    paint();
                  }
                }) +
                buttons("↓", () => {
                  if (i + 1 < value.length) {
                    [value[i], value[i + 1]] = [value[i + 1], value[i]];
                    paint();
                  }
                }) +
                buttons(k === "shots" ? "Split" : "Insert copy", () => {
                  const copy = structuredClone(value[i]);
                  if (k === "shots") {
                    if (source.subtitles)
                      throw Error("Reset timed captions before splitting");
                    if (copy.seconds - copy.trim - (copy.trimEnd || 0) < 2)
                      throw Error("Extend shot");
                    const n = Math.floor(
                      (copy.seconds - copy.trim - (copy.trimEnd || 0)) / 2,
                    );
                    value[i].trimEnd = (copy.trimEnd || 0) + n;
                    copy.trim = copy.seconds - (copy.trimEnd || 0) - n;
                    copy.muted = true;
                  }
                  if (copy?.id) copy.id = crypto.randomUUID();
                  if (k === "slides" && source.tiles?.length)
                    source.tiles.splice(i + 1, 0, source.tiles[i]);
                  value.splice(i + 1, 0, copy);
                  paint();
                }) +
                buttons("Remove", () => {
                  if (value.length > 1 || k === "edges") {
                    value.splice(i, 1);
                    if (k === "slides") {
                      if (source.tiles?.length) source.tiles.splice(i, 1);
                      source.page = Math.min(source.page, value.length - 1);
                    }
                  }
                  paint();
                })
              : "";
            return "<div>" + field(value, i, p) + controls + "</div>";
          })
          .join("") +
        "</details>"
      );
    }
    let choices = {
      provider: data.localImages ? ["fixture", "local"] : ["fixture"],
      tier: ["routine", "commercial", "flagship"],
      kind:
        path[0] === "presenter"
          ? ["fictional", "real"]
          : path[0] === "shots"
            ? ["presenter", "diagram", "b-roll"]
            : undefined,
      mp4: ["libx264", "mpeg4"],
      webm: ["libvpx-vp9", "libvpx"],
      voice: ["silent", "system", ...(data.localVoice ? ["local"] : [])],
      adapter: data.localPresenter ? ["fixture", "local"] : ["fixture"],
      transition: ["cut", "fade"],
      ease: ["smooth", "linear"],
      audioPermission: ["", "original", "authorized"],
      out: ["left", "right", "top", "bottom"],
      in: ["left", "right", "top", "bottom"],
    }[k];
    const asset =
      ["logo", "reference", "asset"].includes(k) ||
      (k === "background" && source.kind === "carousel");
    if (asset)
      choices = [
        "",
        ...state.assets
          .filter((a) => a.availability === "ready")
          .map((a) => a.id),
      ];
    if (choices)
      return (
        "<label>" +
        label +
        "<select" +
        attr +
        ">" +
        choices
          .map(
            (v) =>
              '<option value="' +
              esc(v) +
              '" ' +
              (v === value ? "selected" : "") +
              ">" +
              esc(
                asset
                  ? state.assets.find((a) => a.id === v)?.name || "None"
                  : v,
              ) +
              "</option>",
          )
          .join("") +
        "</select></label>"
      );
    return (
      "<label>" +
      label +
      "<input" +
      attr +
      ' step="any" type="' +
      (typeof value === "boolean"
        ? "checkbox"
        : typeof value === "number"
          ? "number"
          : "text") +
      '" ' +
      (value === true ? "checked" : "") +
      ' value="' +
      esc(value) +
      '"></label>'
    );
  }
  async function reload(id) {
    data = await api("formats");
    row = data.drafts.find((r) => r.id === id);
    source = row ? structuredClone(row.data.source) : null;
    target = null;
    paint();
  }
  async function save() {
    const result = await post({ op: "save", ...current(), source, target });
    await reload(result.id);
    say("Draft saved");
  }
  async function queue(fmt) {
    if (JSON.stringify(source) !== JSON.stringify(row.data.source))
      throw Error("Save edits before rendering");
    await post({ op: "queue", ...current(), fmt });
    await reload(row.id);
  }
  function inspect(path) {
    const i = paths.findIndex(
      (x) => JSON.stringify(x.p) === JSON.stringify(path),
    );
    const el = main.querySelector('[data-field="' + i + '"]');
    if (!el) return;
    for (let p = el.parentElement; p; p = p.parentElement)
      if (p.tagName === "DETAILS") p.open = true;
    el.focus();
    target = path;
    say("Only this field will be retried");
  }

  function paint() {
    operations = [];
    paths = [];
    urls.forEach(URL.revokeObjectURL);
    urls = [];
    const options = Object.keys(data.formats);
    main.innerHTML =
      "<h1>Formats</h1><p>Draft studio · local previews only. Sending and release are disabled.</p>" +
      (can("edit")
        ? select(
            "sourceProject",
            "Scene project",
            state.projects
              .filter((p) => p.head && p.scene)
              .map((p) => [p.id, p.name]),
          ) +
          '<div class="formatbar">' +
          options
            .map((kind) =>
              buttons("+ " + kind, async () => {
                const x = formatTemplate(kind);
                if (kind === "scene") {
                  const scene = state.projects.find(
                    (p) => p.id === $('[name="sourceProject"]').value,
                  )?.scene;
                  if (!scene) throw Error("Save a project first");
                  const r = await api("production", { op: "migrate", scene });
                  x.scene = r.scene || r;
                  x.width = x.scene.pages[0].width;
                  x.height = x.scene.pages[0].height;
                }
                row = null;
                target = null;
                source = x;
                paint();
              }),
            )
            .join("") +
          "</div>"
        : "") +
      '<div class="formatgrid"><section><h2>Drafts</h2>' +
      (data.drafts
        .map((r) =>
          buttons(r.data.source.title + " · v" + r.version, () => reload(r.id)),
        )
        .join(" ") || "No saved drafts.") +
      (can("policy")
        ? '<label>Project archive<input type="file" accept=".zip" id="restoreDraft"></label>' +
          buttons("Import archive", async () => {
            const file = $("#restoreDraft").files[0];
            if (!file) throw Error("Select a ZIP");
            const result = await post({
              op: "import",
              archive: await encodeFile(file),
            });
            await reload(result.imported[0]?.id);
            say("Missing licences: " + (result.missing.join(", ") || "none"));
          })
        : "") +
      '</section><section class="panel" id="source"></section><section id="inspector"></section></div><section id="proofs"></section><div id="compare"></div>';
    if (!source) {
      $("#source").textContent = "Choose a format or reopen a draft.";
      return;
    }
    const k = source.kind;
    const extra =
      k === "diagram"
        ? ["process", "architecture", "comparison", "chart"]
            .map((t) =>
              buttons(t, () => {
                Object.assign(source, graphTemplate(t));
                paint();
              }),
            )
            .join("") +
          buttons("Suggest layout", () => {
            source.nodes.forEach((n, i) =>
              Object.assign(n, {
                x: 40 + (i % 3) * 340,
                y: 140 + Math.floor(i / 3) * 130,
              }),
            );
            paint();
          })
        : k === "video"
          ? '<label>Campaign WAV<input type="file" id="track" accept=".wav"></label>' +
            buttons("Attach audio", async () => {
              source.audio = await encodeFile($("#track").files[0]);
              say("Audio attached");
            })
          : "";
    const tools = [];
    if (["scene", "art", "carousel", "diagram", "video"].includes(k)) {
      for (const [name, w, h] of [
        ["Portrait", 1080, 1350],
        ["Square", 1080, 1080],
        ["Landscape", 1280, 720],
        ["Vertical", 720, 1280],
      ])
        tools.push(
          buttons(name, () => {
            Object.assign(source, { width: w, height: h });
            paint();
          }),
        );
    }
    if (k === "carousel") {
      tools.push(
        buttons("Use individual background tiles", () => {
          source.background = "";
          source.tiles = source.slides.map((_, i) => source.tiles?.[i] || "");
          paint();
        }),
      );
      if (source.tiles?.length) {
        tools.push(
          buttons("Use global strip", () => {
            source.tiles = [];
            paint();
          }),
        );
        source.tiles.forEach((value, i) =>
          tools.push(
            select(
              "tile" + i,
              "Background " + (i + 1),
              [
                ["", "Choose tile"],
                ...state.assets
                  .filter((a) => a.availability === "ready")
                  .map((a) => [a.id, a.name]),
              ],
              value,
            ),
          ),
        );
      }
      tools.push(
        '<div class="stripNav" aria-label="Select proof page">' +
          source.slides
            .map((r, i) =>
              buttons(
                (source.page === i ? "Selected " : "") +
                  (i + 1) +
                  " · " +
                  r.text,
                () => {
                  source.page = i;
                  paint();
                },
              ),
            )
            .join("") +
          "</div>",
      );
    }
    if (k === "diagram") {
      tools.push(
        "<p>" +
          esc(
            source.nodes
              .map(
                (n) =>
                  n.label +
                  (source.template === "chart"
                    ? " " + n.value + " " + source.units
                    : ""),
              )
              .join(", "),
          ) +
          "</p>",
      );
      if (source.template !== "chart")
        tools.push(
          buttons("Connect first two nodes", () => {
            if (source.nodes.length < 2) throw Error("Add a second node");
            source.edges.push({
              from: source.nodes[0].id,
              to: source.nodes[1].id,
              in: "left",
              out: "right",
              label: "",
            });
            paint();
          }),
        );
    }
    if (k === "video") {
      let start = 0;
      const timed = source.shots.map((shot, i) => {
        const end = start + shot.seconds - shot.trim - (shot.trimEnd || 0);
        const cue = { start, end, text: shot.caption };
        start = end;
        tools.push(
          buttons(
            "Shot " +
              (i + 1) +
              " · " +
              cue.start +
              "–" +
              end +
              " s · " +
              (shot.keyframes ? "Reset keyframes" : "Add keyframes"),
            () => {
              if (shot.keyframes) delete shot.keyframes;
              else
                shot.keyframes = [
                  { at: 0, scale: shot.zoom[0] },
                  { at: 0.5, scale: 1.15 },
                  { at: 1, scale: shot.zoom[1] },
                ];
              paint();
            },
          ),
        );
        return cue;
      });
      tools.push(
        buttons(
          source.subtitles ? "Reset timed captions" : "Edit subtitle timings",
          () => {
            if (source.subtitles) delete source.subtitles;
            else source.subtitles = timed;
            paint();
          },
        ),
      );
    }
    if (["landing", "email", "ads"].includes(k)) {
      const reusable = data.drafts.filter((r) => r.data.source.blocks);
      if (reusable.length)
        tools.push(
          select(
            "reuse",
            "Copy content from",
            reusable.map((r) => [r.id, r.data.source.title]),
          ),
          buttons("Append blocks", () => {
            source.blocks.push(
              ...structuredClone(
                reusable.find((r) => r.id === $('[name="reuse"]').value).data
                  .source.blocks,
              ),
            );
            paint();
          }),
        );
    }
    $("#source").innerHTML =
      "<h2>" +
      esc(k) +
      "</h2>" +
      extra +
      tools.join("") +
      Object.keys(source)
        .map((key) => field(source, key, []))
        .join("") +
      '<details><summary>Advanced source</summary><label>Editable JSON<textarea rows="10" id="rawDraft">' +
      esc(JSON.stringify(source, null, 2)) +
      "</textarea></label>" +
      buttons("Apply JSON", () => {
        const v = JSON.parse($("#rawDraft").value);
        if (v.kind !== k) throw Error("Keep format");
        source = v;
        paint();
      }) +
      "</details>" +
      (can("edit")
        ? buttons("Save draft", save, true) +
          buttons("Clear retry selection", () => {
            target = null;
            say("All fields editable");
          })
        : "");
    if (["art", "diagram", "carousel", "video"].includes(k)) {
      const panel = document.createElement("section");
      panel.className = "panel draftCanvas";
      main.querySelector(".formatgrid").before(panel);
      const focusField = (obj, key) => {
        const index = paths.findIndex(
          (entry) => entry.obj === obj && entry.k === key,
        );
        const el = main.querySelector('[data-field="' + index + '"]');
        if (!el) return;
        for (let p = el.parentElement; p; p = p.parentElement)
          if (p.tagName === "DETAILS") p.open = true;
        el.focus();
      };
      if (k === "art") {
        panel.innerHTML =
          select("region", "Draw on the output", [
            ["protect", "Protect"],
            ["mask", "Edit only"],
          ]) +
          '<p>Drag a rectangle or edit its pixel coordinates below.</p><canvas aria-label="Output regions"></canvas>';
        const canvas = panel.querySelector("canvas");
        canvas.width = Math.min(900, Math.max(1, source.width));
        canvas.height = Math.min(
          720,
          Math.max(
            1,
            Math.round((canvas.width * source.height) / source.width),
          ),
        );
        const ctx = canvas.getContext("2d");
        const sx = canvas.width / source.width,
          sy = canvas.height / source.height;
        let start;
        const pos = (e) => {
          const rect = canvas.getBoundingClientRect();
          return [
            Math.round(
              Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width)) *
                source.width,
            ),
            Math.round(
              Math.min(1, Math.max(0, (e.clientY - rect.top) / rect.height)) *
                source.height,
            ),
          ];
        };
        function draw(box) {
          ctx.fillStyle = "#10283d";
          ctx.fillRect(0, 0, canvas.width, canvas.height);
          ctx.fillStyle = "#235761";
          ctx.fillRect(
            0,
            0,
            canvas.width,
            (canvas.height * source.space) / 100,
          );
          ctx.fillStyle = "white";
          ctx.fillText("Headline zone", 10, 16);
          for (const key of ["mask", "protect"]) {
            ctx.strokeStyle = key === "mask" ? "#ffe689" : "#64efda";
            ctx.lineWidth = 3;
            for (const [x, y, r, b] of [
              ...(source[key] || []),
              ...(box && panel.querySelector("select").value === key
                ? [box]
                : []),
            ])
              ctx.strokeRect(x * sx, y * sy, (r - x) * sx, (b - y) * sy);
          }
        }
        draw();
        canvas.onpointerdown = (e) => {
          start = pos(e);
          canvas.setPointerCapture(e.pointerId);
        };
        canvas.onpointermove = (e) => {
          if (start) draw([...start, ...pos(e)]);
        };
        canvas.onpointercancel = () => {
          start = null;
          draw();
        };
        canvas.onpointerup = (e) => {
          if (!start) return;
          const [x, y] = start,
            [r, b] = pos(e);
          start = null;
          if (x === r || y === b) return draw();
          const key = panel.querySelector("select").value;
          (source[key] ??= []).push([
            Math.min(x, r),
            Math.min(y, b),
            Math.max(x, r),
            Math.max(y, b),
          ]);
          paint();
        };
      } else if (k === "diagram" && source.template !== "chart") {
        const stage = document.createElement("div");
        stage.className = "graphStage";
        panel.innerHTML =
          "<p>Focus a node and use the arrow keys to move it. Press Enter to edit.</p>";
        panel.append(stage);
        const map = document.createElementNS(
          "http://www.w3.org/2000/svg",
          "svg",
        );
        map.setAttribute("viewBox", "0 0 1080 720");
        stage.append(map);
        function redraw() {
          map.replaceChildren();
          for (const edge of source.edges) {
            const a = source.nodes.find((n) => n.id === edge.from),
              b = source.nodes.find((n) => n.id === edge.to);
            if (!a || !b) continue;
            const line = document.createElementNS(map.namespaceURI, "line");
            for (const [key, v] of Object.entries({
              x1: a.x + 107,
              y1: a.y + 38,
              x2: b.x + 107,
              y2: b.y + 38,
              stroke: "#126068",
              "stroke-width": 4,
            }))
              line.setAttribute(key, v);
            map.append(line);
          }
        }
        redraw();
        for (const node of source.nodes) {
          const button = document.createElement("button");
          button.textContent = node.label;
          const place = () => {
            button.style.left = node.x / 10.8 + "%";
            button.style.top = node.y / 7.2 + "%";
          };
          place();
          stage.append(button);
          button.onclick = () => focusField(node, "label");
          button.onkeydown = (e) => {
            const shift = {
              ArrowLeft: [-10, 0],
              ArrowRight: [10, 0],
              ArrowUp: [0, -10],
              ArrowDown: [0, 10],
            }[e.key];
            if (!shift) return;
            e.preventDefault();
            e.stopPropagation();
            node.x = Math.max(0, Math.min(866, node.x + shift[0]));
            node.y = Math.max(90, Math.min(644, node.y + shift[1]));
            for (const key of ["x", "y"]) {
              const i = paths.findIndex(
                (entry) => entry.obj === node && entry.k === key,
              );
              main.querySelector('[data-field="' + i + '"]').value = node[key];
            }
            $("#rawDraft").value = JSON.stringify(source, null, 2);
            place();
            redraw();
          };
        }
        const description = document.createElement("p");
        description.textContent = source.edges
          .map((e) => e.from + " → " + e.to + " " + e.label)
          .join(" · ");
        panel.append(description);
      } else if (k === "carousel" || k === "video") {
        panel.classList.add("stripNav");
        for (const [i, item] of (source.slides || source.shots).entries()) {
          const button = document.createElement("button");
          button.textContent = i + 1 + " · " + (item.text || item.caption);
          button.style.flexBasis =
            k === "video"
              ? Math.max(
                  90,
                  (item.seconds - item.trim - (item.trimEnd || 0)) * 55,
                ) + "px"
              : "170px";
          button.onclick = () =>
            focusField(item, k === "video" ? "caption" : "text");
          panel.append(button);
        }
      } else panel.remove();
    }
    if (!row) return;
    const { qa, lineage, attempts, changes } = row.data;
    const reports = data.reports.filter(
      (r) => r.source === row.id && r.version === row.version,
    );
    $("#inspector").innerHTML =
      "<h2>Preflight</h2><p>Deterministic · " +
      esc(qa.deterministic) +
      " " +
      qa.score +
      "/100 · proposed threshold " +
      esc(qa.threshold) +
      "</p><p>Model · " +
      esc(reports[0]?.model.state || qa.model) +
      "</p><p>Human · " +
      esc(
        data.reviews.find(
          (r) => r.data.source === row.id && r.data.version === row.version,
        )?.data.decision || qa.human,
      ) +
      "</p>" +
      qa.issues
        .map((x) =>
          buttons(x.path.join(".") + " · " + x.reason, () => inspect(x.path)),
        )
        .join("") +
      "<p>Selective attempts " +
      attempts +
      "/3</p><details><summary>Changes and lineage</summary><pre>" +
      esc(
        JSON.stringify(
          {
            id: row.id,
            version: row.version,
            changes,
            lineage,
            fidelity: qa.fidelity,
          },
          null,
          2,
        ),
      ) +
      "</pre></details>" +
      data.reviews
        .filter(
          (r) => r.data.source === row.id && r.data.version === row.version,
        )
        .map((r) => "<p>" + esc(r.data.decision + " · " + r.data.note) + "</p>")
        .join("") +
      (can("review")
        ? select("proofReview", "Reviewed artifact", [
            ["", "Source only"],
            ...reports.map((r) => [
              r.job,
              r.format + " · " + r.checksum.slice(0, 12),
            ]),
          ]) +
          '<label>Review note<input id="qaNote"></label>' +
          ["reviewed", "disputed", "revise"]
            .map((decision) =>
              buttons(decision, async () => {
                await post({
                  op: "adjudicate",
                  ...current(),
                  decision,
                  job: $('[name="proofReview"]').value || undefined,
                  note: $("#qaNote").value,
                });
                await reload(row.id);
              }),
            )
            .join("")
        : "") +
      "<h2>Render</h2><p>sRGB · PDF flattened. SVG keeps text and paths. Office fonts can substitute. Charts in Word and PowerPoint include editable data.</p>" +
      (data.private
        ? "Private exports disabled"
        : can("jobs")
          ? [
              ...data.formats[k].split(" "),
              ...(can("policy") ? ["native"] : []),
            ]
              .map((f) => buttons(f.toUpperCase(), () => queue(f)))
              .join("")
          : "Review only") +
      buttons("Refresh proofs", async () => {
        data = await api("formats");
        paint();
      });
    $("#proofs").innerHTML =
      "<h2>Proof history</h2>" +
      (data.jobs
        .filter((j) => j.source === row.id)
        .map((j) => {
          const path =
            "/v1/formats/" + j.id + "?ticket=" + encodeURIComponent(j.ticket);
          const preview = async () => {
            const res = await fetch(path, { headers: { "X-Brand": brand } });
            if (!res.ok) throw Error("Refresh links and check permissions");
            const blob = await res.blob();
            const html = j.fmt === "html",
              video = ["mp4", "webm", "proxy"].includes(j.fmt);
            const el = document.createElement(
              html ? "iframe" : video ? "video" : "img",
            );
            if (html) {
              el.setAttribute("sandbox", "");
              el.title = "Images off preview";
              el.srcdoc =
                '<meta http-equiv="Content-Security-Policy" content="default-src &apos;none&apos;;style-src &apos;unsafe-inline&apos;">' +
                (await blob.text()).replace(
                  / (href|src)=/gi,
                  " data-disabled-$1=",
                );
              el.width = 600;
              el.height = 500;
            } else {
              el.alt = "Proof v" + j.version;
              el.controls = true;
              el.src = URL.createObjectURL(
                blob.slice(
                  0,
                  blob.size,
                  video
                    ? j.fmt === "webm"
                      ? "video/webm"
                      : "video/mp4"
                    : "image/" +
                        ({ swipe: "png", poster: "png", svg: "svg+xml" }[
                          j.fmt
                        ] || j.fmt),
                ),
              );
              urls.push(el.src);
            }
            if (j.fmt === "swipe") {
              const view = document.createElement("div");
              view.tabIndex = 0;
              view.style = "overflow:auto;max-width:480px;flex:none";
              view.setAttribute("aria-label", "Swipe across slide proofs");
              view.append(el);
              $("#compare").append(view);
            } else $("#compare").append(el);
            el.scrollIntoView({ block: "nearest" });
          };
          return (
            '<article class="panel">v' +
            j.version +
            " · " +
            esc(j.fmt + " " + j.state + " " + (j.error || "")) +
            ' <progress max="100" value="' +
            j.progress +
            '"></progress> ' +
            (j.ticket
              ? '<a download href="' +
                esc(path) +
                '">Download</a> ' +
                ([
                  "png",
                  "jpeg",
                  "webp",
                  "svg",
                  "poster",
                  "gif",
                  "mp4",
                  "proxy",
                  "webm",
                  "html",
                  "swipe",
                ].includes(j.fmt)
                  ? buttons("Compare", preview)
                  : "") +
                "<details><summary>Artifact checks and usage</summary><pre>" +
                esc(JSON.stringify(j.report || "Unavailable", null, 2)) +
                "</pre></details><small> SHA-256 " +
                esc(j.checksum) +
                "</small>"
              : ["queued", "running"].includes(j.state)
                ? buttons("Cancel export", async () => {
                    await post({ op: "cancel", id: j.id });
                    await reload(row.id);
                  })
                : buttons("Retry current", () => queue(j.fmt))) +
            "</article>"
          );
        })
        .join("") || "Queue a format above.");
  }
  main.oninput = (e) => {
    if (/^tile\d+$/.test(e.target.name)) {
      source.tiles[Number(e.target.name.slice(4))] = e.target.value;
      $("#rawDraft").value = JSON.stringify(source, null, 2);
      return;
    }
    const path = paths[e.target.dataset.field];
    if (!path) return;
    const { obj, k } = path,
      el = e.target;
    try {
      obj[k] =
        el.type === "checkbox"
          ? el.checked
          : el.type === "number"
            ? Number(el.value)
            : el.tagName === "TEXTAREA"
              ? JSON.parse(el.value)
              : el.value;
      el.setCustomValidity("");
      $("#rawDraft").value = JSON.stringify(source, null, 2);
    } catch {
      el.setCustomValidity("Enter valid JSON");
      el.reportValidity();
    }
  };
  main.onclick = action(async (e) => {
    const b = e.target.closest("[data-act]");
    if (!b) return;
    e.stopPropagation();
    b.disabled = true;
    try {
      if (main.querySelector(":invalid")) throw Error("Correct invalid fields");
      await operations[b.dataset.act]();
    } finally {
      b.disabled = false;
    }
  });
  paint();
}
