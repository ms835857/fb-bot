import React, {useState} from 'react';
import ContentLab, {Blueprint} from './content-lab.jsx';
import {Badge, Empty, External, Panel, Status, SubmitForm, fields, readable, request, useAction, useResource} from './shared.jsx';

const audiences = ['Portfolio websites', 'CV and LinkedIn', 'SaaS and automation'];
const stages = ['New', 'Qualified', 'Booked', 'Proposed', 'Won', 'Closed'];

function Audience() {
  return <label>Service<select name="audience">{audiences.map(audience => <option key={audience}>{audience}</option>)}</select></label>;
}

export function Reel({post, data, refresh, tracks = [], apiEnabled}) {
  const action = useAction(refresh);
  const [delivery, setDelivery] = useState(post.delivery);
  const [track, setTrack] = useState(post.audio_id || '');
  const video = '/api/instagram/video/' + post.id;
  const draft = post.state === 'draft';
  const update = (verb, values, message) => action.run(() =>
    request('/api/instagram/post/' + post.id, {...values, action: verb}), message);
  const reconciling = post.state === 'review' || (post.state === 'published' && post.publish_requested && !post.published_at);
  return <article className="card">
    <div className="panel-heading"><div><h3>{post.topic}</h3><p>{post.audience}</p></div>
      <Badge tone={post.state === 'published' ? 'good' : ''}>{post.state === 'review' ? 'Check Instagram' : readable(post.state)}</Badge></div>
    <Status {...action}/>
    <div className={post.has_media ? 'two-col' : 'stack'}>
      {post.has_media && <video controls playsInline preload="none" src={video} aria-label={'Preview ' + post.topic}/>}
      <div className="stack">
        {post.blueprint_json && <details><summary>Reel blueprint</summary><Blueprint plan={JSON.parse(post.blueprint_json)}/></details>}
        {post.audio && <p>{post.audio}</p>}
        {draft ? <SubmitForm onSubmit={(values, verb) => update(verb || 'save', {
          caption: values.caption, script: values.script, delivery,
          audio_id: track, audio_volume: Number(values.audio_volume || 30),
        }, verb === 'approve' ? 'Reel approved.' : 'Draft saved.')}>
          <label>Caption<textarea name="caption" rows="5" defaultValue={post.caption} maxLength="2200" required/></label>
          <details><summary>Script</summary><label>Reel script<textarea name="script" rows="4" defaultValue={post.script} maxLength="6000"/></label></details>
          <label>Delivery<select value={delivery} onChange={event => setDelivery(event.target.value)}>
            <option value="api">Publish through Dispatch</option><option value="manual">Finish in Instagram</option>
          </select></label>
          {delivery === 'api' && <div className="form-grid">
            <label>Audio selection<select value={track} onChange={event => setTrack(event.target.value)}>
              <option value="">Original audio</option>
              {post.audio_id && !tracks.some(item => item.id === post.audio_id) && <option value={post.audio_id}>{post.audio_title || post.audio_id}</option>}
              {tracks.map(item => <option key={item.id} value={item.id}>{item.title} · {item.artist}</option>)}
            </select></label>
            <label>Music volume<input name="audio_volume" type="number" min="1" max="100" defaultValue={post.audio_volume || 30}/></label>
          </div>}
          <label>{post.has_media ? 'Replace MP4' : 'Attach MP4'}<input type="file" accept="video/mp4,.mp4" disabled={action.busy} onChange={event => {
            const input = event.currentTarget;
            const file = input.files[0];
            const values = fields(input.form);
            if (file) void action.run(async () => {
              if (values.caption !== post.caption || values.script !== post.script) await request('/api/instagram/post/' + post.id, {action: 'save', caption: values.caption, script: values.script});
              return request('/api/instagram/upload/' + post.id, file);
            }, 'Video attached. Preview it before approving.').finally(() => { input.value = ''; });
          }}/></label>
          <div className="actions"><button value="save" disabled={action.busy}>Save draft</button>
            <button className="primary" value="approve" disabled={action.busy || !post.has_media}>Approve caption and video</button></div>
        </SubmitForm> : <><p className="post-body">{post.caption}</p>{post.script && <details><summary>Script</summary><p className="post-body">{post.script}</p></details>}</>}
        {post.state === 'approved' && <div className="actions">
          <button disabled={action.busy} onClick={() => update('reopen', {}, 'Returned to draft.')}>Return to draft</button>
          {post.delivery === 'api' && <button className="primary" disabled={action.busy || !data.connected || apiEnabled === false}
            onClick={() => update('publish', {}, 'Instagram publish request completed.')}>Publish approved Reel</button>}
          {post.delivery === 'api' && !data.connected && <a href="#connections">Connect Instagram ↗</a>}
          {post.delivery === 'api' && apiEnabled === false && <a href="#settings">Automation settings ↗</a>}
        </div>}
        {post.state === 'approved' && post.delivery === 'manual' && <>
          <div className="actions"><a className="button" href={video} download={'dispatch-reel-' + post.id + '.mp4'}>Save Reel MP4</a>
            <button onClick={() => action.run(() => navigator.clipboard.writeText(post.caption), 'Caption copied.')}>Copy caption</button>
            <External className="button" href="https://www.instagram.com/">Open Instagram ↗</External>
            <a className="button" href="#calendar">Set planned time</a></div>
          <SubmitForm onSubmit={values => update('record', values, 'Publication recorded.')}>
            <label>Published Reel link (optional)<input type="url" name="external_url" maxLength="500"/></label>
            <button disabled={action.busy}>Record as published</button>
          </SubmitForm>
        </>}
        {reconciling && <SubmitForm onSubmit={values => update('reconcile', values, 'Publication status checked.')}>
          <label>Published Reel link (if requested)<input type="url" name="external_url" maxLength="500"/></label>
          <button disabled={action.busy}>Check publish status</button>
        </SubmitForm>}
        {post.result && <p>{post.result}</p>}
        {post.external_url && <External href={post.external_url}>View Reel ↗</External>}
      </div>
    </div>
  </article>;
}

