"use strict";

const get = (id) => document.getElementById(id);
const localFile = location.protocol === "file:";
if (localFile) {
  for (const element of document.querySelectorAll("[data-app-shell]")) element.hidden = true;
  get("local-file-entry").hidden = false;
}
const views = [...document.querySelectorAll("[data-view]")];
const facebookNav = get("facebook-nav");

function showView() {
  let route = location.hash.slice(1);
  if (route === "desktop-settings") route = "settings";
  if (!views.some((view) => view.dataset.view === route)) route = "drafts";
  const instagram = route === "instagram";
  document.body.dataset.platform = instagram ? "instagram" : "facebook";
  get("platform-facebook").setAttribute("aria-current", String(!instagram));
  get("platform-instagram").setAttribute("aria-current", String(instagram));
  facebookNav.hidden = instagram;
  get("instagram-context").hidden = !instagram;
  for (const view of views) view.hidden = view.dataset.view !== route;
  for (const link of facebookNav.querySelectorAll("a")) {
    if (link.hash === `#${route}`) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", showView);
showView();
const escapeHTML = (value = "") => String(value).replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[char]);
const labels = {
  review: "Needs review", approved: "Approved", pending: "Pending group approval",
  published: "Published", skipped: "Skipped",
};
let state;
let replacingAiKey = false;
let generatingIdeas = false;
let writingIdea = false;
const editedDrafts = new Map();

function show(message, error = false) {
  get("message").textContent = message;
  get("message").classList.toggle("error", error);
}

async function request(path, body) {
  const response = await fetch(path, body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "The dashboard request failed.");
  return result;
}

function destinationOptions(draft) {
  const groups = state.groups.map((group) => `
    <option value="${group.id}" ${draft.suggestion === group.id ? "selected" : ""}>${escapeHTML(group.name)}</option>
  `).join("");
  return '<option value="0">My profile</option>' + groups;
}

function draftCard(draft) {
  const date = new Date(draft.created * 1000).toLocaleDateString(undefined, {
    month: "short", day: "numeric", year: "numeric",
  });
  const group = state.groups.find((item) => item.id === draft.suggestion);
  const destination = draft.destination_label ? ` · ${escapeHTML(draft.destination_label)}` : "";
  const review = `
    ${draft.reason ? `<p class="hint">Suggested for ${escapeHTML(group?.name || "your profile")}. ${escapeHTML(draft.reason)}</p>` : ""}
    ${draft.visual_prompt ? `<label>Image/video prompt<textarea readonly data-visual-copy>${escapeHTML(draft.visual_prompt)}</textarea></label><button type="button" data-copy-prompt>Copy Image/Video Prompt</button>` : ""}
    <label>Post text <textarea name="body" rows="7" required maxlength="4000">${escapeHTML(draft.body)}</textarea></label>
    <label>Destination <select name="group">${destinationOptions(draft)}</select></label>
    <p class="hint group-rule"></p>
    <div class="buttons">
      <button type="submit" name="action" value="approve" class="primary">Approve draft</button>
      <button type="submit" name="action" value="save">Save edit</button>
      <button type="submit" name="action" value="skip" formnovalidate>Skip</button>
    </div>`;
  const handoff = draft.status === "approved" ? `
    <p class="hint">Copy the text, open Facebook, and submit the post there.</p>
    <div class="buttons">
      <button type="button" data-copy>Copy post</button>
      ${draft.destination?.includes('/groups/') ? '<button type="button" data-guided>Launch Guided Post</button>' : ''}
      <a class="button" href="${escapeHTML(draft.destination)}" target="_blank" rel="noopener noreferrer">Open Facebook</a>
      <button type="submit" name="action" value="reopen" formnovalidate>Return to review</button>
    </div>` : "";
  const record = ["approved", "pending"].includes(draft.status) ? `
    <label>Facebook post URL (optional)
      <input type="url" name="post_url" maxlength="800" value="${escapeHTML(draft.post_url || "")}">
    </label>
    <div class="buttons">
      <button type="submit" name="action" value="published" class="primary">Mark published</button>
      ${draft.status === "approved" && draft.destination.includes("/groups/") ?
        '<button type="submit" name="action" value="pending">Mark pending approval</button>' : ""}
    </div>` : "";
  return `<article class="panel draft" id="draft-${draft.id}" tabindex="-1">
    <header><div><h3>${escapeHTML(draft.topic)}</h3><p>${date}${destination}</p></div>
      <span class="status ${draft.status}">${labels[draft.status]}</span></header>
    <form data-draft="${draft.id}">
      ${draft.status === "review" ? review : `<p class="post-body">${escapeHTML(draft.body)}</p>`}
      ${handoff}${record}
      ${draft.status === "published" && draft.post_url ?
        `<a href="${escapeHTML(draft.post_url)}" target="_blank" rel="noopener noreferrer">View post</a>` : ""}
    </form>
  </article>`;
}

function updateGroupRule(form) {
  const group = state.groups.find((item) => item.id === Number(form.elements.group.value));
  form.querySelector(".group-rule").textContent = group?.rules || "";
}

function renderQueue() {
  const review = state.drafts.filter((draft) => draft.status === "review").length;
  const ready = state.drafts.filter((draft) => draft.status === "approved").length;
  get("draft-count").textContent = `${review} to review · ${ready} ready to post`;
  get("queue").innerHTML = state.drafts.map(draftCard).join("") ||
    '<div class="empty"><h3>No drafts yet</h3><p>Generate post ideas or write a draft below.</p></div>';
  get("queue").querySelectorAll("form").forEach((form) => {
    const edit = editedDrafts.get(form.dataset.draft);
    if (edit && form.elements.body) {
      form.elements.body.value = edit.body;
      form.elements.group.value = edit.group;
    } else if (edit && form.elements.post_url) {
      form.elements.post_url.value = edit.post_url;
    }
    if (form.elements.group) updateGroupRule(form);
  });
}

function renderAiConnection() {
  const showVerified = state?.verified && !replacingAiKey;
  get("ai-setup-panel").hidden = showVerified;
  get("ai-verified-status").hidden = !showVerified;
  get("ai-cancel-key").hidden = !replacingAiKey;
  get("ai-verified-label").textContent = state?.provider === "gemini" ? "Google Gemini verified" : "OpenCode verified";
}

async function load({ queue = true, settings = true } = {}) {
  const snapshot = await request("/api/state");
  const queueChanged = JSON.stringify([snapshot.drafts, snapshot.groups]) !==
    JSON.stringify([state?.drafts, state?.groups]);
  state = snapshot;
  get("automation-master").checked = Boolean(snapshot.settings.automation_master);
  get("dry-run-toggle").checked = Boolean(snapshot.settings.dry_run_mode);
  get("master-status").textContent = (snapshot.settings.automation_master
    ? "AUTOMATION ACTIVE — Approved API jobs eligible"
    : "MANUAL ONLY — All background publishing paused") + ` · ${snapshot.held_publish_jobs} held`;
  renderAiConnection();
  const generate = get("generate");
  generate.disabled = !state.configured || generatingIdeas || writingIdea;
  get("provider").textContent = state.configured ?
    "API key connected." : "Connect an API key to generate ideas.";
  get("provider-badge").textContent = state.configured ? (state.provider === "gemini" ? "Gemini ready" : "OpenCode ready") : "Set up AI";
  get("provider-badge").classList.toggle("connected", state.configured);
  if (state.configured && state.settings.hours) {
    const date = new Date((state.settings.last_attempt + state.settings.hours * 3600) * 1000);
    get("schedule").textContent = `Next draft due ${date.toLocaleString()}.`;
  } else {
    get("schedule").textContent = "Schedule paused.";
  }
  if (state.settings.error) get("schedule").textContent += ` ${state.settings.error}`;
  if (settings) {
    const form = get("settings-form");
    form.elements.hours.value = state.settings.hours;
    form.elements.brief.value = state.settings.brief;
  }
  get("group-list").innerHTML = state.groups.map((group) => `
    <li><a href="${escapeHTML(group.url)}" target="_blank" rel="noopener noreferrer">${escapeHTML(group.name)}</a>
    <p>${escapeHTML(group.rules)}</p></li>
  `).join("") || '<li class="hint">Save groups you’ve reviewed so OpenCode can suggest a destination.</li>';
  if (queue && queueChanged) renderQueue();
}

function handleForm(id, path, feedback, transform = (data) => data) {
  const form = get(id);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = event.submitter;
    button.disabled = true;
    try {
      await request(path, transform(Object.fromEntries(new FormData(form))));
      if (id !== "settings-form") form.reset();
      await load({ settings: id === "settings-form" });
      show(feedback);
    } catch (error) {
      show(error.message, true);
    } finally {
      button.disabled = false;
    }
  });
}

