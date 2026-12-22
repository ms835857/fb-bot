const api = '/api/next-haul';
const draftForm = document.querySelector('#draft-form');
const mediaForm = document.querySelector('#media-form');
const controlForm = document.querySelector('#control-form');
const metaForm = document.querySelector('#meta-form');
const publishingForm = document.querySelector('#publishing-form');
const pilotForm = document.querySelector('#pilot-form');
const scheduleForm = document.querySelector('#schedule-form');
const photoStage = document.querySelector('#photo-stage');
const photoForm = document.querySelector('#photo-form');
const reelStage = document.querySelector('#reel-stage');
const reelForm = document.querySelector('#reel-form');
const recheck = document.querySelector('#meta-recheck');
const status = document.querySelector('#status');
const desktopLinks = [...document.querySelectorAll('.sidebar nav a')];
const mobileNav = document.querySelector('#mobile-navigation');
const mobileLinks = desktopLinks.map(link => link.cloneNode(true));
document.querySelector('#mobile-nav-links').append(...mobileLinks);
const navigation = [...desktopLinks, ...mobileLinks];
const railButton = document.querySelector('#sidebar-toggle');
const railTooltip = document.querySelector('#rail-tooltip');
const narrowWindow = window.matchMedia('(width < 660px)');
const views = new Map([...document.querySelectorAll('[data-view]')].map(view => [view.id, view]));
const mediaType = document.querySelector('#media-type');
const mediaSearch = document.querySelector('#media-search');
const mediaPreview = document.querySelector('#media-preview');
const mediaPreviewContent = document.querySelector('#media-preview-content');
let previewAsset = null;
const filters = [...document.querySelectorAll('[data-filter]')];
const clock = document.querySelector('#clock');
const timeFormat = new Intl.DateTimeFormat('en', {
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: 'Asia/Karachi'
});
const historyFormat = new Intl.DateTimeFormat('en', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Karachi'
});
let editing = null;
let snapshot = null;
let filter = 'review';
let pageIndex = 0;
let queueEntries = [];
let allQueueEntries = [];
const batchSelection = new Map();
const batchDialog = document.querySelector('#batch-dialog');
const batchContent = document.querySelector('#batch-content');
let batchBusy = false;
let selectedDraft = null;
let reviewIndex = 0;
const pageSize = 9;
const monthSelect = document.querySelector('#queue-month');
const queueSearch = document.querySelector('#queue-search');
const review = document.querySelector('#post-review');
const reviewContent = document.querySelector('#post-review-content');
const reviewClose = document.querySelector('#post-review-close');
const pktDate = new Intl.DateTimeFormat('en', {
  year: 'numeric', month: '2-digit', day: '2-digit', timeZone: 'Asia/Karachi'
});
const monthName = new Intl.DateTimeFormat('en', {month: 'long', year: 'numeric', timeZone: 'UTC'});
const dayName = new Intl.DateTimeFormat('en', {month: 'short', day: 'numeric', timeZone: 'UTC'});
let statusTimer;
let metaLoaded = false;

async function request(path, options) {
  const response = await fetch(api + path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'The workspace could not complete this action.');
  return data;
}

function post(path, data) {
  return request(path, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(data)
  });
}