function Leads({data, action}) {
  return <Panel title="Lead tracking" description="Record inquiries and link them to a published Reel.">
    <SubmitForm onSubmit={async (values, _, form) => {
      if (await action.run(() => request('/api/instagram/lead', {...values, post_id: Number(values.post_id) || null, state: 'New'}), 'Lead saved.')) form.reset();
    }}>
      <label>Inquiry or project<input name="inquiry" maxLength="500" required/></label><Audience/>
      <label>Source post<select name="post_id"><option value="">Unknown</option>{data.posts.filter(post => post.state === 'published').map(post =>
        <option key={post.id} value={post.id}>{post.topic}</option>)}</select></label>
      <button className="primary" disabled={action.busy}>Add lead</button>
    </SubmitForm>
    {data.leads.length ? <div className="list">{data.leads.map(lead => <div key={lead.id}>
      <div><strong>{lead.inquiry}</strong><small>{lead.audience}</small></div>
      <label>Stage<select value={lead.state} disabled={action.busy} onChange={event =>
        action.run(() => request('/api/instagram/lead', {id: lead.id, state: event.target.value}), 'Lead stage updated.')}>
        {stages.map(stage => <option key={stage}>{stage}</option>)}</select></label>
    </div>)}</div> : <Empty title="No leads recorded"/>}
  </Panel>;
}

