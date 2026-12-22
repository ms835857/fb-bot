import React, {useState} from 'react';
import ContentLab from './content-lab.jsx';
import {Badge, Dialog, Empty, External, Panel, Status, SubmitForm, formatTime, readable, request, useAction, useResource} from './shared.jsx';

const labels = {review: 'Needs review', approved: 'Approved', pending: 'Pending group approval', published: 'Published', skipped: 'Skipped', page_scheduled: 'Scheduled on Facebook', page_check: 'Check Facebook'};

function Draft({draft, data, refresh}) {
  const action = useAction(refresh);
  const [destination, setDestination] = useState(String(draft.suggestion ?? 0));
  const [guided, setGuided] = useState(null);
  const [matches, setMatches] = useState(null);
  const [kit, setKit] = useState(null);
  const path = '/api/drafts/' + draft.id;
  const selectedGroup = data.groups.find(group => String(group.id) === destination);
  const isGroup = draft.destination?.includes('/groups/');
  const submit = (verb, values = {}, message) => action.run(() => request(path, {...values, action: verb}), message);
  const page = Boolean(draft.page_id);
  function copy(body) {
    return action.run(async () => navigator.clipboard.writeText(body), 'Copied to clipboard.');
  }
  return <article className="card">
    <header className="panel-heading">
      <div><h3>{draft.topic}</h3><p>{formatTime(draft.created)} PKT{draft.destination_label && ' · ' + draft.destination_label}</p></div>
      <Badge tone={draft.status === 'published' ? 'good' : draft.status === 'skipped' ? 'neutral' : ''}>{labels[draft.status] || readable(draft.status)}</Badge>
    </header>
    <Status {...action}/>
    {draft.status === 'review' ? <SubmitForm onSubmit={(values, verb) => submit(verb || 'save', {
      body: values.body, group: destination === 'page' ? 0 : Number(destination),
      ...(destination === 'page' ? {page_id: data.page.id} : {}),
    })}>
      {draft.reason && <p>{draft.reason}</p>}
      {draft.visual_prompt && <details><summary>Image and video prompt</summary><p className="post-body">{draft.visual_prompt}</p>
        <button type="button" disabled={action.busy} onClick={() => copy(draft.visual_prompt)}>Copy visual prompt</button></details>}
      <label>Post text<textarea name="body" rows="5" maxLength="4000" defaultValue={draft.body} required/></label>
      <label>Destination<select value={destination} onChange={event => setDestination(event.target.value)}>
        <option value="0">My profile</option>{data.groups.map(group => <option key={group.id} value={group.id}>{group.name}</option>)}
        {data.page?.id && <option value="page">{data.page.name} · Facebook Page</option>}
      </select></label>
      {selectedGroup && <p>{selectedGroup.rules}</p>}
      <div className="actions"><button className="primary" value="approve" disabled={action.busy}>Approve draft</button>
        <button value="save" disabled={action.busy}>Save edit</button><button value="skip" formNoValidate disabled={action.busy}>Skip</button></div>
    </SubmitForm> : <p className="post-body">{draft.body}</p>}
    {draft.status === 'approved' && <div className="actions">
      <button disabled={action.busy} onClick={() => copy(draft.body)}>Copy post</button>
      {isGroup && <button className="primary" disabled={action.busy} onClick={async () => {
        const result = await action.run(() => request('/api/facebook/guided-post/prepare', {draft_id: draft.id}), '');
        if (result && !result.dry_run) setGuided(result);
      }}>Launch Guided Post</button>}
      <External href={draft.destination} className="button">Open Facebook ↗</External>
      <button disabled={action.busy} onClick={() => submit('reopen')}>Return to review</button>
      {page && <button disabled={action.busy || !data.settings.automation_master} onClick={() => submit('page_publish', {}, 'Facebook Page request completed.')}>Publish to Page now</button>}
      {page && <a href="#calendar" className="button">Schedule in Calendar</a>}
    </div>}
    {!page && draft.status === 'approved' && <details><summary>Export publish kit</summary><SubmitForm onSubmit={async values => {
      const result = await submit('export_kit', values, 'Publish kit exported.');
      if (result) setKit(result);
    }}>
      <label>Absolute MP4 path (optional)<input name="video"/></label>
      <label>Absolute PNG cover path (optional)<input name="cover"/></label>
      <label>First comment (optional)<textarea name="first_comment"/></label>
      <button disabled={action.busy}>Export kit</button>
    </SubmitForm>{kit && <p className="post-body">{kit.directory}</p>}</details>}
    {!page && ['approved', 'pending'].includes(draft.status) && <SubmitForm onSubmit={(values, verb) => submit(verb || 'published', values, 'Publication record updated.')}>
      <label>Facebook post URL (optional)<input type="url" name="post_url" defaultValue={draft.post_url || ''} maxLength="800"/></label>
      <div className="actions"><button value="published" disabled={action.busy}>Mark published</button>
        {isGroup && draft.status === 'approved' && <button value="pending" disabled={action.busy}>Mark pending approval</button>}</div>
    </SubmitForm>}
    {page && draft.status === 'page_scheduled' && <button disabled={action.busy} onClick={() => submit('page_refresh')}>Check publication</button>}
    {page && draft.status === 'page_check' && <div className="actions">
      <button disabled={action.busy} onClick={async () => {
        const result = await submit('page_reconcile', {}, '');
        if (result) setMatches(result.candidates);
      }}>Find scheduled matches</button>
      {matches?.length === 0 && <p>No matching scheduled post found.</p>}
      {matches?.map(id => <button key={id} disabled={action.busy} onClick={() => submit('page_reconcile', {confirmed_id: id})}>Confirm Page post {id}</button>)}
      <button disabled={action.busy} onClick={() => submit('reopen')}>Return to review</button>
    </div>}
    {draft.status === 'published' && <External href={draft.post_url}>View post ↗</External>}
    {guided && <Dialog label="Finish in Facebook" onClose={() => setGuided(null)}>
      <p>{guided.group} · {guided.rules}</p>
      {guided.warnings?.length > 0 && <p>{guided.warnings.join(' ')}</p>}
      <p>Paste the approved text into Facebook, attach your media, and submit the post there.</p>
      <Status {...action}/>
      <label>Approved post text<textarea readOnly value={guided.body} rows="6"/></label>
      <button type="button" onClick={() => copy(guided.body)}>Copy post text</button>
      <SubmitForm onSubmit={async (values, verb) => {
        if (await submit(verb || 'published', values, 'Group post recorded.')) setGuided(null);
      }}>
        <label>Facebook post URL (optional)<input type="url" name="post_url"/></label>
        <div className="actions"><button value="published" className="primary" disabled={action.busy}>Mark published</button>
          <button value="pending" disabled={action.busy}>Mark pending approval</button></div>
      </SubmitForm>
    </Dialog>}
  </article>;
}