function element(tag, text = '', className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

function fillList(selector, records, empty, item) {
  const list = document.querySelector(selector);
  list.replaceChildren(...(records.length ? records.map(item) : [empty]));
}

function emptyRecord(icon, title, detail = '') {
  const row = element('li', '', 'empty');
  const glyph = element('span', icon, 'tile-icon');
  glyph.setAttribute('aria-hidden', 'true');
  row.append(glyph, element('strong', title));
  if (detail) row.append(element('p', detail));
  return row;
}

function showStatus(message, error = false) {
  clearTimeout(statusTimer);
  status.hidden = false;
  status.textContent = message;
  status.classList.toggle('error', error);
  if (!error) statusTimer = setTimeout(() => { status.hidden = true; }, 4500);
}

function mediaTile(asset) {
  if (asset.mime.startsWith('image/')) {
    const image = element('img');
    image.src = api + '/assets/' + asset.id;
    image.alt = '';
    image.loading = 'lazy';
    return image;
  }
  const icon = element('span', '▶', 'tile-icon');
  icon.setAttribute('aria-hidden', 'true');
  return icon;
}

function updateComposer() {
  const count = draftForm.elements.caption.value.length.toLocaleString('en');
  document.querySelector('#caption-count').textContent = count + ' / 4,000';
  document.querySelector('#composer-title').textContent = editing ? 'Edit draft' : 'Compose a draft';
  const attachment = snapshot?.assets.find(asset => asset.id === draftForm.elements.asset_id.value);
  const preview = document.querySelector('#attachment-preview');
  preview.hidden = !attachment;
  preview.className = 'attachment';
  preview.replaceChildren(...(attachment ? [mediaTile(attachment), element('span', attachment.name)] : []));
}

function cancelEdit() {
  editing = null;
  draftForm.reset();
  document.querySelector('#draft-submit').textContent = 'Save draft';
  document.querySelector('#cancel-edit').hidden = true;
  updateComposer();
}

function focusComposer() {
  if (location.hash !== '#drafts') history.pushState(null, '', '#drafts');
  updateNavigation();
  draftForm.elements.title.focus({preventScroll: true});
}

function editDraft(draft) {
  editing = draft;
  draftForm.elements.title.value = draft.title;
  draftForm.elements.caption.value = draft.caption;
  draftForm.elements.asset_id.value = draft.asset_id || '';
  draftForm.elements.planned_on.value = draft.planned_on || '';
  document.querySelector('#draft-submit').textContent = 'Save changes';
  document.querySelector('#cancel-edit').hidden = false;
  updateComposer();
  focusComposer();
}

async function run(task, message, button) {
  if (button) button.disabled = true;
  try {
    await task();
    await refresh();
    showStatus(message);
  } catch (error) {
    showStatus(error.message, true);
  } finally {
    if (button) button.disabled = false;
  }
}

function action(label, handler) {
  const button = element('button', label);
  button.type = 'button';
  button.addEventListener('click', () => handler(button));
  return button;
}

const queueLabels = {
  ready: 'Approved for publishing',
  scheduled: 'Scheduled',
  verified: 'Published',
  accepted: 'Meta verification pending',
  sending: 'Check Business Suite before retrying',
  starting: 'Reel upload outcome unknown',
  initialized: 'Reel upload can continue',
  uploading: 'Check Reel upload',
  uploaded: 'Reel ready to finish publishing',
  finishing: 'Check Reel publication',
  processing: 'Meta is processing the Reel',
  needs_review: 'Needs attention'
};

function queueCategory(draft, publication) {
  if (!publication) return draft.approved_hash ? 'approved' : 'review';
  if (publication.issue) return 'attention';
  return {ready: 'approved', scheduled: 'scheduled', verified: 'published'}[publication.status] || 'attention';
}

function queueAction(id, verb) {
  return async () => {
    try {
      await post('/queue/action', {id, action: verb, confirmed: verb === 'submit'});
    } catch (error) {
      await refresh();
      throw error;
    }
  };
}

function checkbox(text) {
  const label = element('label', '', 'check');
  const input = element('input');
  input.type = 'checkbox';
  input.required = true;
  label.append(input, document.createTextNode(text));
  return {label, input};
}

function stageForm(draft) {
  const asset = snapshot.assets.find(item => item.id === draft.asset_id);
  const video = asset?.mime === 'video/mp4';
  const page = snapshot.meta;
  const form = element('form', '', 'queue-approval');
  const timing = element('select');
  timing.append(new Option('Publish when submitted', 'now'));
  if (!video) timing.append(new Option('Schedule on Meta', 'schedule'));
  const timingLabel = element('label', 'Timing');
  timingLabel.append(timing);
  const date = element('input');
  date.type = 'datetime-local';
  const dateLabel = element('label', 'Publish date and time (PKT)');
  dateLabel.hidden = true;
  dateLabel.append(date);
  timing.addEventListener('change', () => {
    dateLabel.hidden = timing.value !== 'schedule';
    date.required = !dateLabel.hidden;
  });
  const approve = checkbox('I approve this exact caption and timing for the NextHaul Facebook Page.');
  form.append(element('strong', page.page_name + ' · ' + page.page_id));
  if (asset?.public_credit) form.append(element('p', asset.public_credit, 'connection-help'));
  if (draft.planned_on) form.append(element('small', 'Planned for ' + dayName.format(new Date(draft.planned_on))));
  const rights = checkbox('I have permission to use this media.');
  form.append(timingLabel, dateLabel, approve.label);
  if (asset) form.append(rights.label);
  const submit = element('button', 'Approve for publishing', 'primary');
  submit.type = 'submit';
  form.append(submit);
  form.addEventListener('submit', event => {
    event.preventDefault();
    run(() => post('/queue/stage', {
      draft_id: draft.id, revision: draft.revision, page_id: page.page_id, version: page.version,
      scheduled_local: timing.value === 'schedule' ? date.value : null,
      confirmed: approve.input.checked, rights_confirmed: rights.input.checked
    }), 'Queue approval saved. Submit it when ready.', event.submitter);
  });
  return form;
}

function publicationDetails(row, publication) {
  const {scheduled_at: scheduled, status: state, permalink, source, kind, id} = publication;
  const timing = scheduled ? historyFormat.format(scheduled * 1000) + ' PKT' : 'Immediate';
  const format = {text: 'Text', photo: 'Photo', reel: 'Reel'}[kind];
  row.append(element('small', [format, timing, source ? 'Pilot history' : null].filter(Boolean).join(' · ')));
  const recovery = {
    reauthorize: 'Reauthorize the saved publishing connection. Then check any existing submission in Meta.',
    permissions: 'Check the NextHaul app’s Page permissions. Then check any existing submission in Meta.',
    unknown_submission: 'Search Business Suite for this caption and time. This item is locked against another send.',
    verification_pending: 'Check Meta status again. The app will look up the existing submission.',
    preflight: 'Review the publishing controls, timing, saved connection, or attachment before submitting.'
  }[publication.issue];
  if (recovery) row.append(element('small', recovery + ' · ' + historyFormat.format(publication.observed_at * 1000) + ' PKT'));
  if (['sending', 'starting'].includes(state)) {
    const suite = element('a', 'Open Meta Business Suite', 'button');
    suite.href = 'https://business.facebook.com/';
    suite.target = '_blank';
    suite.rel = 'noopener noreferrer';
    row.append(suite);
  }
  const actions = element('div', '', 'actions');
  if (permalink) {
    const link = element('a', 'Open on Facebook', 'button');
    link.href = permalink;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    actions.append(link);
  }
  if (!source) {
    if (['ready', 'initialized', 'uploaded'].includes(state)) {
      const controls = snapshot.controls;
      const health = snapshot.operations?.health.status;
      const canSubmit = Boolean(snapshot.publishing && !['reauthorize', 'restricted'].includes(health)
        && !controls.paused && !controls.dry_run);
      const label = state !== 'ready' ? 'Continue Reel' : scheduled ? 'Submit schedule to Meta' : 'Publish to NextHaul';
      const submit = action(label, button => run(queueAction(id, 'submit'), 'NextHaul queue updated.', button));
      submit.disabled = !canSubmit;
      actions.append(submit);
      if (!canSubmit) row.append(element('small', 'Use the saved publishing connection and turn off pause and dry runs to submit.'));
    }
    if (state === 'ready') {
      actions.append(action('Remove queue approval', button =>
        run(queueAction(id, 'withdraw'), 'Queue approval removed.', button)));
    }
    if (['scheduled', 'accepted', 'uploading', 'finishing', 'processing'].includes(state)) {
      actions.append(action('Check Meta status', button =>
        run(queueAction(id, 'check'), 'Meta status checked.', button)));
    }
  }
  row.append(actions);
}

function queueEntry(draft, publications) {
  const publication = publications[0];
  const asset = snapshot.assets.find(item => item.id === (publication?.asset_id ?? draft.asset_id));
  const scheduled = publication?.scheduled_at;
  let date = draft.planned_on || '';
  if (scheduled) {
    const parts = Object.fromEntries(pktDate.formatToParts(scheduled * 1000).map(({type, value}) => [type, value]));
    date = [parts.year, parts.month, parts.day].join('-');
  }
  const credit = asset?.public_credit;
  const separatedCredit = credit && publication?.caption === draft.caption + '\n\n' + credit;
  const caption = separatedCredit ? draft.caption : (publication?.caption ?? draft.caption);
  return {
    draft, publications, asset, date, caption, scheduled,
    month: date ? date.slice(0, 7) : 'undated',
    category: queueCategory(draft, publication),
    label: publication ? queueLabels[publication.status] : (draft.approved_hash ? 'Approved locally' : 'Needs review')
  };
}

function entryDate(entry) {
  if (entry.scheduled) return historyFormat.format(entry.scheduled * 1000) + ' PKT';
  return entry.date ? 'Planned ' + dayName.format(new Date(entry.date)) : 'No date';
}

function entryMedia(asset, preview) {
  if (!asset) return element('div', 'Text post', 'queue-media queue-media-text');
  const video = asset.mime === 'video/mp4';
  if (video && !preview) return element('div', '▶  Reel', 'queue-media queue-media-text');
  const media = element(video ? 'video' : 'img', '', preview ? 'review-media' : 'queue-media');
  media.src = api + '/assets/' + asset.id;
  if (video) {
    media.controls = true;
    media.playsInline = true;
    media.preload = 'metadata';
  } else {
    media.alt = preview ? asset.name : '';
    if (!preview) media.loading = 'lazy';
  }
  return media;
}

function statusTag(entry) {
  return element('span', entry.label,
    ['review', 'attention'].includes(entry.category) ? 'tag' : 'tag approved');
}

function renderCard(entry) {
  const {draft, asset, caption, category} = entry;
  const row = element('li', '', 'queue-card');
  const button = element('button', '', 'queue-card-button');
  button.type = 'button';
  button.dataset.draftId = draft.id;
  button.setAttribute('aria-label', 'Open draft ' + draft.id + ', ' + draft.title + ', ' + entry.label + ', ' + entryDate(entry));
  button.addEventListener('click', () => openReview(draft.id));
  const body = element('div', '', 'queue-card-body');
  const meta = element('span', '#' + draft.id + ' · ' + entryDate(entry), 'queue-card-meta');
  body.append(meta, element('strong', draft.title, 'queue-card-title'),
    element('span', caption, 'queue-card-caption'), statusTag(entry));
  button.append(entryMedia(asset, false), body);
  row.dataset.category = category;
  if (batchEligible(entry)) {
    const select = element('input', '', 'queue-card-select');
    select.type = 'checkbox';
    select.checked = batchSelection.has(draft.id);
    select.dataset.draftId = draft.id;
    select.setAttribute('aria-label', 'Select draft #' + draft.id + ' ' + draft.title);
    select.addEventListener('change', () => {
      if (select.checked && batchSelection.size >= 75) {
        select.checked = false;
        showStatus('Select up to 75 posts at a time.', true);
        return;
      }
      if (select.checked) batchSelection.set(draft.id, draft.revision);
      else batchSelection.delete(draft.id);
      renderBatchToolbar();
    });
    row.append(select);
  }
  row.append(button);
  return row;
}

function moveReview(direction) {
  const next = queueEntries[reviewIndex + direction];
  if (!next) return;
  openReview(next.draft.id);
  const nav = document.querySelector(direction < 0 ? '#post-review-prev' : '#post-review-next');
  if (!nav.disabled) nav.focus({preventScroll: true});
}

function openReview(id) {
  const index = queueEntries.findIndex(entry => entry.draft.id === id);
  if (index < 0) return;
  selectedDraft = id;
  reviewIndex = index;
  renderReview(queueEntries[index]);
  if (!review.open) review.showModal();
  review.scrollTop = 0;
  reviewContent.scrollTop = 0;
  reviewClose.focus({preventScroll: true});
}

function renderReview(entry) {
  const {draft, publications, asset, caption} = entry;
  document.querySelector('#post-review-title').textContent = draft.title;
  document.querySelector('#post-review-position').textContent = (reviewIndex + 1) + ' / ' + queueEntries.length;
  document.querySelector('#post-review-prev').disabled = reviewIndex === 0;
  document.querySelector('#post-review-next').disabled = reviewIndex >= queueEntries.length - 1;
  const meta = element('div', '', 'review-meta');
  meta.append(element('span', 'Draft #' + draft.id + ' · ' + entryDate(entry)), statusTag(entry));
  const workspace = element('div', '', asset ? 'review-workspace' : 'review-workspace text-only');
  const info = element('div', '', 'review-info');
  if (asset) {
    const visual = element('div', '', 'review-visual');
    visual.append(entryMedia(asset, true));
    workspace.append(visual);
  }
  info.append(meta, element('p', caption, 'caption'));
  workspace.append(info);
  reviewContent.replaceChildren(workspace);
  if (asset?.public_credit && (!publications.length || publications[0].caption === caption + '\n\n' + asset.public_credit)) {
    const detail = element('details');
    detail.append(element('summary', 'Photo credit included when published'), element('small', asset.public_credit));
    info.append(detail);
  }
  if (publications.length) {
    for (const item of publications) publicationDetails(info, item);
    return;
  }

  const actions = element('div', '', 'actions');
  const change = (label, verb, message) => action(label, button =>
    run(() => post('/drafts/' + draft.id, {action: verb, revision: draft.revision}), message, button));
  actions.append(action('Edit draft', () => {
    review.close();
    editDraft(draft);
  }));
  if (draft.approved_hash) {
    actions.append(change('Reopen', 'reopen', 'Draft returned to review.'));
    if (snapshot.controls.dry_run) actions.append(change('Run dry check', 'simulate', 'Local dry run recorded.'));
    const stage = action('Set up publishing', button => {
      const form = stageForm(draft);
      info.append(form);
      button.disabled = true;
      form.querySelector('select').focus();
    });
    stage.disabled = !snapshot.meta.verified_at;
    actions.append(stage);
  } else {
    const approve = change('Approve draft', 'approve', 'Draft approved locally.');
    approve.classList.add('primary');
    actions.append(approve);
  }
  info.append(actions);
}

function renderQueue() {
  if (!snapshot) return;
  const {jobs, history} = snapshot.publication_queue;
  const publications = new Map();
  for (const publication of [...jobs, ...history]) {
    if (!publications.has(publication.draft_id)) publications.set(publication.draft_id, []);
    publications.get(publication.draft_id).push(publication);
  }
  const entries = snapshot.drafts.map(draft => queueEntry(draft, publications.get(draft.id) || []));
  allQueueEntries = entries;
  for (const [id, revision] of batchSelection) {
    const entry = entries.find(entry => entry.draft.id === id);
    if (!entry || entry.draft.revision !== revision || !batchEligible(entry)) batchSelection.delete(id);
  }
  const months = [...new Set(entries.map(entry => entry.month))].sort();
  const month = monthSelect.value;
  monthSelect.replaceChildren(new Option('All months', 'all'), ...months.map(value =>
    new Option(value === 'undated' ? 'Undated' : monthName.format(new Date(value + '-01')), value)));
  monthSelect.value = months.includes(month) ? month : 'all';
  const query = queueSearch.value.trim().toLowerCase();
  queueEntries = entries.filter(entry =>
    (filter === 'all' || entry.category === filter) &&
    (monthSelect.value === 'all' || entry.month === monthSelect.value) &&
    (!query || ('#' + entry.draft.id + ' ' + entry.draft.title + ' ' + entry.caption).toLowerCase().includes(query)));
  queueEntries.sort((a, b) => {
    if (a.date && b.date) return (filter === 'published' ? b.date.localeCompare(a.date) : a.date.localeCompare(b.date))
      || a.draft.id - b.draft.id;
    return Number(Boolean(b.date)) - Number(Boolean(a.date)) || b.draft.id - a.draft.id;
  });

  const lastPage = Math.max(0, Math.ceil(queueEntries.length / pageSize) - 1);
  if (review.open) {
    const index = queueEntries.findIndex(entry => entry.draft.id === selectedDraft);
    if (!queueEntries.length) review.close();
    else {
      reviewIndex = index < 0 ? Math.min(reviewIndex, queueEntries.length - 1) : index;
      selectedDraft = queueEntries[reviewIndex].draft.id;
      pageIndex = Math.floor(reviewIndex / pageSize);
      renderReview(queueEntries[reviewIndex]);
      if (index < 0) {
        review.scrollTop = 0;
        reviewContent.scrollTop = 0;
        reviewClose.focus({preventScroll: true});
      }
    }
  }
  pageIndex = Math.min(lastPage, pageIndex);
  const start = pageIndex * pageSize;
  const end = Math.min(start + pageSize, queueEntries.length);
  const empty = emptyRecord('≡', entries.length ? 'No matching posts.' : 'No drafts yet.',
    entries.length ? 'Try a different month, status, or search.' : 'Save a draft to start reviewing posts.');
  fillList('#draft-list', queueEntries.slice(start, end), empty, renderCard);
  document.querySelector('#queue-range').textContent = queueEntries.length
    ? 'Showing ' + (start + 1) + '–' + end + ' of ' + queueEntries.length + ' posts' : '0 posts';
  document.querySelector('#queue-pagination').hidden = lastPage === 0;
  document.querySelector('#queue-page').textContent = 'Page ' + (pageIndex + 1) + ' of ' + (lastPage + 1);
  document.querySelector('#queue-prev').disabled = pageIndex === 0;
  document.querySelector('#queue-next').disabled = pageIndex === lastPage;
  renderBatchToolbar();
}

function batchEligible(entry) {
  if (filter === 'review') return entry.category === 'review';
  if (filter !== 'approved' || entry.category !== 'approved') return false;
  const job = entry.publications[0];
  return job ? job.status === 'ready' && Boolean(job.scheduled_at) :
    !entry.asset || (['image/jpeg', 'image/png'].includes(entry.asset.mime) && entry.asset.bytes <= 10000000);
}

function selectedEntries() {
  return allQueueEntries.filter(entry => batchSelection.has(entry.draft.id)).sort((a, b) =>
    (a.date || '9999').localeCompare(b.date || '9999') || a.draft.id - b.draft.id);
}

function readyToSubmit() {
  const {publishing, operations, controls} = snapshot;
  return Boolean(publishing && !controls.paused && !controls.dry_run &&
    !['reauthorize', 'restricted'].includes(operations?.health.status));
}

function renderBatchToolbar() {
  const entries = selectedEntries();
  const eligible = queueEntries.some(batchEligible);
  const mode = filter === 'review' || filter === 'approved';
  document.querySelector('#batch-toolbar').hidden = !mode || !entries.length;
  document.querySelector('#batch-select').hidden = !mode || !eligible;
  document.querySelector('#batch-clear').hidden = !entries.length;
  document.querySelector('#batch-count').textContent = entries.length ? entries.length + ' selected' : '';
  document.querySelector('#batch-approve').hidden = !entries.length || filter !== 'review';
  const plans = filter === 'approved' && entries.some(entry => !entry.publications.length);
  const schedules = filter === 'approved' && entries.some(entry => entry.publications.length);
  const plan = document.querySelector('#batch-plan');
  plan.hidden = !plans;
  plan.disabled = schedules || !snapshot.meta.verified_at;
  const submit = document.querySelector('#batch-submit');
  submit.hidden = !schedules;
  submit.disabled = plans || !readyToSubmit();
  if (plans && schedules) document.querySelector('#batch-count').textContent += ' · Choose drafts or saved schedules';
  else if (schedules && submit.disabled) document.querySelector('#batch-count').textContent +=
    ' · Enable publishing to submit to Meta';
}

function batchItem(entry) {
  return {draft_id: entry.draft.id, revision: batchSelection.get(entry.draft.id)};
}

function pktDay(timestamp) {
  const parts = Object.fromEntries(pktDate.formatToParts(timestamp).map(({type, value}) => [type, value]));
  return [parts.year, parts.month, parts.day].join('-');
}

function nextDay(day) {
  const date = new Date(day + 'T12:00:00Z');
  date.setUTCDate(date.getUTCDate() + 1);
  return date.toISOString().slice(0, 10);
}

function showBatchDialog(title, content) {
  document.querySelector('#batch-title').textContent = title;
  batchContent.replaceChildren(content);
  batchDialog.showModal();
}

function slotPreview(list, entries, formatWhen) {
  list.replaceChildren(...entries.map((entry, index) => {
    const item = element('li');
    item.append(element('strong', '#' + entry.draft.id + ' · ' + entry.draft.title),
      element('small', formatWhen(entry, index)));
    return item;
  }));
}

function showBatchPlan() {
  const entries = selectedEntries();
  const occupied = new Set(allQueueEntries.flatMap(entry => entry.publications)
    .filter(publication => publication.scheduled_at).map(publication => pktDay(publication.scheduled_at * 1000)));
  const today = pktDay(Date.now());
  const form = element('form');
  const date = element('input');
  date.type = 'date';
  date.required = true;
  date.min = today;
  date.value = entries[0].date && entries[0].date >= today ? entries[0].date : nextDay(today);
  const time = element('input');
  time.type = 'time';
  time.required = true;
  time.value = '21:00';
  const dateLabel = element('label', 'First day');
  const timeLabel = element('label', 'Daily time (PKT)');
  dateLabel.append(date);
  timeLabel.append(time);
  const dates = element('div', '', 'batch-dates');
  dates.append(dateLabel, timeLabel);
  const preview = element('ol', '', 'batch-slots');
  const approval = checkbox('Approve these dates and captions for the NextHaul Facebook Page.');
  const rights = checkbox('I have permission to use the attached photos.');
  const submit = element('button', 'Save schedule plan', 'primary');
  submit.type = 'submit';
  const guidance = element('p', '', 'connection-help');
  const hasCredits = entries.some(entry => entry.asset?.public_credit);
  form.append(dates, guidance, preview, approval.label);
  if (entries.some(entry => entry.asset)) form.append(rights.label);
  form.append(submit);

  function plan() {
    let day = date.value;
    if (!day || !time.value || !date.validity.valid) return [];
    return entries.map(entry => {
      while (occupied.has(day)) day = nextDay(day);
      const item = {...batchItem(entry), scheduled_local: day + 'T' + time.value};
      day = nextDay(day);
      return item;
    });
  }
  function updatePreview() {
    const items = plan();
    approval.input.checked = false;
    submit.disabled = !items.length;
    guidance.textContent = 'Dates with an existing scheduled post are skipped.' +
      (hasCredits ? ' Required photo credits will appear when the posts publish.' : '');
    const visible = items.length ? entries : [];
    slotPreview(preview, visible, (_entry, i) =>
      historyFormat.format(new Date(items[i].scheduled_local + ':00+05:00')) + ' PKT');
  }
  date.addEventListener('input', updatePreview);
  time.addEventListener('input', updatePreview);
  form.addEventListener('submit', event => {
    event.preventDefault();
    run(async () => {
      const page = snapshot.meta;
      await post('/queue/stage-batch', {items: plan(), confirmed: approval.input.checked,
        page_id: page.page_id, version: page.version, rights_confirmed: rights.input.checked});
      batchDialog.close();
    }, 'Schedule plan saved. Submit the selected schedules to Meta when ready.', event.submitter);
  });
  updatePreview();
  showBatchDialog('Plan daily schedule', form);
}

function showBatchSubmit() {
  const entries = selectedEntries();
  const form = element('form');
  const approval = checkbox('Submit these schedules to the NextHaul Facebook Page.');
  const submit = element('button', 'Submit schedules to Meta', 'primary');
  submit.type = 'submit';
  const progress = element('p', '', 'connection-help');
  progress.setAttribute('role', 'status');
  const slots = element('ol', '', 'batch-slots');
  slotPreview(slots, entries, entryDate);
  form.append(slots, approval.label, submit, progress);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (batchBusy || !approval.input.checked) return;
    batchBusy = true;
    submit.disabled = true;
    approval.input.disabled = true;
    document.querySelector('#batch-close').disabled = true;
    let confirmed = 0;
    try {
      for (const entry of entries) {
        progress.textContent = 'Submitting ' + (confirmed + 1) + ' of ' + entries.length + '…';
        await post('/queue/action', {id: entry.publications[0].id, action: 'submit', confirmed: true});
        batchSelection.delete(entry.draft.id);
        confirmed += 1;
      }
      batchDialog.close();
      showStatus('Meta confirmed ' + confirmed + ' schedules.');
    } catch (error) {
      progress.textContent = confirmed + ' confirmed. Batch stopped at draft #' +
        entries[confirmed].draft.id + '. ' + error.message;
    } finally {
      batchBusy = false;
      document.querySelector('#batch-close').disabled = false;
      try {
        await refresh();
      } catch (error) {
        showStatus(error.message, true);
      }
    }
  });
  showBatchDialog('Submit selected schedules', form);
}

