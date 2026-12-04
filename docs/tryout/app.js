/* SensorKit tryout: a guided replay of one recorded session on the virtual rig.
 * Every tool call, result, frame and number comes from data.js, which
 * scripts/record_tryout.py writes from a real run through the SensorKit MCP server. */
(() => {
  "use strict";
  const D = window.TRYOUT;
  const $ = (id) => document.getElementById(id);
  const frame = $("frame"), overlay = $("overlay"), ctx = overlay.getContext("2d");
  const log = $("log"), nextBtn = $("next"), sendBtn = $("send"), draft = $("draft"), hint = $("hint"), readout = $("readout");
  const playBtn = $("play"), scrub = $("scrub"), clock = $("clock"), trial = $("trial");
  const badge = $("stage-badge"), stageTitle = $("stage-title");

  const COLORS = { red: "#e5484d", yellow: "#f2c14e", green: "#5ad18a", off: "#2e2c34" };

  // ------------------------------------------------------------ helpers
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const num = (v, d = 1) => {
    if (typeof v !== "number") return String(v);
    const s = v.toFixed(d);
    return /^-0\.?0*$/.test(s) ? s.slice(1) : s; // no "-0.0"
  };
  const el = (tag, cls, html) => { const n = document.createElement(tag); if (cls) n.className = cls; if (html != null) n.innerHTML = html; return n; };
  const shortId = (id) => (id || "").split("-").slice(0, 2).join("-");
  const check = (result, metric) => (result.checks || []).find((c) => c.metric === metric) || {};

  const ICONS = {
    chev: '<svg class="k-chev" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6l6 6-6 6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    wrench: '<svg class="k-kind" viewBox="0 0 24 24" aria-hidden="true"><path d="M14.7 6.3a4 4 0 0 0-5.4 5.2L4 16.8V20h3.2l5.3-5.3a4 4 0 0 0 5.2-5.4l-2.5 2.5-2.5-.5-.5-2.5z" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/></svg>',
    check: '<svg class="k-kind" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.5" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M8.5 12.2l2.3 2.3 4.7-4.9" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    pin: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21s6-5.6 6-11a6 6 0 0 0-12 0c0 5.4 6 11 6 11z" fill="none" stroke="currentColor" stroke-width="1.6"/><circle cx="12" cy="10" r="2" fill="currentColor"/></svg>',
    ghost: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3c-4.4 0-7 3.2-7 7.4V20l2.3-1.6L9.6 20l2.4-1.6 2.4 1.6 2.3-1.6L19 20v-9.6C19 6.2 16.4 3 12 3Z" fill="#7c5cff"/><circle cx="9.6" cy="10.4" r="1.3" fill="#fff"/><circle cx="14.4" cy="10.4" r="1.3" fill="#fff"/></svg>',
  };

  function calls(app) { return D.scenarios[app].calls; }
  function nth(app, tool, n = 0) { return calls(app).filter((c) => c.tool === tool)[n]; }

  // Kiro's reply text (no header: the engine groups consecutive Kiro output under one "Kiro" header).
  function msg(html) { return el("li", "k-text", html); }

  function tagFor(call) {
    const r = call.result;
    if (r.verdict) return `<span class="k-tag ${r.verdict === "PASS" ? "ok" : r.verdict === "FAIL" ? "bad" : "warn"}">${r.verdict}</span>`;
    if (call.tool === "compile_firmware" || call.tool === "upload_firmware") return `<span class="k-tag ok">${esc(r.firmware_hash)}</span>`;
    if (call.tool === "approve_contract") return `<span class="k-tag ok">locked</span>`;
    return "";
  }

  function slim(call) {
    // The full result, minus the copied scene file, which is long and the same every time.
    const r = JSON.parse(JSON.stringify(call.result));
    if (r.contract && r.contract.scene) r.contract.scene = "(scene from sensorkit.app.json)";
    if (r.output === "") delete r.output;
    return { arguments: call.args, result: r };
  }

  function tool(call, running = false) {
    const li = el("li");
    const det = el("details", "k-row");
    det.innerHTML = `<summary>${ICONS.chev}${ICONS.wrench}<span class="k-label">Called MCP tool</span><code>sensorkit / ${esc(call.tool)}</code>${running ? '<span class="k-tag warn">running</span>' : tagFor(call)}</summary><pre>${esc(JSON.stringify(slim(call), null, 2))}</pre>`;
    li.appendChild(det);
    li.finish = () => { const t = det.querySelector(".k-tag"); const html = tagFor(call); if (t) t.outerHTML = html || ""; };
    return li;
  }

  function checksTable(result, title) {
    const rows = (result.checks || []).map((c) => {
      const m = c.measured == null ? "never seen" : typeof c.measured === "boolean" ? String(c.measured) : `${num(c.measured, 2)} ± ${num(c.uncertainty, 2)}`;
      return `<tr><td>${esc(c.metric)}</td><td class="num">${esc(c.requirement)}</td><td class="num">${esc(m)}</td><td><span class="status ${c.status}">${c.status}</span></td></tr>`;
    }).join("");
    return `<h2>${esc(title)} <span>· run ${esc(result.run_id)} · firmware ${esc(result.firmware_hash)}</span></h2>
      <table class="checks"><thead><tr><th>Metric</th><th>Required</th><th>Camera measured</th><th>Verdict</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  function diff(before, after) {
    const a = before.split(/\r?\n/), b = after.split(/\r?\n/);
    let lines = "";
    for (let i = 0; i < Math.max(a.length, b.length); i++) {
      if (a[i] === b[i]) { if (/#define/.test(a[i] || "")) lines += `<div class="l ctx">  ${esc(a[i])}</div>`; continue; }
      if (a[i] != null) lines += `<div class="l del">- ${esc(a[i])}</div>`;
      if (b[i] != null) lines += `<div class="l add">+ ${esc(b[i])}</div>`;
    }
    const li = el("li");
    li.innerHTML = `<details class="k-row" open><summary>${ICONS.chev}${ICONS.check}<span class="k-label">Accepted edits to</span><code>app_config.h</code></summary><div class="k-diff">${lines}</div></details>`;
    return li;
  }

  // ------------------------------------------------------------ stage player
  const player = { clip: null, i: 0, playing: false, raf: 0, start: 0, onEnd: null, draw: null, images: [] };

  function setBadge(text, kind) { badge.textContent = text; badge.className = "badge" + (kind ? " " + kind : ""); }

  function showFrame(i) {
    const c = player.clip;
    if (!c) return;
    player.i = Math.max(0, Math.min(i, c.frames.length - 1));
    frame.src = c.frames[player.i].src;
    scrub.value = player.i;
    clock.textContent = `${num(c.frames[player.i].t, 1)} s`;
    if (player.draw) player.draw(player.i);
  }

  function loadClip(clip, label, draw) {
    stopPlay();
    player.clip = clip;
    player.draw = draw;
    player.images = clip.frames.map((f) => { const im = new Image(); im.src = f.src; return im; });
    scrub.max = clip.frames.length - 1;
    scrub.disabled = false; playBtn.disabled = false;
    trial.hidden = !label; trial.textContent = label || "";
    showFrame(0);
  }

  function play(onEnd) {
    const c = player.clip;
    if (!c) return;
    if (player.i >= c.frames.length - 1) showFrame(0);
    player.playing = true; player.onEnd = onEnd || player.onEnd;
    setPlayIcon(true);
    const t0 = c.frames[player.i].t, wall = performance.now();
    const tick = (now) => {
      const t = t0 + (now - wall) / 1000;
      let i = player.i;
      while (i < c.frames.length - 1 && c.frames[i + 1].t <= t) i++;
      if (i !== player.i) showFrame(i);
      if (i >= c.frames.length - 1) { stopPlay(); const cb = player.onEnd; player.onEnd = null; if (cb) cb(); return; }
      player.raf = requestAnimationFrame(tick);
    };
    player.raf = requestAnimationFrame(tick);
  }

  function stopPlay() { player.playing = false; cancelAnimationFrame(player.raf); setPlayIcon(false); }
  function setPlayIcon(on) {
    $("play-icon").setAttribute("d", on ? "M7 5h4v14H7zM13 5h4v14h-4z" : "M8 5v14l11-7z");
    playBtn.setAttribute("aria-label", on ? "Pause" : "Play");
  }
  function finishClip() {
    if (!player.clip) return;
    stopPlay(); showFrame(player.clip.frames.length - 1);
    const cb = player.onEnd; player.onEnd = null; if (cb) cb();
  }

  playBtn.addEventListener("click", () => (player.playing ? stopPlay() : play()));
  scrub.addEventListener("input", () => { stopPlay(); showFrame(+scrub.value); });

  // ------------------------------------------------------------ car drawing
  function runStartIndex(frames, test) { const k = frames.findIndex((f, i) => i > 0 && test(f, frames[0])); return k < 0 ? 0 : k; }

  function carDraw(clip, result, absolute = false) {
    const f = clip.frames;
    // Filming starts before SensorKit puts the car back on the start line, so a clip can open
    // on the previous run's end position and then jump. Measure from the pose after that jump.
    let j0 = 0;
    if (!absolute) {
      for (let j = 1; j < f.length; j++) {
        const a = f[j - 1].cm, b = f[j].cm;
        if (a && b && Math.hypot(a[0] - b[0], a[1] - b[1]) > 15) j0 = j;
        if (a && b && j0 === 0 && Math.hypot(b[0] - f[0].cm[0], b[1] - f[0].cm[1]) > 0.8) break; // motion began, no reset
      }
    }
    const tail = f.slice(j0);
    const k0 = j0 + runStartIndex(tail, (a, b) => a.cm && b.cm && Math.hypot(a.cm[0] - b.cm[0], a.cm[1] - b.cm[1]) > 0.8);
    const tStart = f[k0].t;
    const start = f[j0].cm;
    const events = (result && result.intent_vs_observed) || [];
    return (i) => {
      ctx.clearRect(0, 0, 640, 360);
      ctx.lineWidth = 3; ctx.lineJoin = "round"; ctx.strokeStyle = "#ff7ac6";
      ctx.beginPath();
      let prev = null;
      for (let j = j0; j <= i; j++) {
        const p = f[j].xy; if (!p) continue;
        if (!prev || Math.hypot(p[0] - prev[0], p[1] - prev[1]) > 40) ctx.moveTo(p[0], p[1]); else ctx.lineTo(p[0], p[1]);
        prev = p;
      }
      ctx.stroke();
      if (prev) { ctx.fillStyle = "#ff7ac6"; ctx.beginPath(); ctx.arc(prev[0], prev[1], 4, 0, Math.PI * 2); ctx.fill(); }
      const now = f[i].cm;
      if (absolute && now && $("live")) {
        // The rig puts the car back on the start line between the two calibration drives.
        const pwms = ((result && result.drives) || []).map((d) => `PWM ${d.pwm}`).join(", then ");
        $("live").innerHTML = `<tr><td>Car position</td><td class="num">x ${num(now[0], 1)} cm · y ${num(now[1], 1)} cm · heading ${num(now[2], 1)}°</td></tr><tr><td>Drives</td><td class="num">${esc(pwms)}, both wheels at the same power</td></tr>`;
        return;
      }
      if (!start || !now || !result) return;
      const th = start[2] * Math.PI / 180, dx = now[0] - start[0], dy = now[1] - start[1];
      const fwd = dx * Math.cos(th) + dy * Math.sin(th), side = -dx * Math.sin(th) + dy * Math.cos(th);
      const tRun = f[i].t - tStart;
      const said = events.filter((e) => tRun >= e.t_s && i >= k0).map((e) => `<span class="mono">${esc(e.firmware_event)}</span> at ${num(e.t_s, 1)} s`).join(", ");
      const live = $("live");
      if (live) live.innerHTML = `<tr><td>Camera now</td><td class="num">${num(fwd, 1)} cm forward · ${num(Math.abs(side), 1)} cm ${side < 0 ? "right" : "left"} · heading ${num(now[2] - start[2], 1)}°</td></tr><tr><td>Firmware log</td><td class="num">${said || "—"}</td></tr>`;
    };
  }

  function liveTable(title) {
    readout.innerHTML = `<h2>${esc(title)} <span>· live</span></h2><table class="checks"><tbody id="live"></tbody></table>`;
  }

  // ------------------------------------------------------------ light timeline
  function lightDraw(clip, result) {
    const f = clip.frames;
    const k0 = runStartIndex(f, (a, b) => String(a.lit) !== String(b.lit));
    const tStart = f[k0].t, span = 13;
    const pct = (t) => `${Math.max(0, Math.min(100, (t / span) * 100))}%`;
    const firmware = (result.intent_vs_observed || []).map((r) => ({ a: r.from_s, b: r.to_s, lit: [r.firmware_event.toLowerCase()] }));
    const segHtml = (segs) => segs.map((s) => {
      const parts = s.lit.length ? s.lit.map((n) => `<i style="background:${COLORS[n] || COLORS.off}"></i>`).join("") : `<i style="background:${COLORS.off}"></i>`;
      return `<span class="seg" style="left:${pct(s.a)};width:calc(${pct(s.b)} - ${pct(s.a)})">${parts}</span>`;
    }).join("");
    readout.innerHTML = `<div class="timeline">
        <span class="label">Firmware says</span><div class="track">${segHtml(firmware)}<span class="cursor" id="cur1"></span></div>
        <span class="label">Camera saw</span><div class="track" id="seen"></div>
        <div class="axis"><span>0 s</span><span>4 s</span><span>8 s</span><span>12 s</span></div>
      </div><div id="after-checks"></div>`;
    return (i) => {
      ctx.clearRect(0, 0, 640, 360);
      const segs = [];
      for (let j = k0; j <= i; j++) {
        const t = f[j].t - tStart;
        if (t > span) break;
        const last = segs[segs.length - 1];
        if (last && String(last.lit) === String(f[j].lit)) last.b = t; else { if (last) last.b = t; segs.push({ a: t, b: t, lit: f[j].lit || [] }); }
      }
      $("seen").innerHTML = segHtml(segs) + `<span class="cursor" style="left:${pct(f[i].t - tStart)}"></span>`;
      $("cur1").style.left = pct(f[i].t - tStart);
    };
  }

  // ------------------------------------------------------------ scenarios
  function carSteps() {
    const app = "phantom-getaway";
    const status = nth(app, "rig_status");
    const drafts = [nth(app, "create_contract_from_template", 0), nth(app, "create_contract_from_template", 1)];
    const approvals = [nth(app, "approve_contract", 0), nth(app, "approve_contract", 1)];
    const builds = [nth(app, "compile_firmware", 0), nth(app, "compile_firmware", 1)];
    const uploads = [nth(app, "upload_firmware", 0), nth(app, "upload_firmware", 1)];
    const runs = calls(app).filter((c) => c.tool === "run_physical_test");
    const [t1, t2, t3] = runs;
    const cal = nth(app, "calibrate_component");
    const s = D.scenarios[app];
    const pose = (status.result.camera || {}).object_pose || {};
    const arrived = (t1.result.intent_vs_observed || []).find((e) => e.firmware_event === "ARRIVED") || {};
    const seen = arrived.camera_saw || {};
    const lat = check(t1.result, "lateral_cm").measured;
    const side = lat < 0 ? "right" : "left";
    const weak = lat < 0 ? "right" : "left";
    const sc = cal.result.suggested_config;
    const drives = cal.result.drives || [];

    return [
      { hint: "Send the request to Kiro.", user: "Use SensorKit to make Phantom Getaway drive 100 cm into the garage.", pill: true,
        nodes: () => [],
        stage: () => { loadClip(t1.clip, null, carDraw(t1.clip, null)); stageTitle.textContent = "Virtual rig camera · Phantom Getaway"; setBadge("Live", "live"); readout.innerHTML = ""; } },
      { hint: "Kiro checks the bench before anything moves.",
        nodes: () => [msg("<p>I'll check the bench first: the board, the camera and every marker.</p>"), tool(status),
          msg(`<p>The board is reachable and the camera sees markers ${esc(((status.result.camera || {}).markers_seen || []).join(", "))}. The car is at (${num(pose.x_cm)}, ${num(pose.y_cm)}) cm, facing ${num(pose.heading_deg)}°.</p>`)] },
      { hint: "Kiro drafts the tests and waits for you.",
        nodes: () => {
          const card = el("li", "k-card");
          const rows = drafts.map((d) => d.result.contract.requirements.map((r) => `<tr><td>${esc(d.result.contract.id)}</td><td>${esc(r.metric)}</td><td class="mono">${"expected" in r ? `${r.expected} ± ${r.tolerance}` : "max" in r ? `≤ ${r.max}` : `= ${r.equals}`}</td></tr>`).join("")).join("");
          card.innerHTML = `<h3>Draft tests: what the car must physically do</h3><table>${rows}</table>`;
          return [msg("<p>I drafted two tests from the templates. The second distance proves a fix is not tuned to one number.</p>"), ...drafts.map((d) => tool(d)), card,
            msg("<p>Please review them. I won't lock anything until you approve these exact numbers.</p>")];
        } },
      { hint: "Only you can lock the tests. Send your approval.", user: "Approved. Lock both tests.",
        nodes: () => [...approvals.map((a) => tool(a)), msg("<p>Both tests are locked with SHA-256. From now on I can't change these numbers, and SensorKit refuses to run a test whose file was edited.</p>")] },
      { hint: "Kiro builds and flashes the first-draft firmware.",
        nodes: () => [tool(builds[0]), tool(uploads[0]), msg(`<p>The board now runs firmware <span class="mono">${esc(uploads[0].result.firmware_hash)}</span>. Running the locked test: the car will drive forward.</p>`)] },
      { hint: "Watch the camera. The firmware will report that it arrived.", clip: t1, label: "TRIAL 1",
        nodes: () => [], run: t1 },
      { hint: "Kiro reads the evidence instead of guessing.",
        nodes: () => [msg(`<p><strong>FAIL.</strong> The firmware logged <span class="mono">ARRIVED</span> at ${num(arrived.t_s)} s, but the camera saw the car only ${num(seen.distance_cm)} cm along and ${num(Math.abs(seen.lateral_cm))} cm to the ${side}.</p><p>Two physical causes: the car stopped early, so the speed constant is a guess; and it curved ${side}, so the ${weak} motor is weaker at equal power. I'll measure the motors with the camera.</p>`)] },
      { hint: "Calibration: two drives, each wheel's real speed measured by the camera.", clip: cal, label: "CALIBRATION",
        nodes: () => [], after: () => {
          const card = el("li", "k-card");
          const rows = drives.map((d) => `<tr><td>PWM ${d.pwm}</td><td>left ${num(d.left_cm_s)} cm/s</td><td>right ${num(d.right_cm_s)} cm/s</td></tr>`).join("");
          card.innerHTML = `<h3>Measured wheel speeds</h3><table>${rows}</table><p class="done">Suggested: LEFT_PWM ${sc.LEFT_PWM}, RIGHT_PWM ${sc.RIGHT_PWM}, CM_PER_SECOND ${sc.CM_PER_SECOND}, START_COMP_MS ${sc.START_COMP_MS}</p>`;
          return [card];
        } },
      { hint: "Kiro edits only the tunable values.",
        nodes: () => [msg("<p>The left wheel is faster, so I'm trimming it and replacing the guessed speed with the measured one. Calibration is not a verdict; the locked test decides.</p>"), diff(s.config_before, s.config_after)] },
      { hint: "New code means a new firmware hash. SensorKit refuses to test stale firmware.",
        nodes: () => [tool(builds[1]), tool(uploads[1]), msg(`<p>Firmware changed from <span class="mono">${esc(uploads[0].result.firmware_hash)}</span> to <span class="mono">${esc(uploads[1].result.firmware_hash)}</span>. Running the same locked test again.</p>`)] },
      { hint: "Same test, fixed firmware.", clip: t2, label: "TRIAL 2", nodes: () => [], run: t2 },
      { hint: "A second distance proves the fix generalises.", clip: t3, label: "60 CM CHECK", nodes: () => [msg("<p>PASS: the car parked in the garage. Now the 60 cm test, without changing anything. This time the car should stop 60 cm from the start, short of the garage.</p>")], run: t3 },
      { hint: "Done. Try the traffic light next.",
        nodes: () => [msg(`<p>Both locked tests pass on firmware <span class="mono">${esc(t3.result.firmware_hash)}</span>:</p><p class="mono">${esc(shortId(t2.result.run_id))}  ${num(check(t2.result, "distance_cm").measured)} cm  PASS<br>${esc(shortId(t3.result.run_id))}  ${num(check(t3.result, "distance_cm").measured)} cm  PASS</p>`)] },
    ];
  }

  function lightSteps() {
    const app = "haunted-crossing";
    const status = nth(app, "rig_status");
    const draft = nth(app, "create_contract_from_template");
    const approval = nth(app, "approve_contract");
    const builds = [nth(app, "compile_firmware", 0), nth(app, "compile_firmware", 1)];
    const uploads = [nth(app, "upload_firmware", 0), nth(app, "upload_firmware", 1)];
    const [t1, t2] = calls(app).filter((c) => c.tool === "run_physical_test");
    const s = D.scenarios[app];
    const bright = (status.result.camera || {}).light_brightness || {};
    const rows = (t1.result.intent_vs_observed || []).map((r) => `<tr><td>${esc(r.firmware_event)}</td><td>${esc(r.camera_saw)}</td></tr>`).join("");

    return [
      { hint: "Send the request to Kiro.", user: "Use SensorKit to test Haunted Crossing: green 5 s, yellow 2 s, red 5 s.", pill: true,
        nodes: () => [],
        stage: () => { loadClip(t1.clip, null, (i) => ctx.clearRect(0, 0, 640, 360)); stageTitle.textContent = "Virtual rig camera · Haunted Crossing"; setBadge("Live", "live"); readout.innerHTML = ""; } },
      { hint: "Kiro checks the bench.",
        nodes: () => [tool(status), msg(`<p>Markers 0–3 are visible. With nothing running, the lights read red ${num(bright.red, 0)}, yellow ${num(bright.yellow, 0)}, green ${num(bright.green, 0)} brightness. They look lit while idle; I'll keep that in mind.</p>`)] },
      { hint: "Kiro drafts the test and waits for you.",
        nodes: () => {
          const card = el("li", "k-card");
          const req = draft.result.contract.requirements.map((r) => `<tr><td>${esc(r.metric)}</td><td class="mono">${"expected" in r ? `${r.expected} ± ${r.tolerance} s` : "max" in r ? `≤ ${r.max} s` : `= ${r.equals}`}</td></tr>`).join("");
          card.innerHTML = `<h3>Draft test: one green, yellow, red cycle</h3><table>${req}</table>`;
          return [tool(draft), card, msg("<p>Please review the test. I'll wait for your approval.</p>")];
        } },
      { hint: "Only you can lock the test. Send your approval.", user: "Approved.",
        nodes: () => [tool(approval), msg("<p>Locked. Building the first draft now.</p>")] },
      { hint: "Kiro builds and flashes the first draft.",
        nodes: () => [tool(builds[0]), tool(uploads[0])] },
      { hint: "Watch the lights and the two timelines below the camera.", clip: t1, label: "TRIAL 1", nodes: () => [], run: t1, lights: true },
      { hint: "The pairing of firmware belief and camera evidence gives the diagnosis.",
        nodes: () => {
          const card = el("li", "k-card");
          card.innerHTML = `<h3>Firmware said · camera saw</h3><table>${rows}</table>`;
          return [card, msg("<p><strong>FAIL.</strong> Every phase is the exact opposite: when the firmware turns one light on, the other two light up. The timing logic is right; the LED module lights when its pin is LOW. One line fixes it.</p>"), diff(s.config_before, s.config_after)];
        } },
      { hint: "New firmware hash, then the same locked test.",
        nodes: () => [tool(builds[1]), tool(uploads[1])] },
      { hint: "Same test, fixed firmware.", clip: t2, label: "TRIAL 2", nodes: () => [], run: t2, lights: true },
      { hint: "Done. Try the robot car too.",
        nodes: () => [msg(`<p>PASS on firmware <span class="mono">${esc(t2.result.firmware_hash)}</span>, run <span class="mono">${esc(shortId(t2.result.run_id))}</span>: green ${num(check(t2.result, "green_s").measured, 2)} s, yellow ${num(check(t2.result, "yellow_s").measured, 2)} s, red ${num(check(t2.result, "red_s").measured, 2)} s, and every phase matched the camera.</p>`)] },
    ];
  }

  // ------------------------------------------------------------ engine
  let app = "phantom-getaway", steps = [], idx = -1, blocked = false, lastWho = null;

  function stepIn(node) { node.classList.add("step-in"); return node; }

  function kiroHeader() {
    const li = el("li", "k-who", `<span class="k-avatar">${ICONS.ghost}</span>Kiro`);
    return li;
  }

  function append(nodes, who = "kiro") {
    nodes.forEach((n) => {
      if (who === "kiro" && lastWho !== "kiro") log.appendChild(stepIn(kiroHeader()));
      lastWho = who;
      log.appendChild(stepIn(n));
    });
    log.scrollTop = log.scrollHeight;
  }

  function appendUser(text, pill) {
    const cp = el("li", "k-checkpoint", `${ICONS.pin}<span>Checkpoint</span><button type="button">Restore</button>`);
    cp.querySelector("button").addEventListener("click", () => reset(app));
    const box = el("li", "k-user", `${pill ? '<span class="k-pill">/hardware-fixer</span>' : ""}<p>${esc(text)}</p>`);
    lastWho = "you";
    log.appendChild(stepIn(cp));
    log.appendChild(stepIn(box));
    log.scrollTop = log.scrollHeight;
  }

  function refresh() {
    const next = steps[idx + 1];
    const current = steps[idx];
    const userTurn = !blocked && next && next.user;
    draft.textContent = userTurn ? next.user : "Ask a question or describe a task...";
    draft.parentElement.classList.toggle("ready", Boolean(userTurn));
    sendBtn.disabled = !userTurn;
    nextBtn.hidden = Boolean(userTurn) || (!next && !blocked);
    nextBtn.disabled = false;
    nextBtn.textContent = blocked ? "Skip" : "Next step";
    if (blocked) hint.textContent = "Working…";
    else if (next) hint.textContent = next.hint; // what happens next
    else hint.textContent = current ? current.hint : "";
  }

  function runStep(step) {
    if (step.stage) step.stage();
    if (step.user) appendUser(step.user, step.pill);
    append(step.nodes());
    if (step.clip) {
      const call = step.clip;
      const row = tool(call, true);
      append([row]);
      const label = step.label;
      const draw = step.lights ? lightDraw(call.clip, call.result) : carDraw(call.clip, call.result, label === "CALIBRATION");
      if (!step.lights) liveTable(label === "CALIBRATION" ? "Calibration drives" : "What the camera sees");
      loadClip(call.clip, label, draw);
      setBadge("Recording", "live");
      if (window.matchMedia("(max-width: 1080px)").matches) {
        // On small screens the chat sits below the camera; bring the camera into view.
        document.querySelector(".camera").scrollIntoView({ behavior: "smooth", block: "start" });
      }
      blocked = true;
      play(() => {
        row.finish();
        blocked = false;
        if (step.run) {
          const r = step.run.result;
          setBadge(r.verdict, r.verdict.toLowerCase());
          const html = checksTable(r, `${label} · ${r.contract}`);
          if (step.lights) $("after-checks").innerHTML = html; else readout.innerHTML = html;
        } else {
          setBadge("Measured", "live");
        }
        if (step.after) append(step.after());
        refresh();
      });
    }
    refresh();
  }

  function advance() {
    if (blocked && player.playing) { finishClip(); return; }
    if (blocked || idx + 1 >= steps.length) return;
    idx += 1;
    runStep(steps[idx]);
  }

  nextBtn.addEventListener("click", advance);
  sendBtn.addEventListener("click", advance);
  document.addEventListener("keydown", (e) => {
    if ((e.key === "ArrowRight" || e.key === "Enter") && !e.target.closest("input, button, summary, a")) advance();
  });

  // Download every frame of the chosen app in the background, so no recording
  // waits on the network when a visitor reaches it.
  const preloaded = new Set();
  const keep = [];
  function preload(appName) {
    if (preloaded.has(appName)) return;
    preloaded.add(appName);
    const srcs = calls(appName).filter((c) => c.clip).flatMap((c) => c.clip.frames.map((f) => f.src));
    let i = 0;
    const pump = () => {
      if (i >= srcs.length) return;
      const im = new Image();
      im.onload = im.onerror = pump;
      im.src = srcs[i++];
      keep.push(im);
    };
    for (let k = 0; k < 6; k++) pump(); // six at a time, like a browser's per-host limit
  }

  function reset(nextApp) {
    stopPlay();
    app = nextApp;
    preload(app);
    document.querySelectorAll(".app-tab").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.app === app)));
    log.innerHTML = ""; readout.innerHTML = ""; ctx.clearRect(0, 0, 640, 360); lastWho = null;
    steps = app === "phantom-getaway" ? carSteps() : lightSteps();
    idx = -1; blocked = false;
    steps[0].stage();
    setBadge("Idle");
    refresh();
  }

  $("restart").addEventListener("click", () => reset(app));
  document.querySelectorAll(".app-tab").forEach((b) => b.addEventListener("click", () => reset(b.dataset.app)));

  reset(app);
  // After the first app's frames are queued, fetch the other app's too.
  setTimeout(() => preload(app === "phantom-getaway" ? "haunted-crossing" : "phantom-getaway"), 4000);
})();
