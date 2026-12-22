"use strict";

const ig = {
  state: null,
  busy: false,
  ideas: [],
  context: {},
  replacingToken: false,
};
const igStages = ["New", "Qualified", "Booked", "Proposed", "Won", "Closed"];
const igStates = {
  draft: "Needs approval", approved: "Approved", publishing: "Publishing",
  review: "Check Instagram", published: "Published",
};

function igNote(message, error = false) {
  get("ig-notice").textContent = message;
  get("ig-notice").classList.toggle("error", error);
}

function igFormData(form) {
  const fields = Object.fromEntries(new FormData(form));
  if ("audio_volume" in fields) fields.audio_volume = Number(fields.audio_volume);
  return fields;
}

function igRenderPosts() {
  get("ig-posts").innerHTML = ig.state.posts.map((post) => {
    const media = post.has_media
      ? `<video controls playsinline preload="metadata" src="/api/instagram/video/${post.id}" aria-label="Preview ${escapeHTML(post.topic)}"></video>`
      : '<p class="hint">Add a local MP4 to make this draft publishable.</p>';
    const draft = post.state === "draft";
    const controls = draft
      ? `<label>Caption <textarea name="caption" rows="5" required maxlength="2200">${escapeHTML(post.caption)}</textarea></label>
        <label>Audio selection<select name="audio_id"><option value="">Original video audio</option>${post.audio_id ? `<option value="${escapeHTML(post.audio_id)}" selected>${escapeHTML(post.audio_title || post.audio_id)}</option>` : ""}${(labAudioTracks?.length ? labAudioTracks : ig.state.cached_audio || []).map(track => `<option value="${escapeHTML(track.id)}" ${post.audio_id === track.id ? "selected" : ""}>${escapeHTML(track.title)} · ${escapeHTML(track.artist)}</option>`).join("")}</select></label><label>Music volume<input name="audio_volume" type="number" min="1" max="100" value="${post.audio_volume}"></label><label>Replace or add an MP4 <input type="file" accept="video/mp4,.mp4" data-ig-upload></label>
        <div class="buttons">
          <button type="submit" name="action" value="save">Save caption</button>
          <button type="submit" name="action" value="approve" class="primary" ${post.has_media ? "" : "disabled"}>Approve caption and video</button>
        </div>`
      : `<p class="post-body">${escapeHTML(post.caption)}</p>`;
    const next = post.state === "approved"
      ? `<div class="buttons">
          ${post.delivery === "manual"
            ? '<p class="hint">Open the Dispatch Desktop app to manage this Instagram music handoff.</p>'
            : ig.state.connected
            ? '<button type="submit" name="action" value="publish" class="primary">Publish approved Reel now</button>'
            : '<button type="button" class="primary" data-ig-connect>Connect Instagram to publish</button>'}
          <button type="submit" name="action" value="reopen">Return to draft</button>
        </div>
        ${ig.state.connected || post.delivery === "manual" ? "" : '<p class="hint">Your approval is saved. Connect your Instagram publishing token to enable publishing.</p>'}`
      : (post.state === "review" || (post.state === "published" && post.publish_requested && !post.published_at)) ? '<label>Published Reel link (if requested)<input type="url" name="external_url"></label><button type="submit" name="action" value="reconcile">Check publish status</button>' : "";
    return `<article class="panel ig-post" id="ig-post-${post.id}">
      <div class="section-head"><div><h3>${escapeHTML(post.topic)}</h3><p class="hint">${escapeHTML(post.audience)}</p></div>
        <span class="status ${post.state === "draft" ? "review" : post.state}">${igStates[post.state]}</span></div>
      <div class="ig-post-content">
        <div>${media}</div>
        <div>
          ${post.blueprint_json ? blueprintMarkup(JSON.parse(post.blueprint_json)) : ""}<details><summary>Script and audio notes</summary><p class="post-body">${escapeHTML(post.script)}</p><p class="hint">${escapeHTML(post.audio)}</p></details>
          <form data-ig-post="${post.id}">${controls}${next}<p class="hint ig-action-status" role="status" aria-live="polite"></p></form>
          ${post.result ? `<p class="hint">${escapeHTML(post.result)}</p>` : ""}
          ${post.published_id ? `<p class="hint">Instagram media ID ${escapeHTML(post.published_id)}</p>` : ""}
        </div>
      </div>
    </article>`;
  }).join("") || '<div class="empty"><h3>No Instagram drafts yet</h3><p>Generate an idea or load the sample Reel.</p></div>';
}