function renderDraftCounts() {
  const pending = snapshot.drafts.filter(draft => !draft.delivery_status);
  const approvedCount = pending.filter(draft => draft.approved_hash).length;
  document.querySelector('#approved-count').textContent =
    approvedCount + snapshot.publication_queue.jobs.filter(job => job.status === 'ready').length;
  document.querySelector('#review-count').textContent = pending.length - approvedCount;
}

async function refresh() {
  snapshot = await request('');
  const {drafts, assets, controls, runs, meta, publishing, pilot, schedule_pilot: schedule} = snapshot;
  const attachment = draftForm.elements.asset_id;
  const selected = attachment.value;
  attachment.replaceChildren(new Option('No attachment', ''));
  for (const asset of assets) attachment.add(new Option(asset.name, asset.id));
  attachment.value = assets.some(asset => asset.id === selected) ? selected : '';
  controlForm.elements.paused.checked = Boolean(controls.paused);
  controlForm.elements.dry_run.checked = Boolean(controls.dry_run);
  document.querySelector('#publishing-status').textContent =
    controls.paused ? 'Publishing paused' : controls.dry_run ? 'Dry-run mode' : 'Ready for manual submission';
  renderPilot(pilot, controls);
  renderSchedule(schedule, controls);
  renderPhoto();
  renderReel();
  renderPublishing(meta, publishing);
  renderOperations(snapshot.operations);
  if (!metaLoaded || meta.page_id) {
    metaForm.elements.page_id.value = meta.page_id;
    metaForm.elements.page_id.readOnly = Boolean(meta.page_id);
  }
  if (!metaLoaded) metaForm.elements.version.value = meta.version;
  metaLoaded = true;
  document.querySelector('#meta-summary').hidden = !meta.verified_at;
  if (meta.verified_at) {
    document.querySelector('#meta-name').textContent = meta.page_name + ' · ' + meta.page_id;
    document.querySelector('#meta-verification').textContent =
      'Read-only · ' + meta.version + ' · Last verified ' + historyFormat.format(new Date(meta.verified_at)) + ' PKT';
  }
  document.querySelector('#connection-dot').classList.add('connected');
  document.querySelector('#connection-label').textContent = 'Local workspace';
  renderDraftCounts();
  document.querySelector('#run-count').textContent = runs.length;
  updateComposer();
  renderQueue();
  renderMedia();
  renderOverview();
  updateNavigation();
  fillList('#run-list', runs, emptyRecord('◷', 'No dry runs yet.'), record => {
    const title = drafts.find(draft => String(draft.id) === record.record_id)?.title || 'Draft #' + record.record_id;
    const row = element('li');
    row.append(element('strong', title), element('small', historyFormat.format(record.created_at * 1000) + ' PKT'));
    return row;
  });
}