export default function Instagram({approvalsOnly = false}) {
  const resource = useResource('/api/instagram');
  const facebook = useResource('/api/state');
  const action = useAction(resource.refresh);
  const [tab, setTab] = useState('queue');
  const [ideas, setIdeas] = useState(null);
  const [tracks, setTracks] = useState(null);
  const [filter, setFilter] = useState('all');
  const data = resource.data;
  const audio = tracks || data?.cached_audio || [];
  const posts = data?.posts.filter(post => approvalsOnly
    ? ['draft', 'approved', 'review'].includes(post.state) || (post.state === 'published' && post.publish_requested && !post.published_at)
    : filter === 'all' || post.state === filter) || [];
  if (approvalsOnly) return <>
    <div className="actions"><a className="button" href="#facebook">Review Facebook drafts ↗</a></div>
    <Status error={resource.error}/>
    {posts.map(post => <Reel key={post.id + ':' + post.state} post={post} data={data} refresh={resource.refresh}
      tracks={audio} apiEnabled={Boolean(facebook.data?.settings.automation_master)}/>)}
    {!posts.length && <Panel><Empty title={data ? 'No Reels to review' : 'Loading approvals'}>Drafts and approved Reels appear here before publishing.</Empty></Panel>}
  </>;
  const toQueue = async (path, values, message) => {
    if (await action.run(() => request(path, values), message)) { setFilter('all'); setTab('queue'); }
  };
  return <>
    <div className="actions" role="group" aria-label="Instagram views">
      {[['queue', 'Reel queue'], ['create', 'Create a Reel'], ['ideas', 'Idea Library'], ['audio', 'Audio'], ['leads', 'Leads'], ['schedule', 'Schedule']].map(([id, label]) =>
        <button key={id} aria-pressed={tab === id} onClick={() => setTab(id)}>{label}</button>)}
    </div>
    <Status {...action} error={resource.error}/>
    {tab === 'queue' && <>
      <Panel title="Reel queue" description="@dev_handyman" action={<div className="actions">
        <button onClick={resource.refresh}>Refresh</button><button className="primary" onClick={() => setTab('create')}>New Reel</button>
      </div>}>
        <label>Filter by status<select value={filter} onChange={event => setFilter(event.target.value)}>
          <option value="all">All Reels</option><option value="draft">Draft</option><option value="approved">Approved</option>
          <option value="review">Check Instagram</option><option value="published">Published</option>
        </select></label>
      </Panel>
      {posts.map(post => <Reel key={post.id + ':' + post.state} post={post} data={data} refresh={resource.refresh} tracks={audio}
        apiEnabled={Boolean(facebook.data?.settings.automation_master)}/>)}
      {!posts.length && <Panel><Empty title={data ? 'No Reels in this view' : 'Loading Reels'}>Write a draft or load the sample Reel to start.</Empty></Panel>}
    </>}
    {tab === 'create' && <div className="two-col">
      <Panel title="Write a Reel draft">
        <SubmitForm onSubmit={values => toQueue('/api/instagram/manual', values, 'Reel draft added.')}>
          <Audience/><label>Topic<input name="topic" maxLength="140" required/></label>
          <label>Caption<textarea name="caption" rows="5" maxLength="2200" required/></label>
          <button className="primary" disabled={action.busy}>Add Reel to queue</button>
        </SubmitForm>
        <button type="button" disabled={action.busy} onClick={() => toQueue('/api/instagram/sample', {}, 'Sample Reel added.')}>Load sample Reel</button>
      </Panel>
      <div className="stack">
        <Panel title="Start from a template">
          <SubmitForm onSubmit={values => toQueue('/api/instagram/template', values, 'Template draft added.')}>
            <label>Reel template<select name="template" required><option value="">Choose a template</option>{data?.templates.map(template =>
              <option key={template.id} value={template.id}>{template.title || template.name || readable(template.id)}</option>)}</select></label>
            <label>Topic<input name="topic" maxLength="140" required/></label>
            <button disabled={action.busy}>Use template</button>
          </SubmitForm>
        </Panel>
        <Panel title="AI suggestions">
          {data?.ai ? <SubmitForm onSubmit={async values => {
            const result = await action.run(() => request('/api/instagram/ideas', values), '');
            if (result) setIdeas({values, items: result.ideas});
          }}>
            <Audience/><label>Trend or audio notes (optional)<textarea name="reference" rows="3" maxLength="1000"/></label>
            <button disabled={action.busy}>Generate Reel ideas</button>
          </SubmitForm> : <a href="#settings">Set up an AI provider ↗</a>}
          {ideas?.items.length === 0 && <p>No fresh ideas returned.</p>}
          {ideas?.items.map(idea => <article className="card stack" key={idea.topic}><h3>{idea.topic}</h3><p>{idea.angle}</p>
            <button disabled={action.busy} onClick={() => toQueue('/api/instagram/draft', {...ideas.values, ...idea}, 'Reel draft added.')}>Write draft from idea</button></article>)}
        </Panel>
      </div>
    </div>}
    {tab === 'ideas' && <ContentLab platform="instagram" refresh={resource.refresh}/>}
    {tab === 'audio' && <Panel title="Audio catalog" description="Confirm track availability in the Instagram app before approving a Reel.">
      <SubmitForm onSubmit={async values => {
        const result = await action.run(() => request('/api/instagram/audio', values), '');
        if (result) setTracks(result.tracks);
      }}>
        <label>Search Instagram audio<input name="search" maxLength="120"/></label>
        <button disabled={action.busy}>Load audio catalog</button>
      </SubmitForm>
      {audio.length ? <div className="list">{audio.map(item => <div key={item.id}><strong>{item.title}</strong><span>{item.artist}</span></div>)}</div>
        : <Empty title="No audio tracks loaded"/>}
    </Panel>}
    {tab === 'leads' && data && <Leads data={data} action={action}/>}
    {tab === 'schedule' && data && <Panel title="Instagram schedule" description={data.settings.note || 'The publishing time is interpreted in the selected US time zone.'}
      action={<Badge tone={data.awake ? 'good' : 'neutral'}>{data.awake ? 'Awake' : 'Asleep'}</Badge>}>
      <SubmitForm onSubmit={values => action.run(() => request('/api/instagram/settings', values), 'Schedule saved.')}>
        <label>US time zone<select name="timezone" defaultValue={data.settings.timezone}>{[['New_York', 'Eastern'], ['Chicago', 'Central'], ['Denver', 'Mountain'], ['Los_Angeles', 'Pacific']].map(([zone, label]) =>
          <option value={'America/' + zone} key={zone}>{label}</option>)}</select></label>
        <label>Daily publish time<input name="post_at" type="time" defaultValue={data.settings.post_at} required/></label>
        <button disabled={action.busy}>Save schedule</button>
      </SubmitForm>
      <div className="actions"><button disabled={action.busy || !data.connected} onClick={() => action.run(() => request('/api/instagram/wake', {awake: !data.awake}), 'Scheduler setting saved.')}>
        {data.awake ? 'Put scheduler to sleep' : 'Wake scheduler'}</button><a className="button" href="#calendar">Open calendar</a></div>
    </Panel>}
  </>;
}