export default function Facebook() {
  const resource = useResource('/api/state');
  const action = useAction(resource.refresh);
  const [tab, setTab] = useState('queue');
  const [filter, setFilter] = useState('all');
  const [ideas, setIdeas] = useState(null);
  const drafts = resource.data?.drafts ?? [];
  return <>
    <div className="actions" role="group" aria-label="Facebook views">
      {[['queue', 'Post queue'], ['write', 'Write a post'], ['ideas', 'Idea Library']].map(([id, label]) =>
        <button key={id} aria-pressed={tab === id} onClick={() => setTab(id)}>{label}</button>)}
    </div>
    <Status {...action} error={resource.error}/>
    {tab === 'queue' && <>
      <Panel title="Post queue" description={drafts.filter(draft => draft.status === 'review').length + ' awaiting review'}
        action={<div className="actions"><button onClick={resource.refresh}>Refresh</button><button className="primary" onClick={() => setTab('write')}>New draft</button></div>}>
        <label>Filter by status<select value={filter} onChange={event => setFilter(event.target.value)}>
          <option value="all">All posts</option>{Object.entries(labels).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
        </select></label>
      </Panel>
      {drafts.filter(draft => filter === 'all' || draft.status === filter).map(draft => <Draft key={draft.id + ':' + draft.status} draft={draft} data={resource.data} refresh={resource.refresh}/>)}
      {!drafts.some(draft => filter === 'all' || draft.status === filter) && <Panel><Empty title={resource.data ? 'No posts in this view' : 'Loading posts'}>Write a draft or start from a saved idea.</Empty></Panel>}
    </>}
    {tab === 'write' && <div className="two-col">
      <Panel title="Write a Facebook draft">
        <SubmitForm onSubmit={async values => {
          if (await action.run(() => request('/api/drafts', values), 'Draft added for review.')) setTab('queue');
        }}>
          <label>Topic<input name="topic" maxLength="140" required/></label>
          <label>Post text<textarea name="body" rows="7" maxLength="4000" required/></label>
          <button className="primary" disabled={action.busy}>Add draft to queue</button>
        </SubmitForm>
      </Panel>
      <Panel title="AI suggestions" description="Generate topics from your saved writing brief.">
        {resource.data?.configured ? <button disabled={action.busy} onClick={async () => {
          const result = await action.run(() => request('/api/ideas', {}), '');
          if (result) setIdeas(result.ideas);
        }}>Generate ideas</button> : <a href="#settings">Set up an AI provider ↗</a>}
        {ideas?.length === 0 && <p>No fresh ideas returned.</p>}
        {ideas?.map(idea => <article key={idea.topic} className="card stack"><h3>{idea.topic}</h3><p>{idea.angle}</p>
          <button disabled={action.busy} onClick={async () => {
            if (await action.run(() => request('/api/generate', {topic: idea.topic, idea: idea.topic + ' · ' + idea.angle}), 'Draft added for review.')) {
              setIdeas(items => items.filter(item => item !== idea));
              setTab('queue');
            }
          }}>Write draft from idea</button>
        </article>)}
      </Panel>
    </div>}
    {tab === 'ideas' && <ContentLab platform="facebook" refresh={resource.refresh}/>}
  </>;
}