function renderOperations(operations) {
  if (!operations) return;
  const {health, latest_backup: backup} = operations;
  const messages = {
    unchecked: 'Connection check pending.',
    reachable: 'Saved token reached the verified NextHaul Page.',
    reauthorize: 'Reauthorize the saved token in this panel using the same NextHaul Meta app.',
    restricted: 'Meta denied Page access. Check the app’s Page permissions before reconnecting.',
    unavailable: 'The connection check could not reach or verify the Page. Try again.',
    expiring: 'Token or data access expires within 7 days. Reauthorize before it expires.'
  };
  let message = messages[health.status] || '';
  if (health.status === 'expiring' && health.last_result === 'unavailable') message += ' The latest Page check could not verify access.';
  if (health.checked_at) message += ' Last checked ' + historyFormat.format(health.checked_at * 1000) + ' PKT.';
  document.querySelector('#publishing-health').textContent = message;
  document.querySelector('#backup-status').textContent = backup
    ? 'Latest verified backup ' + backup : 'Create a backup before changing or restoring the workspace.';
  document.querySelector('#backup-rehearse').hidden = !backup;
}

function renderPublishing(meta, connection) {
  publishingForm.hidden = !meta.verified_at;
  document.querySelector('#publishing-prerequisite').hidden = Boolean(meta.verified_at);
  document.querySelector('#publishing-summary').hidden = !connection;
  const stillValid = field => {
    const value = connection?.[field];
    return value && (value === '0' || Number(value) * 1000 > Date.now());
  };
  const usable = Boolean(connection && stillValid('expires_at') && stillValid('data_access_expires_at'));
  if (connection) {
    publishingForm.elements.app_id.value = connection.app_id;
    publishingForm.elements.app_id.readOnly = true;
    document.querySelector('#publishing-page').textContent = connection.page_name + ' · ' + connection.page_id;
    document.querySelector('#publishing-expiration').textContent = !usable
      ? 'Publishing connection needs reauthorization.'
      : connection.expires_at === '0' ? 'Meta did not set a token expiration.'
        : 'Token expires ' + historyFormat.format(new Date(Number(connection.expires_at) * 1000)) + ' PKT';
    const access = document.querySelector('#publishing-data-expiration');
    access.hidden = connection.data_access_expires_at === '0';
    access.textContent = access.hidden ? '' : 'Data access expires '
      + historyFormat.format(new Date(Number(connection.data_access_expires_at) * 1000)) + ' PKT';
    document.querySelector('#publishing-submit').textContent = 'Replace publishing connection';
  }
  for (const form of [pilotForm, scheduleForm, photoForm, reelForm]) {
    const input = form.elements.token;
    input.required = !usable;
    input.closest('label').hidden = usable;
    if (usable) input.value = '';
    form.querySelector('.saved-token-hint').hidden = !usable;
  }
}