function igRenderLeads() {
  const source = get("ig-lead").elements.post_id;
  const current = source.value;
  source.innerHTML = '<option value="">Unknown</option>' + ig.state.posts.filter((post) => post.state === "published")
    .map((post) => `<option value="${post.id}">${escapeHTML(post.topic)}</option>`).join("");
  if ([...source.options].some((option) => option.value === current)) source.value = current;
  get("ig-leads").innerHTML = ig.state.leads.map((lead) => `<div class="section-head ig-lead-row">
    <div><strong>${escapeHTML(lead.inquiry)}</strong><p class="hint">${escapeHTML(lead.audience)}</p></div>
    <label>Stage <select data-ig-lead="${lead.id}">${igStages.map((stage) =>
      `<option ${stage === lead.state ? "selected" : ""}>${stage}</option>`).join("")}</select></label>
  </div>`).join("");
}

function igRenderConnection() {
  const showVerified = ig.state?.connected && !ig.replacingToken;
  get("ig-connect").hidden = showVerified;
  get("ig-token-help").hidden = showVerified;
  get("ig-change-token").hidden = !showVerified;
  get("ig-cancel-token").hidden = !ig.replacingToken;
  get("instagram-settings-link").hidden = Boolean(ig.state?.connected);
}

async function igLoad({ forms = false } = {}) {
  const next = await request("/api/instagram");
  const postsChanged = JSON.stringify([next.posts, next.connected]) !== JSON.stringify([ig.state?.posts, ig.state?.connected]);
  const leadsChanged = JSON.stringify(next.leads) !== JSON.stringify(ig.state?.leads);
  ig.state = next;
  igRenderConnection();
  if (!labAudioTracks?.length && next.cached_audio?.length) {
    labAudioTracks = next.cached_audio;
    renderLabAudio();
  }
  get("ig-wake").textContent = next.awake ? "Pause" : "Wake up";
  get("ig-wake").disabled = !next.connected;
  get("ig-worker-status").textContent = [
    next.connected ? "@dev_handyman verified." : "Connect your token to enable publishing.",
    next.awake ? "Scheduler awake." : "Scheduler paused.",
    next.settings.note,
  ].filter(Boolean).join(" ");
  if (postsChanged) igRenderPosts();
  if (postsChanged || leadsChanged) igRenderLeads();
  if (forms) {
    const schedule = get("ig-settings").elements;
    schedule.timezone.value = next.settings.timezone;
    schedule.post_at.value = next.settings.post_at;
  }
}

async function igAction(control, work, working, onError) {
  if (ig.busy) return;
  ig.busy = true;
  control.disabled = true;
  if (working) igNote(working);
  try {
    await work();
  } catch (error) {
    igNote(error.message, true);
    if (onError) onError(error.message);
  } finally {
    ig.busy = false;
    control.disabled = control.id === "ig-wake" && !ig.state?.connected;
  }
}

function igPostForm(id, endpoint, success, transform = igFormData) {
  const form = get(id);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const data = transform(form);
    if (id === "ig-connect") form.reset();
    igAction(event.submitter, async () => {
      await request(endpoint, data);
      if (id === "ig-connect") ig.replacingToken = false;
      if (id === "ig-lead") form.reset();
      await igLoad({ forms: id === "ig-settings" });
      igNote(success);
    }, id === "ig-connect" ? "Verifying the token with Meta…" : "");
  });
}

igPostForm("ig-connect", "/api/instagram/connect", "Publishing access verified for @dev_handyman. Token saved.");
get("ig-change-token").addEventListener("click", () => {
  ig.replacingToken = true;
  igRenderConnection();
  get("ig-connect").elements.token.focus();
});
get("ig-cancel-token").addEventListener("click", () => {
  ig.replacingToken = false;
  get("ig-connect").reset();
  igNote("");
  igRenderConnection();
  get("ig-change-token").focus();
});
igPostForm("ig-settings", "/api/instagram/settings", "Instagram schedule saved.");
igPostForm("ig-lead", "/api/instagram/lead", "Lead saved.", (form) => {
  const data = igFormData(form);
  return { ...data, post_id: data.post_id ? Number(data.post_id) : null, state: "New" };
});

get("ig-wake").addEventListener("click", (event) => igAction(event.currentTarget, async () => {
  const awake = !ig.state.awake;
  await request("/api/instagram/wake", { awake });
  await igLoad();
  igNote(awake ? "Instagram scheduler is awake." : "Instagram scheduler paused.");
}));

get("ig-ideas").addEventListener("submit", (event) => {
  event.preventDefault();
  igAction(event.submitter, async () => {
    const context = igFormData(event.target);
    const result = await request("/api/instagram/ideas", context);
    ig.context = context;
    ig.ideas = result.ideas;
    get("ig-idea-list").innerHTML = ig.ideas.map((idea, index) => `<div class="ig-idea">
      <strong>${escapeHTML(idea.topic)}</strong><p class="hint">${escapeHTML(idea.angle)}</p>
      <button type="button" data-ig-idea="${index}">Write Instagram draft</button>
    </div>`).join("");
    igNote(ig.ideas.length ? "Ideas ready." : "No new ideas came back. Try another service or reference.");
  }, "Generating Instagram ideas…");
});