handleForm("new-draft", "/api/drafts", "Draft added for review.");
handleForm("group-form", "/api/groups", "Group saved.");
handleForm("settings-form", "/api/settings", "Draft settings saved.", (data) => ({ ...data, hours: Number(data.hours) }));

get("queue").addEventListener("input", (event) => {
  const form = event.target.form;
  if (!form) return;
  editedDrafts.set(form.dataset.draft, Object.fromEntries(new FormData(form)));
  if (event.target.name === "group") updateGroupRule(form);
});
get("queue").addEventListener("click", async (event) => {
  if (!event.target.matches("[data-copy]")) return;
  const draft = state.drafts.find((item) => item.id === Number(event.target.form.dataset.draft));
  try {
    await navigator.clipboard.writeText(draft.body);
    show("Approved post copied.");
  } catch {
    show("Clipboard access failed. Select and copy the post text.", true);
  }
});
get("queue").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target;
  const button = event.submitter;
  const data = Object.fromEntries(new FormData(form));
  if ("group" in data) data.group = Number(data.group);
  button.disabled = true;
  try {
    const response = await request(`/api/drafts/${form.dataset.draft}`, { ...data, action: button.value });
    editedDrafts.delete(form.dataset.draft);
    await load({ settings: false });
    if (response.dry_run) { show('Dry run passed. No post was sent.'); return; }
    show({
      approve: "Approved. The post is ready to copy.", save: "Draft saved.", skip: "Draft skipped.",
      reopen: "Draft returned to review.", pending: "Marked pending group approval.",
      published: "Marked published.",
    }[button.value]);
  } catch (error) {
    show(error.message, true);
  } finally {
    button.disabled = false;
  }
});