function renderPilot(pilot, controls) {
  document.querySelector('#live-test').hidden = !pilot;
  document.querySelector('#live-nav').hidden = !pilot;
  if (!pilot) return;
  const label = {
    ready: controls.paused || controls.dry_run
      ? 'Save controls with pause and dry-run both off to run this test.'
      : 'Ready for a single send after Meta verifies the publishing permission.',
    sending: 'A send was attempted. Check the Page for the result before taking further action.',
    accepted: 'Meta accepted the post. You can verify it without sending again.',
    verified: 'Meta confirmed the post was published.'
  };
  document.querySelector('#pilot-status').textContent = label[pilot.status];
  document.querySelector('#pilot-caption').textContent = pilot.caption;
  const link = document.querySelector('#pilot-link');
  link.hidden = !pilot.permalink;
  if (pilot.permalink) link.href = pilot.permalink;
  pilotForm.hidden = pilot.status !== 'accepted' && (pilot.status !== 'ready' || controls.paused || controls.dry_run);
  document.querySelector('#pilot-submit').textContent =
    pilot.status === 'accepted' ? 'Verify existing post' : 'Verify permissions and publish once';
}

function renderSchedule(schedule, controls) {
  document.querySelector('#scheduled-test').hidden = !schedule;
  document.querySelector('#schedule-nav').hidden = !schedule;
  if (!schedule) return;
  const ready = schedule.status === 'ready';
  const check = schedule.status === 'accepted' || schedule.status === 'scheduled';
  const disabled = controls.paused || controls.dry_run;
  const labels = {
    ready: disabled ? 'Turn off pause and dry-run mode before scheduling the test.'
      : 'Review the caption and time for NextHaul. Meta will handle publication once the schedule is confirmed.',
    sending: 'A schedule was requested. Check Meta Business Suite before trying anything else.',
    accepted: 'Meta returned a post ID. Recheck the schedule before shutting down.',
    scheduled: 'Meta confirmed the schedule. You can turn off your PC before the scheduled time.',
    verified: 'Meta confirmed the post was published.'
  };
  document.querySelector('#schedule-status').textContent = labels[schedule.status];
  document.querySelector('#schedule-caption').textContent = schedule.caption;
  const details = document.querySelector('#schedule-details');
  details.hidden = ready;
  details.textContent = schedule.scheduled_local.replace('T', ' ') + ' PKT'
    + (schedule.remote_id ? ' · Meta post ID ' + schedule.remote_id : '');
  const link = document.querySelector('#schedule-link');
  link.hidden = !schedule.permalink;
  if (schedule.permalink) link.href = schedule.permalink;
  scheduleForm.hidden = !(check || (ready && !disabled));
  const timeInput = scheduleForm.elements.scheduled_local;
  document.querySelector('#schedule-time-label').hidden = !ready;
  timeInput.disabled = !ready;
  if (!timeInput.value) timeInput.value = schedule.scheduled_local;
  document.querySelector('#schedule-submit').textContent = ready ? 'Approve and schedule once' : 'Check Meta status';
}

