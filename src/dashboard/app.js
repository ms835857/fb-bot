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
    await request(`/api/drafts/${form.dataset.draft}`, { ...data, action: button.value });
    editedDrafts.delete(form.dataset.draft);
    await load({ settings: false });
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

let cleanupCards = [];
let cleanupBusy = false;

function renderCleanup() {
  const term = get("cleanup-filter").value.trim().toLowerCase();
  get("cleanup-list").innerHTML = cleanupCards.filter((card) => card.name.toLowerCase().includes(term)).map((card) => {
    const index = cleanupCards.indexOf(card);
    return `<li>
      <a href="${escapeHTML(card.url)}" target="_blank" rel="noopener noreferrer">${escapeHTML(card.name)}</a>
      <button type="button" data-keep="${index}" aria-label="Keep ${escapeHTML(card.name)}"
        aria-pressed="${card.kept}" ${card.locked || cleanupBusy ? "disabled" : ""}>${card.locked ? "Already kept" : card.kept ? "Kept" : "Keep"}</button>
    </li>`;
  }).join("");
}

async function loadCleanup() {
  const kind = get("cleanup-kind").value;
  const snapshot = await request(`/api/cleanup/${kind}`);
  if (kind !== get("cleanup-kind").value) return;
  cleanupCards = snapshot.cards;
  renderCleanup();
  const summary = snapshot.scanned
    ? snapshot.cards.length
      ? `${snapshot.cards.length} found · ${snapshot.cards.filter((card) => card.kept).length} kept in this list.`
      : `The last scan found no identifiable ${kind === "groups" ? "joined groups" : "friends"}.`
    : `Scan ${kind} to load names from your saved Facebook session.`;
  get("cleanup-feedback").textContent = summary;
}

function lockCleanup(value) {
  cleanupBusy = value;
  get("cleanup-kind").disabled = value;
  get("cleanup-scan").disabled = value;
  renderCleanup();
}

function cleanupError(error) {
  get("cleanup-feedback").textContent = error.message;
}

get("cleanup-kind").addEventListener("change", () => {
  get("cleanup-scan").textContent = `Scan ${get("cleanup-kind").value}`;
  get("friend-timer").hidden = get("cleanup-kind").value !== "friends";
  get("cleanup-filter").value = "";
  cleanupCards = [];
  renderCleanup();
  loadCleanup().catch(cleanupError);
});
get("cleanup-filter").addEventListener("input", renderCleanup);
get("cleanup-scan").addEventListener("click", async () => {
  const kind = get("cleanup-kind").value;
  lockCleanup(true);
  get("cleanup-feedback").textContent = `Reading your ${kind} list in the saved Facebook browser…`;
  try {
    await request("/api/cleanup/scan", { kind });
    await loadCleanup();
  } catch (error) {
    cleanupError(error);
  } finally {
    lockCleanup(false);
  }
});
get("cleanup-list").addEventListener("click", async (event) => {
  const button = event.target.closest("[data-keep]");
  if (!button || cleanupBusy) return;
  const card = cleanupCards[Number(button.dataset.keep)];
  const kind = get("cleanup-kind").value;
  lockCleanup(true);
  try {
    await request("/api/cleanup/keep", { kind, url: card.url, keep: !card.kept });
    await loadCleanup();
    get("cleanup-feedback").textContent = card.kept
      ? `Removed ${card.name} from the keep list.` : `${card.name} will be kept.`;
  } catch (error) {
    cleanupError(error);
  } finally {
    lockCleanup(false);
    get("cleanup-list").querySelector(`[data-keep="${button.dataset.keep}"]`)?.focus();
  }
});
if (!localFile) loadCleanup().catch(cleanupError);

let timer;
async function loadTimer() {
  timer = await request("/api/cleanup/timer");
  const active = ["active", "running"].includes(timer.state);
  const button = get("timer-action");
  button.dataset.action = active ? "pause" : "schedule";
  button.textContent = active ? "Pause friend cleanup" : "Schedule friend cleanup";
  const date = timer.next_run ? new Date(timer.next_run * 1000).toLocaleString() : "";
  const summary = {
    active: `Next batch: ${date}. ${timer.pending} remaining · ${timer.removed} removed.`,
    running: "A friend cleanup batch is running.",
    done: `Cleanup finished. ${timer.removed} confirmed removals.`,
    paused: timer.note || `Up to ${timer.batch} friends every ${timer.hours} hours from the scanned list. Keep the dashboard server running.`,
  };
  get("timer-status").textContent = summary[timer.state];
}
get("timer-action").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  if (!timer || button.disabled) return;
  button.disabled = true;
  try {
    await request("/api/cleanup/timer", { action: button.dataset.action });
    await loadTimer();
  } catch (error) {
    get("timer-status").textContent = error.message;
  } finally {
    button.disabled = false;
  }
});
if (!localFile) {
  loadTimer().catch(() => {});
  setInterval(() => loadTimer().catch(() => {}), 15000);
}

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