get("ai-change-key").addEventListener("click", () => {
  replacingAiKey = true;
  renderAiConnection();
  get("opencode-key").elements.key.focus();
});
get("ai-cancel-key").addEventListener("click", () => {
  replacingAiKey = false;
  get("opencode-key").reset();
  get("provider-feedback").textContent = "";
  renderAiConnection();
  get("ai-change-key").focus();
});

get("opencode-key").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = event.submitter;
  const feedback = get("provider-feedback");
  button.disabled = true;
  feedback.textContent = "Testing the connection…";
  try {
    await request("/api/opencode/key", Object.fromEntries(new FormData(form)));
    replacingAiKey = false;
    form.reset();
    await load({ settings: false });
    feedback.textContent = "API key verified and saved on this laptop.";
  } catch (error) {
    feedback.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

let postIdeas = [];

function renderIdeas() {
  get("ideas").innerHTML = postIdeas.length ? `<section class="panel"><h3>Choose a post idea</h3><ul>${postIdeas.map((idea, index) => `
    <li><strong>${escapeHTML(idea.topic)}</strong>
    <p>${escapeHTML(idea.angle)}</p>
    <button type="button" data-idea="${index}">Write this draft</button>
    <p class="hint" data-feedback role="status" hidden></p></li>
  `).join("")}</ul></section>` : "";
}

get("generate").addEventListener("click", async () => {
  if (writingIdea) return;
  generatingIdeas = true;
  get("generate").disabled = true;
  show("Generating post ideas…");
  try {
    ({ ideas: postIdeas } = await request("/api/ideas", {}));
    renderIdeas();
    show(postIdeas.length ? "" : "These ideas were already used. Generate another set.");
  } catch (error) {
    show(error.message, true);
  } finally {
    generatingIdeas = false;
    get("generate").disabled = !state?.configured;
  }
});

get("ideas").addEventListener("click", async (event) => {
  const button = event.target.closest("[data-idea]");
  if (!button || writingIdea || generatingIdeas) return;
  const index = Number(button.dataset.idea);
  const idea = postIdeas[index];
  const feedback = button.parentElement.querySelector("[data-feedback]");
  writingIdea = true;
  for (const control of get("ideas").querySelectorAll("button")) control.disabled = true;
  get("generate").disabled = true;
  button.textContent = "Writing draft…";
  feedback.hidden = false;
  feedback.textContent = "Waiting for the AI provider.";
  show("");
  let saved = false;
  try {
    const { draft_id } = await request("/api/generate", {
      topic: idea.topic, idea: `${idea.topic} — ${idea.angle}`,
    });
    saved = true;
    postIdeas.splice(index, 1);
    renderIdeas();
    await load({ settings: false });
    show("Your draft is ready to review.");
    const draft = get(`draft-${draft_id}`);
    draft?.focus({ preventScroll: true });
    draft?.scrollIntoView({ block: "start" });
  } catch (error) {
    if (saved) show("Draft saved. Click Refresh to reload the queue.", true);
    else feedback.textContent = error.message;
  } finally {
    writingIdea = false;
    for (const control of get("ideas").querySelectorAll("button")) control.disabled = false;
    button.textContent = "Write this draft";
    get("generate").disabled = !state?.configured;
  }
});

get("refresh").addEventListener("click", () =>
  load({ settings: false }).then(() => show("Queue refreshed."), (error) => show(error.message, true)));

if (!localFile) load().catch((error) => show(error.message, true));
if (!localFile) setInterval(() => {
  if (get("queue").contains(document.activeElement) || get("generate").disabled) return;
  load({ settings: false }).catch(() => {});
}, 30000);

const desktopAutostart = get("desktop-autostart");
const desktopStatus = get("desktop-status");

async function loadDesktopSettings() {
  const desktop = await request("/api/desktop");
  desktopAutostart.checked = desktop.autostart;
  desktopAutostart.disabled = !desktop.can_configure;
  desktopStatus.textContent = desktop.autostart ?
    "Scheduler startup is enabled for this desktop." : "Saved queues resume when the backend starts.";
}
desktopAutostart.addEventListener("change", async () => {
  desktopAutostart.disabled = true;
  try {
    await request("/api/desktop", { autostart: desktopAutostart.checked });
    await loadDesktopSettings();
  } catch (error) {
    desktopAutostart.checked = !desktopAutostart.checked;
    desktopStatus.textContent = error.message;
  } finally {
    desktopAutostart.disabled = false;
  }
});
if (!localFile) loadDesktopSettings().catch((error) => { desktopStatus.textContent = error.message; });

get("ai-provider").addEventListener("change", (event) => {
  get("provider-key-link").href = event.target.value === "gemini"
    ? "https://aistudio.google.com/apikey" : "https://opencode.ai/console";
});


function showBrowserState(platform, status) {
  const badge = document.querySelector(`[data-browser-state="${platform}"]`);
  badge.textContent = {
    ACTIVE: "Session Active", LOGIN_REQUIRED: "Login Needed", NOT_RUNNING: "Closed"
  }[status] ?? "Unavailable";
}

async function refreshBrowserCompanion() {
  try {
    const statuses = await request("/api/browser/status");
    for (const platform of ["facebook", "instagram"]) showBrowserState(platform, statuses[platform]);
  } catch {
    for (const platform of ["facebook", "instagram"]) showBrowserState(platform);
  }
}

for (const button of document.querySelectorAll("[data-browser-open]")) {
  button.addEventListener("click", async () => {
    const platform = button.dataset.browserOpen;
    button.disabled = true;
    try {
      const result = await request("/api/browser/open", { platform });
      showBrowserState(platform, result.state);
    } catch (error) {
      document.getElementById("message").textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
}
if (document.querySelector(".browser-companion")) {
  void refreshBrowserCompanion();
  window.setInterval(refreshBrowserCompanion, 5000);
}

get("automation-master").addEventListener("change", async (event) => {
  const toggle = event.target;
  toggle.disabled = true;
  try {
    await request("/api/automation", { enabled: toggle.checked });
    await load();
  } catch (error) {
    toggle.checked = Boolean(state?.settings.automation_master);
    get("master-status").textContent = error.message;
  } finally {
    toggle.disabled = false;
  }
});

async function refreshContentLab() {
  const data = await request('/api/content-lab');
  for (const lab of document.querySelectorAll('[data-lab]')) {
    const form = lab.querySelector('[data-lab-draft]');
    const selected = form.elements.idea_id.value;
    form.elements.idea_id.innerHTML = '<option value="">Choose an idea</option>' + data.ideas
      .filter(idea => idea.status === 'open')
      .map(idea => `<option value="${idea.idea_id}">${escapeHTML(idea.niche)} · ${escapeHTML(idea.title)}${idea.rating ? ` · ${idea.rating}/5` : ''}</option>`).join('');
    form.elements.idea_id.value = selected;
    if (form.elements.group_id) {
      const group = form.elements.group_id.value;
      form.elements.group_id.innerHTML = '<option value="">Choose a saved group</option>' + data.groups
        .map(item => `<option value="${item.id}">${escapeHTML(item.name)}</option>`).join('');
      form.elements.group_id.value = group;
    }
  }
}

function blueprintMarkup(plan) {
  return `<h3>Reel blueprint</h3><p><strong>Hook · 0–3 seconds</strong> ${escapeHTML(plan.hook)}</p>
    ${plan.scenes.map(scene => `<details><summary>${scene.start}–${scene.end}s · ${escapeHTML(scene.beat)}</summary>
      <p>${escapeHTML(scene.voiceover)}</p><p>On-screen text · ${escapeHTML(scene.on_screen_text)}</p>
      <label>Visual prompt<textarea readonly rows="3">9:16 vertical. ${escapeHTML([scene.shot_size, scene.camera_motion, scene.subject_action, scene.environment, scene.lighting].join('. '))}</textarea></label></details>`).join('')}
    <label>First comment<textarea readonly>${escapeHTML(plan.first_comment)}</textarea></label>`;
}

for (const lab of document.querySelectorAll('[data-lab]')) {
  const note = lab.querySelector('[data-lab-note]');
  async function run(action, button) {
    button.disabled = true;
    note.textContent = 'Working…';
    try { await action(); } catch (error) { note.textContent = error.message; }
    finally { button.disabled = false; }
  }
  lab.querySelector('[data-lab-create]').addEventListener('submit', event => {
    event.preventDefault();
    run(async () => {
      await request('/api/content-lab', {action:'create', ...Object.fromEntries(new FormData(event.target))});
      await refreshContentLab();
      event.target.reset();
      note.textContent = 'Idea saved for both workspaces.';
    }, event.submitter);
  });
  lab.querySelector('[data-lab-draft]').addEventListener('submit', event => {
    event.preventDefault();
    run(async () => {
      const fields = Object.fromEntries(new FormData(event.target));
      const result = await request('/api/content-lab', {action:lab.dataset.lab,
        idea_id:Number(fields.idea_id), group_id:Number(fields.group_id)});
      lab.querySelector('[data-lab-result]').innerHTML = result.plan
        ? blueprintMarkup(result.plan) + '<p>Add an MP4 in the Instagram queue before approving this Reel.</p>'
        : `<p class="post-body">${escapeHTML(result.body)}</p><label>Image/video prompt<textarea readonly data-visual-copy rows="5">${escapeHTML(result.visual_prompt)}</textarea></label><button type="button" data-copy-visual>Copy Image/Video Prompt</button>`;
      await load();
      if (typeof igLoad === 'function') await igLoad();
      note.textContent = 'Draft added to the review queue.';
    }, event.submitter);
  });
  lab.addEventListener('click', event => {
    const button = event.target.closest('button');
    if (!button) return;
    if (button.hasAttribute('data-lab-refresh')) run(refreshContentLab, button);
    if (button.hasAttribute('data-copy-visual')) run(async () => {
      await navigator.clipboard.writeText(lab.querySelector('[data-visual-copy]').value);
      note.textContent = 'Visual prompt copied.';
    }, button);
    for (const action of ['rate', 'archive']) {
      if (button.hasAttribute(`data-lab-${action}`)) run(async () => {
        const form = lab.querySelector('[data-lab-draft]');
        await request('/api/content-lab', {action, idea_id:Number(form.elements.idea_id.value), rating:Number(form.elements.rating.value)});
        await refreshContentLab();
        note.textContent = action === 'rate' ? 'Rating saved.' : 'Idea archived.';
      }, button);
    }
  });
}
if (!localFile) refreshContentLab().catch(error => show(error.message, true));

document.addEventListener('click', async event => {
  const button = event.target.closest('[data-copy-prompt]');
  if (!button) return;
  try {
    await navigator.clipboard.writeText(button.closest('form').querySelector('[data-visual-copy]').value);
    show('Visual prompt copied.');
  } catch (error) { show(error.message, true); }
});

let guidedDraftId = null;
get('queue').addEventListener('click', async event => {
  const button = event.target.closest('[data-guided]');
  if (!button) return;
  button.disabled = true;
  try {
    guidedDraftId = Number(button.closest('[data-draft]').dataset.draft);
    const result = await request('/api/facebook/guided-post/prepare', {draft_id:guidedDraftId});
    get('guided-group').textContent = result.group + ' · ' + result.rules;
    get('guided-warnings').textContent = result.warnings.join(' ');
    get('guided-text').value = result.body;
    get('guided-url').value = '';
    get('guided-note').textContent = result.browser_state === 'ACTIVE' ? 'Facebook is open.' : 'Sign in to Facebook in the opened window.';
    if (result.dry_run) { show('Dry run passed. The browser was not opened.'); return; }
    get('guided-post').showModal();
  } catch (error) { show(error.message, true); }
  finally { button.disabled = false; }
});
get('guided-copy').addEventListener('click', async () => {
  try { await navigator.clipboard.writeText(get('guided-text').value); get('guided-note').textContent = 'Post text copied.'; }
  catch (error) { get('guided-note').textContent = error.message; }
});
get('guided-close').addEventListener('click', () => get('guided-post').close());
for (const [id, action] of [['guided-published','published'],['guided-pending','pending']]) {
  get(id).addEventListener('click', async event => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await request(`/api/drafts/${guidedDraftId}`, {action, post_url:get('guided-url').value});
      get('guided-post').close();
      await load();
      show(action === 'pending' ? 'Group post is pending admin approval.' : 'Group post recorded as published.');
    } catch (error) { get('guided-note').textContent = error.message; }
    finally { button.disabled = false; }
  });
}

get('dry-run-toggle').addEventListener('change', async event => {
  const control = event.target;
  control.disabled = true;
  try { await request('/api/dry-run', {enabled:control.checked}); await load(); }
  catch (error) { control.checked = Boolean(state?.settings.dry_run_mode); show(error.message, true); }
  finally { control.disabled = false; }
});
let journalEntries = [];
function renderJournal() {
  const search = get('journal-search').value.toLowerCase();
  get('journal-list').innerHTML = journalEntries.filter(entry => JSON.stringify(entry).toLowerCase().includes(search))
    .map(entry => `<article class="panel"><strong>${escapeHTML(entry.platform)}</strong> · ${escapeHTML(entry.execution_mode)}<p>${escapeHTML(entry.destination_id || '')} · ${entry.published_at ? new Date(entry.published_at * 1000).toLocaleString() : 'Publication time unavailable'}</p>${entry.post_url ? `<a href="${escapeHTML(entry.post_url)}" target="_blank" rel="noopener noreferrer">View post</a>` : ''}<p>Caption SHA-256 · ${escapeHTML(entry.caption_sha256)}</p><p>Media SHA-256 · ${escapeHTML(entry.media_sha256 || 'Unavailable')}</p></article>`).join('') || '<p>No matching entries.</p>';
}
async function loadJournal() {
  const data = await request('/api/journal');
  journalEntries = data.entries;
  renderJournal();
  get('dry-run-list').innerHTML = data.dry_runs.map(run => `<article class="panel"><strong>${escapeHTML(run.platform)}</strong> · ${new Date(run.created_at * 1000).toLocaleString()}<pre>${escapeHTML(JSON.stringify(JSON.parse(run.result_json), null, 2))}</pre></article>`).join('') || '<p>No dry-run checks yet.</p>';
}
get('journal-search').addEventListener('input', renderJournal);
get('journal-export').addEventListener('click', () => {
  const url = URL.createObjectURL(new Blob([JSON.stringify(journalEntries, null, 2)], {type:'application/json'}));
  const link = document.createElement('a'); link.href = url; link.download = 'dispatch-post-journal.json'; link.click(); URL.revokeObjectURL(url);
});
window.addEventListener('hashchange', () => { if (location.hash === '#journal') loadJournal().catch(error => show(error.message, true)); });
if (location.hash === '#journal') loadJournal().catch(error => show(error.message, true));