function renderPhoto() {
  const {photo_pilot: photo, assets, drafts, controls} = snapshot;
  const eligible = new Set(assets.filter(asset =>
    ['image/jpeg', 'image/png'].includes(asset.mime) && asset.bytes <= 10_000_000).map(asset => asset.id));
  const approved = drafts.filter(draft => !draft.delivery_status && draft.approved_hash && eligible.has(draft.asset_id));
  const select = photoStage.elements.draft_id;
  const prior = select.value;
  select.replaceChildren(new Option('Choose a draft', ''), ...approved.map(draft => new Option(draft.title, draft.id)));
  select.value = approved.some(draft => String(draft.id) === prior) ? prior : '';
  photoStage.hidden = Boolean(photo && photo.status !== 'ready');
  photoStage.querySelector('button').disabled = !approved.length;
  document.querySelector('#photo-preview').hidden = !photo;
  const ready = photo?.status === 'ready';
  const allowed = ready && !controls.paused && !controls.dry_run;
  photoForm.hidden = !(allowed || ['accepted', 'scheduled'].includes(photo?.status));
  const confirmation = photoForm.elements.confirmed;
  confirmation.required = allowed;
  document.querySelector('#photo-confirm-label').hidden = !allowed;
  const status = {
    ready: allowed ? 'Review the image and caption before sending once to the verified Page.'
      : 'The draft is staged. Turn off pause and dry runs to publish.',
    sending: 'An upload was attempted. Check the Page before taking further action.',
    accepted: 'Meta accepted the upload. Check the published post without uploading again.',
    scheduled: 'Meta confirmed the photo schedule.',
    verified: 'Meta confirmed the photo post was published.'
  };
  document.querySelector('#photo-status').textContent = photo ? status[photo.status]
    : 'Choose an approved draft with one JPEG or PNG up to 10 MB.';
  if (!photo) return;
  document.querySelector('#photo-image').src = api + '/assets/' + photo.asset_id;
  document.querySelector('#photo-caption').textContent = photo.caption;
  const schedule = document.querySelector('#photo-scheduled-time');
  schedule.hidden = !photo.scheduled_at;
  if (photo.scheduled_at) schedule.textContent = historyFormat.format(photo.scheduled_at * 1000) + ' PKT';
  const link = document.querySelector('#photo-link');
  link.hidden = !photo.permalink;
  if (photo.permalink) link.href = photo.permalink;
  document.querySelector('#photo-submit').textContent = ready ? 'Publish photo once' : 'Check photo post';
}

function renderReel() {
  const {reel_pilot: reel, assets, drafts, controls} = snapshot;
  const eligible = new Set(assets.filter(asset => asset.mime === 'video/mp4').map(asset => asset.id));
  const approved = drafts.filter(draft => !draft.delivery_status && draft.approved_hash && eligible.has(draft.asset_id));
  const select = reelStage.elements.draft_id;
  const prior = select.value;
  select.replaceChildren(new Option('Choose a draft', ''), ...approved.map(draft => new Option(draft.title, draft.id)));
  select.value = approved.some(draft => String(draft.id) === prior) ? prior : '';
  reelStage.hidden = Boolean(reel && reel.status !== 'ready');
  reelStage.querySelector('button').disabled = !approved.length;
  const writable = ['ready', 'initialized', 'uploaded'].includes(reel?.status);
  const canPublish = writable && !controls.paused && !controls.dry_run;
  reelForm.hidden = !(canPublish || ['uploading', 'finishing', 'processing'].includes(reel?.status));
  document.querySelector('#reel-preview').hidden = !reel;
  const labels = {
    ready: 'Review the clip and caption before publishing to the verified Page.',
    starting: 'Meta did not confirm the start of the upload session. Inspect Business Suite before trying anything else.',
    initialized: 'Meta opened an upload session. Continue with the same Reel.',
    uploading: 'Check Meta’s upload status before continuing.',
    uploaded: 'Meta confirmed the video upload. Review and confirm to finish publishing.',
    finishing: 'A publish request was attempted. Check the result without sending again.',
    processing: 'Meta accepted the Reel. Processing or publication verification is pending.',
    needs_review: 'Meta reported a Reel error. Inspect Business Suite before trying another upload.',
    verified: 'Meta confirmed this Reel was published.'
  };
  document.querySelector('#reel-status').textContent = !reel ? 'Choose an approved draft with a 9:16 MP4.'
    : writable && !canPublish ? 'Turn off pause and dry runs to publish this Reel.' : labels[reel.status];
  if (!reel) return;
  const video = document.querySelector('#reel-video');
  const path = api + '/assets/' + reel.asset_id;
  if (video.getAttribute('src') !== path) video.src = path;
  document.querySelector('#reel-details').textContent = reel.spec;
  document.querySelector('#reel-caption').textContent = reel.caption;
  const link = document.querySelector('#reel-link');
  link.hidden = !reel.permalink;
  if (reel.permalink) link.href = reel.permalink;
  document.querySelector('#reel-confirm-label').hidden = !canPublish;
  reelForm.elements.confirmed.required = canPublish;
  document.querySelector('#reel-submit').textContent = canPublish
    ? (reel.status === 'ready' ? 'Publish Reel once' : 'Continue publishing this Reel')
    : 'Check Reel status';
}

function syncNavigationToggle() {
  const compact = document.documentElement.dataset.rail === 'compact';
  const modal = narrowWindow.matches;
  const expanded = modal ? mobileNav.open : !compact;
  const label = modal ? 'Open navigation' : (compact ? 'Expand navigation' : 'Collapse navigation');
  railButton.setAttribute('aria-label', label);
  railButton.setAttribute('aria-expanded', String(expanded));
  railButton.setAttribute('aria-controls', modal ? 'mobile-navigation' : 'sidebar-navigation');
  if (modal) railButton.setAttribute('aria-haspopup', 'dialog');
  else railButton.removeAttribute('aria-haspopup');
  railButton.querySelector('use').setAttribute('href', modal ? '#icon-menu' : '#icon-panel');
  railButton.title = label;
}

function setRail(compact, persist = false) {
  document.documentElement.dataset.rail = compact ? 'compact' : 'expanded';
  syncNavigationToggle();
  railTooltip.hidden = true;
  if (persist) {
    try {
      localStorage.setItem('next-haul-sidebar', compact ? 'compact' : 'expanded');
    } catch {
      // The control also works when this browser blocks preference storage.
    }
  }
}

function setupNavigationChrome() {
  try {
    setRail(localStorage.getItem('next-haul-sidebar') === 'compact');
  } catch {
    setRail(false);
  }
  railButton.addEventListener('click', () => {
    if (!narrowWindow.matches) {
      setRail(document.documentElement.dataset.rail !== 'compact', true);
      return;
    }
    mobileNav.showModal();
    syncNavigationToggle();
    mobileLinks.find(link => link.hasAttribute('aria-current'))?.focus();
  });

  function hideTooltip() { railTooltip.hidden = true; }
  for (const link of desktopLinks) {
    const showTooltip = () => {
      if (document.documentElement.dataset.rail !== 'compact' || narrowWindow.matches) return;
      const rect = link.getBoundingClientRect();
      railTooltip.textContent = link.querySelector('.nav-text').textContent;
      railTooltip.style.setProperty('--tooltip-y', (rect.top + rect.height / 2) + 'px');
      railTooltip.hidden = false;
    };
    link.addEventListener('pointerenter', showTooltip);
    link.addEventListener('pointerleave', hideTooltip);
    link.addEventListener('focus', showTooltip);
    link.addEventListener('blur', hideTooltip);
  }
  document.querySelector('#sidebar-navigation').addEventListener('scroll', hideTooltip);
  window.addEventListener('resize', hideTooltip);
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') hideTooltip();
  });

  document.querySelector('#mobile-nav-close').addEventListener('click', () => mobileNav.close());
  mobileNav.addEventListener('close', syncNavigationToggle);
  mobileNav.addEventListener('click', event => {
    if (event.target === mobileNav) {
      const {left, right, top, bottom} = mobileNav.getBoundingClientRect();
      if (event.clientX < left || event.clientX > right || event.clientY < top || event.clientY > bottom) {
        mobileNav.close();
      }
    }
  });
  for (const link of mobileLinks) link.addEventListener('click', () => mobileNav.close());
  narrowWindow.addEventListener('change', event => {
    if (!event.matches && mobileNav.open) mobileNav.close();
    syncNavigationToggle();
  });
}

