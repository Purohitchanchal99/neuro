/* My Health Data panel. All dynamic text is set with textContent (never as raw HTML), so stored values
   cannot inject markup. NOT tested in a browser in the build environment. */
(function () {
  const CAT = {diet_preference: "Diet preference", allergy: "Allergy", condition: "Health condition",
    medication: "Medicine", health_preference: "Health preference", conversation_detail: "Remembered from chat"};
  const PURPOSE_OF = {diet_preference: "health_data", allergy: "health_data", condition: "health_data",
    medication: "health_data", health_preference: "health_data", conversation_detail: "conversation_memory"};
  const AGE = {"": "(not set)", under_18: "Under 18", "18_29": "18-29", "30_44": "30-44", "45_59": "45-59", "60_plus": "60+"};

  function el(tag, text, attrs) {
    const e = document.createElement(tag);
    if (text != null) e.textContent = text;
    if (attrs) for (const k in attrs) e.setAttribute(k, attrs[k]);
    return e;
  }
  async function api(method, path, body) {
    const o = {method, headers: {}};
    if (body !== undefined) { o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(body); }
    const r = await fetch(path, o);
    let d = null; try { d = await r.json(); } catch (e) {}
    return {ok: r.ok, status: r.status, data: d};
  }

  const style = document.createElement("style");
  style.textContent = "#md{position:fixed;inset:0;background:#f4f6f8;z-index:6;overflow-y:auto;padding:12px}" +
    "#md[hidden]{display:none}.mdc{background:#fff;border:1px solid #dde3e8;border-radius:12px;padding:12px;margin:10px 0}" +
    ".mds{font-size:13px;color:#475569;margin:6px 0}.mdw{color:#b45309;font-weight:600;font-size:13px}" +
    "#md button{padding:8px 12px;border:0;border-radius:8px;background:#0f766e;color:#fff;margin:4px 4px 0 0;font-size:14px}" +
    "#md button.alt{background:#e2e8f0;color:#0f172a}#md button.bad{background:#b91c1c}" +
    "#md input[type=checkbox]{flex:none;padding:0;width:auto;margin-right:6px}#md input,#md select{padding:10px;font-size:15px;margin:4px 4px 4px 0}" +
    "#mdn{color:#b91c1c;font-size:14px;min-height:18px}header button{margin-left:6px}";
  document.head.appendChild(style);

  const root = el("div", null, {id: "md", hidden: ""});
  document.body.appendChild(root);
  let note = "";

  async function load() {
    const res = await Promise.all([api("GET", "/me/consents"), api("GET", "/me/profile"),
      api("GET", "/me/memories"), api("GET", "/me/memory-proposals")]);
    if (res.some(x => x.status === 401)) { root.hidden = true; if (window.showAuth) window.showAuth("Please log in again."); return; }
    if (res.some(x => !x.ok)) { note = "Could not load your data."; }
    render(res[0].data && res[0].data.consents || [], res[1].data || {}, res[2].data && res[2].data.memories || [],
      res[3].data && res[3].data.proposals || []);
  }
  function say(m) { note = m || ""; const n = document.getElementById("mdn"); if (n) n.textContent = note; }
  function fail(r, fallback) { say((r.data && typeof r.data.detail === "string" && r.data.detail) || fallback); }

  function render(consents, profile, memories, proposals) {
    root.textContent = "";
    const top = el("div");
    top.appendChild(el("b", "My Health Data"));
    const close = el("button", "Close", {class: "alt"}); close.onclick = () => { root.hidden = true; };
    top.appendChild(close);
    root.appendChild(top);
    root.appendChild(el("div", note, {id: "mdn"}));

    const granted = {};
    for (const c of consents) {
      granted[c.purpose] = c.granted;
      const card = el("div", null, {class: "mdc"});
      const lab = el("label"); const cb = el("input", null, {type: "checkbox"}); cb.checked = c.granted;
      lab.appendChild(cb);
      lab.appendChild(el("b", c.purpose === "health_data" ? "Store my health information" : "Remember details from my chats (only what I approve)"));
      card.appendChild(lab); card.appendChild(el("p", c.text, {class: "mds"}));
      cb.onchange = async () => {
        if (!cb.checked && !confirm("Turning this off deletes the items stored under it. Continue?")) { cb.checked = true; return; }
        const r = await api("PUT", "/me/consents/" + c.purpose, {granted: cb.checked, version: c.current_version});
        if (!r.ok) fail(r, "Could not save."); else note = "";
        await load();
      };
      root.appendChild(card);
    }

    const pc = el("div", null, {class: "mdc"}); pc.appendChild(el("b", "Basic profile"));
    const nm = el("input", null, {placeholder: "Display name", maxlength: "50"}); nm.value = profile.display_name || "";
    const ag = el("select"); for (const k in AGE) { const o = el("option", AGE[k], {value: k}); if ((profile.age_group || "") === k) o.selected = true; ag.appendChild(o); }
    const sp = el("button", "Save profile");
    sp.onclick = async () => {
      const r = await api("PUT", "/me/profile", {display_name: nm.value.trim() || null, age_group: ag.value || null});
      if (!r.ok) fail(r, "Could not save profile."); else note = "Profile saved.";
      await load();
    };
    pc.appendChild(nm); pc.appendChild(ag); pc.appendChild(sp);
    if (profile.limited_mode) pc.appendChild(el("p", "Under-18 profiles get limited guidance.", {class: "mds"}));
    root.appendChild(pc);

    const ac = el("div", null, {class: "mdc"}); ac.appendChild(el("b", "Add information"));
    const cat = el("select");
    for (const k in CAT) { const o = el("option", CAT[k], {value: k}); if (!granted[PURPOSE_OF[k]]) o.disabled = true; cat.appendChild(o); }
    const val = el("input", null, {placeholder: "e.g. peanuts, vegetarian, no onion or garlic", maxlength: "200"});
    const conf = el("select"); conf.appendChild(el("option", "I am sure", {value: "certain"})); conf.appendChild(el("option", "Not sure", {value: "unsure"}));
    const add = el("button", "Add");
    add.onclick = async () => {
      const r = await api("POST", "/me/memories", {category: cat.value, value: val.value, confidence: conf.value});
      if (!r.ok) fail(r, "Could not add."); else note = "";
      await load();
    };
    ac.appendChild(cat); ac.appendChild(val); ac.appendChild(conf); ac.appendChild(add);
    if (!granted.health_data) ac.appendChild(el("p", "Turn on health information storage above to add items.", {class: "mds"}));
    root.appendChild(ac);

    if (proposals.length) {
      const pr = el("div", null, {class: "mdc"}); pr.appendChild(el("b", "Neuronox suggests remembering"));
      for (const p of proposals) {
        const row = el("div"); row.appendChild(el("p", (CAT[p.category] || p.category) + ": " + p.value));
        const yes = el("button", "Save"); yes.onclick = async () => { const r = await api("POST", "/me/memory-proposals/" + p.id + "/approve", {confidence: "certain"}); if (!r.ok) fail(r, "Could not save."); await load(); };
        const no = el("button", "No thanks", {class: "alt"}); no.onclick = async () => { await api("POST", "/me/memory-proposals/" + p.id + "/reject"); await load(); };
        row.appendChild(yes); row.appendChild(no); pr.appendChild(row);
      }
      root.appendChild(pr);
    }

    const mc = el("div", null, {class: "mdc"}); mc.appendChild(el("b", "Saved information"));
    if (!memories.length) mc.appendChild(el("p", "Nothing saved.", {class: "mds"}));
    for (const m of memories) {
      const row = el("div", null, {class: "mdc"});
      row.appendChild(el("b", m.value));
      const meta = [CAT[m.category] || m.category, m.clinically_verified ? "clinically verified" : "you told us",
        m.confidence === "unsure" ? "not sure" : "sure", "last confirmed " + new Date(m.last_confirmed_at * 1000).toLocaleDateString()];
      row.appendChild(el("div", meta.join(" · "), {class: "mds"}));
      if (m.freshness !== "current") row.appendChild(el("div", "Needs reconfirmation: is this still true?", {class: "mdw"}));
      const ok = el("button", "Still true"); ok.onclick = async () => { const r = await api("POST", "/me/memories/" + m.id + "/reconfirm"); if (!r.ok) fail(r, "Could not update."); await load(); };
      const ed = el("button", "Edit", {class: "alt"}); ed.onclick = async () => {
        const v = prompt("Edit this item:", m.value); if (v === null) return;
        const r = await api("PATCH", "/me/memories/" + m.id, {value: v}); if (!r.ok) fail(r, "Could not edit."); await load();
      };
      const del = el("button", "Delete", {class: "bad"}); del.onclick = async () => {
        if (!confirm("Delete this item?")) return;
        const r = await api("DELETE", "/me/memories/" + m.id); if (!r.ok) fail(r, "Could not delete."); await load();
      };
      row.appendChild(ok); row.appendChild(ed); row.appendChild(del); mc.appendChild(row);
    }
    root.appendChild(mc);

    const dc = el("div", null, {class: "mdc"}); dc.appendChild(el("b", "Your data"));
    const ex = el("button", "Download my data"); ex.onclick = () => { window.location.href = "/me/export"; };
    const da = el("button", "Delete my account and all data", {class: "bad"});
    da.onclick = async () => {
      const pw = prompt("Enter your password to permanently delete your account and all your data:");
      if (!pw) return;
      if (!confirm("This cannot be undone. Delete everything?")) return;
      const r = await api("POST", "/me/account/delete", {password: pw, confirm: true});
      if (r.ok) { root.hidden = true; if (window.showAuth) window.showAuth("Your account was deleted."); }
      else fail(r, "Could not delete account.");
    };
    dc.appendChild(ex); dc.appendChild(da); root.appendChild(dc);
  }

  const btn = document.getElementById("mdb");
  if (btn) btn.onclick = () => { note = ""; root.hidden = false; load(); };
})();