get("ig-idea-list").addEventListener("click", (event) => {
  const button = event.target.closest("[data-ig-idea]");
  if (!button) return;
  const idea = ig.ideas[Number(button.dataset.igIdea)];
  igAction(button, async () => {
    const result = await request("/api/instagram/draft", { ...ig.context, ...idea });
    await igLoad();
    button.closest(".ig-idea").remove();
    get(`ig-post-${result.id}`)?.scrollIntoView({ block: "start" });
    igNote("Instagram draft saved.");
  }, "Writing the Instagram draft…");
});

get("ig-sample").addEventListener("click", (event) => igAction(event.currentTarget, async () => {
  const result = await request("/api/instagram/sample", {});
  await igLoad();
  get(`ig-post-${result.id}`)?.scrollIntoView({ block: "start" });
  igNote("Sample Reel is ready for review.");
}));

get("ig-posts").addEventListener("click", (event) => {
  if (event.target.closest("[data-ig-connect]")) get("ig-connect").elements.token.focus();
});

get("ig-posts").addEventListener("submit", (event) => {
  event.preventDefault();
  const button = event.submitter;
  const form = event.target;
  const action = button.value;
  const status = form.querySelector(".ig-action-status");
  if (status) status.textContent = action === "publish" ? "Uploading and publishing the approved Reel…" : "Saving…";
  igAction(button, async () => {
    const result = await request(`/api/instagram/post/${form.dataset.igPost}`, { ...igFormData(form), action });
    await igLoad();
    if (result.dry_run) { igNote('Dry run passed local checks. Meta quota was not checked.'); return; }
    const message = { save: "Caption saved.", approve: "Caption and video approved.",
      publish: "Instagram confirmed publication.", reopen: "Returned to draft.",
      reconcile: "Post status checked." }[action];
    igNote(message);
    const updated = get(`ig-post-${form.dataset.igPost}`)?.querySelector(".ig-action-status");
    if (updated) updated.textContent = message;
  }, action === "publish" ? "Uploading and publishing the approved Reel…" : "",
  (message) => { if (status) status.textContent = message; });
});

get("ig-posts").addEventListener("change", (event) => {
  const input = event.target;
  if (!input.matches("[data-ig-upload]") || !input.files.length) return;
  const file = input.files[0];
  igAction(input, async () => {
    const postId = input.form.dataset.igPost;
    const caption = input.form.elements.caption.value;
    if (caption !== ig.state.posts.find((post) => post.id === Number(postId)).caption) {
      await request(`/api/instagram/post/${postId}`, { action: "save", caption });
    }
    const response = await fetch(`/api/instagram/upload/${postId}`, {
      method: "POST", headers: { "Content-Type": "video/mp4" }, body: file,
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Could not attach the video.");
    await igLoad();
    igNote("Video attached. Review it before approving.");
  }, "Copying your video into the local queue…");
});

get("ig-leads").addEventListener("change", (event) => {
  const select = event.target.closest("[data-ig-lead]");
  if (!select) return;
  igAction(select, async () => {
    await request("/api/instagram/lead", { id: Number(select.dataset.igLead), state: select.value });
    await igLoad();
    igNote("Lead stage updated.");
  });
});

if (!localFile) igLoad({ forms: true }).catch((error) => igNote(error.message, true));
if (!localFile) setInterval(() => {
  if (!ig.busy && !get("instagram").hidden && !get("ig-posts").contains(document.activeElement)) {
    igLoad().catch(() => {});
  }
}, 15000);

var labAudioTracks = [];
function renderLabAudio() {
  get('lab-audio-results').innerHTML = labAudioTracks.map(track => `<article><strong>${escapeHTML(track.title)}</strong> · ${escapeHTML(track.artist)} · ${track.duration_seconds === undefined ? 'Duration unavailable' : track.duration_seconds + ' seconds'} ${track.preview ? `<a href="${escapeHTML(track.preview)}" target="_blank" rel="noopener noreferrer">Preview</a>` : ''}<p>Track ID · ${escapeHTML(track.id)}</p></article>`).join('') || '<p>No tracks returned.</p>';
}
get('lab-audio').addEventListener('submit', async event => {
  event.preventDefault();
  const button = event.submitter;
  button.disabled = true;
  try {
    const result = await request('/api/instagram/audio', {...igFormData(event.target), audio_type:'music'});
    labAudioTracks = result.tracks;
    renderLabAudio();
    igRenderPosts();
    get('lab-audio-note').textContent = 'Catalog loaded. Choose audio on a draft before approval.';
  } catch (error) { get('lab-audio-note').textContent = error.message; }
  finally { button.disabled = false; }
});