function updateNavigation({focus = false} = {}) {
  let view = views.get(location.hash.slice(1)) || views.get('overview');
  if (view.hidden) view = views.get('operations');
  for (const section of views.values()) section.classList.toggle('view-active', section === view);
  const destination = view.classList.contains('operation-detail') ? '#operations' : '#' + view.id;
  for (const link of navigation) {
    if (link.hash === destination) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  document.querySelector('#current-view').textContent = view.dataset.view;
  if (focus) {
    view.tabIndex = -1;
    view.focus({preventScroll: true});
  }
}

function renderOverview() {
  const {jobs, history} = snapshot.publication_queue;
  const scheduled = [...jobs, ...history].filter(job => job.status === 'scheduled')
    .sort((a, b) => a.scheduled_at - b.scheduled_at);
  document.querySelector('#scheduled-count').textContent = scheduled.length;
  document.querySelector('#overview-media-count').textContent =
    snapshot.assets.length + (snapshot.assets.length === 1 ? ' file' : ' files');
  const connection = document.querySelector('#overview-connection');
  const health = snapshot.operations?.health.status;
  connection.textContent = ['reauthorize', 'restricted'].includes(health) ? 'Connection needs attention' :
    snapshot.publishing ? 'Publishing connection saved' : 'Connections and controls';
  fillList('#upcoming-list', scheduled.slice(0, 4), element('li', 'No posts scheduled.'), job => {
    const row = element('li');
    row.append(element('strong', job.title), element('small', historyFormat.format(job.scheduled_at * 1000) + ' PKT'));
    return row;
  });
}

function openMedia(asset) {
  previewAsset = asset;
  document.querySelector('#media-preview-title').textContent = asset.name;
  document.querySelector('#media-open-file').href = api + '/assets/' + asset.id;
  mediaPreviewContent.replaceChildren(entryMedia(asset, true), element('p', mediaInfo(asset)));
  mediaPreview.scrollTop = 0;
  mediaPreview.showModal();
}

function mediaInfo(asset) {
  return (asset.mime.startsWith('image/') ? 'Photo' : 'Video') + ' · ' +
    (asset.bytes >= 1048576 ? (asset.bytes / 1048576).toFixed(1) + ' MiB' : Math.ceil(asset.bytes / 1024) + ' KiB');
}

function renderMedia() {
  if (!snapshot) return;
  const query = mediaSearch.value.trim().toLowerCase();
  const type = mediaType.value;
  const assets = snapshot.assets.filter(asset =>
    (type === 'all' || asset.mime.startsWith(type + '/')) && (!query || asset.name.toLowerCase().includes(query)));
  document.querySelector('#media-count').textContent =
    assets.length === snapshot.assets.length
      ? assets.length + (assets.length === 1 ? ' file' : ' files')
      : assets.length + ' of ' + snapshot.assets.length + ' files';
  const empty = emptyRecord('▧', snapshot.assets.length ? 'No matching files.' : 'Your media library is empty.',
    snapshot.assets.length ? 'Try a different file type or search.' : 'Add an image or video to use it in a draft.');
  fillList('#asset-list', assets, empty, asset => {
    const row = element('li', '', 'media-card');
    const button = action('', () => openMedia(asset));
    button.className = 'queue-card-button';
    button.setAttribute('aria-label', 'Preview ' + asset.name);
    const detail = element('div', '', 'queue-card-body');
    detail.append(element('strong', asset.name), element('small', mediaInfo(asset), 'queue-card-meta'));
    button.append(entryMedia(asset, false), detail);
    row.append(button);
    return row;
  });
}

function updateClock() {
  const now = new Date();
  clock.dateTime = now.toISOString();
  clock.textContent = timeFormat.format(now) + ' PKT';
}

function selectFilter(value) {
  if (filter !== value) batchSelection.clear();
  filter = value;
  pageIndex = 0;
  for (const button of filters) button.setAttribute('aria-pressed', String(button.dataset.filter === value));
  renderQueue();
}

function resetQueuePage() {
  pageIndex = 0;
  document.querySelector('#queue-scroll').scrollTop = 0;
  renderQueue();
}

document.querySelector('#batch-select').addEventListener('click', () => {
  for (const entry of queueEntries.filter(batchEligible)) {
    if (batchSelection.size === 75) break;
    batchSelection.set(entry.draft.id, entry.draft.revision);
  }
  renderQueue();
});
document.querySelector('#batch-clear').addEventListener('click', () => {
  batchSelection.clear();
  renderQueue();
});
document.querySelector('#batch-approve').addEventListener('click', event => {
  run(() => post('/drafts/approve-batch', {items: selectedEntries().map(batchItem), confirmed: true}),
    'Selected drafts approved locally.', event.currentTarget);
});
document.querySelector('#batch-plan').addEventListener('click', showBatchPlan);
document.querySelector('#batch-submit').addEventListener('click', showBatchSubmit);
document.querySelector('#batch-close').addEventListener('click', () => batchDialog.close());
batchDialog.addEventListener('cancel', event => {
  if (batchBusy) event.preventDefault();
});

monthSelect.addEventListener('change', resetQueuePage);
queueSearch.addEventListener('input', resetQueuePage);
for (const [id, step] of [['#queue-prev', -1], ['#queue-next', 1]]) {
  document.querySelector(id).addEventListener('click', () => {
    pageIndex += step;
    renderQueue();
    document.querySelector('#queue-scroll').scrollTop = 0;
    document.querySelector('.queue-card-button')?.focus({preventScroll: true});
  });
}
reviewClose.addEventListener('click', () => review.close());
document.querySelector('#post-review-prev').addEventListener('click', () => moveReview(-1));
document.querySelector('#post-review-next').addEventListener('click', () => moveReview(1));
review.addEventListener('close', () => {
  if (!editing && selectedDraft !== null) {
    pageIndex = Math.floor(reviewIndex / pageSize);
    renderQueue();
    document.querySelector('.queue-card-button[data-draft-id="' + selectedDraft + '"]')?.focus({preventScroll: true});
  }
  selectedDraft = null;
  reviewContent.replaceChildren();
});

document.querySelector('#cancel-edit').addEventListener('click', cancelEdit);
document.querySelector('#new-draft').addEventListener('click', event => {
  event.preventDefault();
  focusComposer();
});
draftForm.elements.caption.addEventListener('input', updateComposer);
draftForm.elements.asset_id.addEventListener('change', updateComposer);
window.addEventListener('hashchange', () => updateNavigation({focus: true}));
document.querySelector('.skip-link').addEventListener('click', event => {
  event.preventDefault();
  document.querySelector('.view-active').focus();
});
for (const view of views.values()) {
  view.tabIndex = -1;
  if (view.classList.contains('operation-detail')) {
    const back = element('a', '‹ Operations', 'operation-back');
    back.href = '#operations';
    view.prepend(back);
  }
}
for (const filter of [mediaType, mediaSearch]) {
  filter.addEventListener('input', () => {
    document.querySelector('#media-scroll').scrollTop = 0;
    renderMedia();
  });
}
const uploadToggle = document.querySelector('#media-upload-toggle');
uploadToggle.addEventListener('click', () => {
  mediaForm.hidden = !mediaForm.hidden;
  uploadToggle.setAttribute('aria-expanded', String(!mediaForm.hidden));
  if (!mediaForm.hidden) mediaForm.elements.file.focus();
});
document.querySelector('#media-preview-close').addEventListener('click', () => mediaPreview.close());
mediaPreview.addEventListener('close', () => {
  mediaPreviewContent.replaceChildren();
  previewAsset = null;
});
document.querySelector('#media-use').addEventListener('click', () => {
  draftForm.elements.asset_id.value = previewAsset.id;
  updateComposer();
  mediaPreview.close();
  focusComposer();
});
for (const button of filters) {
  button.addEventListener('click', () => selectFilter(button.dataset.filter));
}
for (const metric of document.querySelectorAll('[data-show-drafts]')) {
  metric.addEventListener('click', () => selectFilter(metric.dataset.showDrafts));
}
setupNavigationChrome();
updateNavigation();
updateClock();
setInterval(updateClock, 15000);

draftForm.addEventListener('submit', event => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(draftForm));
  data.asset_id ||= null;
  const current = editing;
  run(async () => {
    if (current) {
      await post('/drafts/' + current.id, {...data, action: 'save', revision: current.revision});
    } else {
      await post('/drafts', data);
    }
    cancelEdit();
  }, current ? 'Changes saved. Review the draft again.' : 'Draft saved for review.', event.submitter);
});

mediaForm.addEventListener('submit', event => {
  event.preventDefault();
  const file = mediaForm.elements.file.files[0];
  if (!file) return;
  run(async () => {
    await request('/assets?name=' + encodeURIComponent(file.name), {
      method: 'POST', headers: {'Content-Type': file.type || 'application/octet-stream'}, body: file
    });
    mediaForm.reset();
    mediaForm.hidden = true;
    uploadToggle.setAttribute('aria-expanded', 'false');
    mediaSearch.value = '';
    mediaType.value = 'all';
    document.querySelector('#media-scroll').scrollTop = 0;
    uploadToggle.focus({preventScroll: true});
  }, 'Media is available in the library.', event.submitter);
});

controlForm.addEventListener('submit', event => {
  event.preventDefault();
  run(() => post('/controls', {
    paused: controlForm.elements.paused.checked,
    dry_run: controlForm.elements.dry_run.checked
  }), 'NextHaul publishing controls saved.', event.submitter);
});

metaForm.addEventListener('submit', event => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(metaForm));
  // Keep pasted credentials out of browser form restoration and status messages.
  metaForm.elements.token.value = '';
  run(() => post('/meta/connect', data), 'NextHaul verified in read-only mode.', event.submitter);
});

publishingForm.addEventListener('submit', event => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(publishingForm));
  publishingForm.elements.app_secret.value = '';
  publishingForm.elements.token.value = '';
  run(() => post('/meta/publishing', data), 'Publishing connection saved.', event.submitter);
});

document.querySelector('#publishing-health-check').addEventListener('click', event => {
  run(() => post('/meta/publishing-health', {}), 'NextHaul connection checked.', event.currentTarget);
});
document.querySelector('#backup-create').addEventListener('click', event => {
  run(() => post('/backup', {}), 'NextHaul backup created and verified.', event.currentTarget);
});
document.querySelector('#backup-rehearse').addEventListener('click', event => {
  run(() => post('/backup/rehearse', {backup_id: snapshot.operations.latest_backup}),
    'Restore tested in a temporary copy with publishing paused.', event.currentTarget);
});

recheck.addEventListener('click', () => {
  run(() => post('/meta/recheck', {}), 'NextHaul Page identity rechecked.', recheck);
});

pilotForm.addEventListener('submit', event => {
  event.preventDefault();
  const token = pilotForm.elements.token.value;
  pilotForm.elements.token.value = '';
  run(async () => {
    try {
      await post('/meta/text-test', {token});
    } catch (error) {
      await refresh();
      throw error;
    }
  }, 'NextHaul post verified.', event.submitter);
});

scheduleForm.addEventListener('submit', event => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(scheduleForm));
  scheduleForm.elements.token.value = '';
  run(async () => {
    try {
      await post('/meta/schedule-test', data);
    } catch (error) {
      await refresh();
      throw error;
    }
  }, 'Meta status checked.', event.submitter);
});

photoStage.addEventListener('submit', event => {
  event.preventDefault();
  const draft = snapshot.drafts.find(draft => String(draft.id) === photoStage.elements.draft_id.value);
  if (!draft) return;
  run(() => post('/meta/photo-test/stage', {draft_id: draft.id, revision: draft.revision}),
    'Photo staged for review.', event.submitter);
});

photoForm.addEventListener('submit', event => {
  event.preventDefault();
  const {draft_id, revision} = snapshot.photo_pilot;
  const {token, confirmed} = photoForm.elements;
  const data = {draft_id, revision, token: token.value, confirmed: confirmed.checked};
  token.value = '';
  confirmed.checked = false;
  run(async () => {
    try {
      await post('/meta/photo-test', data);
    } catch (error) {
      await refresh();
      throw error;
    }
  }, 'NextHaul photo post verified.', event.submitter);
});

reelStage.addEventListener('submit', event => {
  event.preventDefault();
  const draft = snapshot.drafts.find(draft => String(draft.id) === reelStage.elements.draft_id.value);
  if (!draft) return;
  run(() => post('/meta/reel-test/stage', {draft_id: draft.id, revision: draft.revision}),
    'Reel staged for review.', event.submitter);
});

reelForm.addEventListener('submit', event => {
  event.preventDefault();
  const {draft_id, revision} = snapshot.reel_pilot;
  const {token, confirmed} = reelForm.elements;
  const action = confirmed.required ? 'publish' : 'check';
  const data = {draft_id, revision, token: token.value, confirmed: confirmed.checked, action};
  token.value = '';
  confirmed.checked = false;
  run(async () => {
    try {
      await post('/meta/reel-test', data);
    } catch (error) {
      await refresh();
      throw error;
    }
  }, 'NextHaul Reel status checked.', event.submitter);
});

refresh().catch(error => {
  document.querySelector('#connection-label').textContent = 'Workspace unavailable';
  showStatus(error.message, true);
});

setInterval(async () => {
  if (!snapshot || document.hidden || review.open || batchDialog.open || editing) return;
  const hasPending = [snapshot.schedule_pilot?.status, snapshot.photo_pilot?.status,
    ...snapshot.publication_queue.jobs.map(job => job.status)].some(state =>
    ['accepted', 'scheduled', 'uploading', 'finishing', 'processing'].includes(state));
  if (!hasPending) return;
  try {
    const current = await request('');
    if (review.open || batchDialog.open || editing) return;
    if (current.schedule_pilot?.status !== snapshot.schedule_pilot?.status ||
        current.photo_pilot?.status !== snapshot.photo_pilot?.status ||
        JSON.stringify(current.publication_queue) !== JSON.stringify(snapshot.publication_queue)) {
      snapshot = current;
      renderSchedule(current.schedule_pilot, current.controls);
      renderPhoto();
      renderPublishing(current.meta, current.publishing);
      renderDraftCounts();
      renderOverview();
      renderQueue();
    }
  } catch {
    // The next update or a manual check can recover when the local app is available.
  }
}, 30000);
