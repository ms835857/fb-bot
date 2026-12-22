import React, {useState} from 'react';
import {Badge, Empty, External, Panel, Status, SubmitForm, formatTime, readable, request, useAction, useResource} from './shared.jsx';

export function Groups() {
  const resource = useResource('/api/state');
  const action = useAction(resource.refresh);
  const [editing, setEditing] = useState(null);
  const groups = resource.data?.groups ?? [];
  return <>
    <Status {...action} error={resource.error}/>
    <div className="two-col">
      <Panel title="Saved groups" action={<Badge tone="neutral">{groups.length}</Badge>}>
        {groups.length ? <div className="stack">{groups.map(group => <details className="card" key={group.id}>
          <summary>{group.name}</summary>
          <p>{group.rules}</p>{group.audience && <p>Audience · {group.audience}</p>}{group.tone && <p>Tone · {group.tone}</p>}
          <div className="actions"><External href={group.url}>Open group ↗</External><button onClick={() => setEditing(group)}>Edit rules</button></div>
        </details>)}</div> : <Empty title={resource.data ? 'No saved groups' : 'Loading groups'}>Save a group to use it when drafting posts.</Empty>}
      </Panel>
      <Panel title={editing ? 'Edit group' : 'Add a group'} action={editing && <button onClick={() => setEditing(null)}>Add another</button>}>
        <SubmitForm key={editing?.id ?? 'new'} onSubmit={async (values, _, form) => {
          const result = await action.run(() => request('/api/groups', values), 'Group saved.');
          if (result) { form.reset(); setEditing(null); }
        }}>
          <label>Group name<input name="name" maxLength="120" defaultValue={editing?.name} required/></label>
          <label>Facebook group URL<input name="url" type="url" maxLength="500" defaultValue={editing?.url} required/></label>
          <div className="form-grid">
            <label>Audience<input name="audience" maxLength="500" defaultValue={editing?.audience}/></label>
            <label>Tone<input name="tone" maxLength="200" defaultValue={editing?.tone} placeholder="Conversational and helpful"/></label>
          </div>
          <label>Posting rules<textarea name="rules" rows="4" maxLength="1500" defaultValue={editing?.rules} required/></label>
          <button className="primary" disabled={action.busy}>Save group</button>
        </SubmitForm>
      </Panel>
    </div>
  </>;
}

const browserStatus = {NOT_RUNNING: 'Not running', LOGIN_REQUIRED: 'Sign-in needed', ACTIVE: 'Session active'};

export function Connections() {
  const facebook = useResource('/api/state');
  const instagram = useResource('/api/instagram');
  const browser = useResource('/api/browser/status');
  const action = useAction(() => Promise.all([facebook.refresh(), instagram.refresh(), browser.refresh()]));
  return <>
    <Status {...action} error={facebook.error || instagram.error || browser.error}/>
    <div className="two-col">
      <Panel title="Facebook Page" action={<Badge tone={facebook.data?.page?.id ? 'good' : 'neutral'}>{facebook.data?.page?.id ? 'Connected' : 'Not connected'}</Badge>}>
        {facebook.data?.page?.name && <p>{facebook.data.page.name}</p>}
        <details open={facebook.data ? !facebook.data.page?.id : undefined}><summary>{facebook.data?.page?.id ? 'Replace Page credentials' : 'Connect a Page'}</summary>
          <SubmitForm onSubmit={async (values, _, form) => {
            if (await action.run(() => request('/api/facebook/page', values), 'Facebook Page connected.')) form.reset();
          }}>
            <label>Page ID<input name="page_id" inputMode="numeric" maxLength="30" required/></label>
            <label>Meta user access token<input name="token" type="password" autoComplete="off" maxLength="4096" required/></label>
            <button className="primary" disabled={action.busy}>Verify and save</button>
          </SubmitForm>
        </details>
      </Panel>
      <Panel title="Instagram" description="@dev_handyman" action={<Badge tone={instagram.data?.connected ? 'good' : 'neutral'}>{instagram.data?.connected ? 'Connected' : 'Not connected'}</Badge>}>
        <details open={instagram.data ? !instagram.data.connected : undefined}><summary>{instagram.data?.connected ? 'Replace publishing token' : 'Connect Instagram'}</summary>
          <SubmitForm onSubmit={async (values, _, form) => {
            if (await action.run(() => request('/api/instagram/connect', values), 'Instagram connected.')) form.reset();
          }}>
            <label>Instagram publishing token<input name="token" type="password" autoComplete="off" maxLength="4096" required/></label>
            <button className="primary" disabled={action.busy}>Verify and save</button>
          </SubmitForm>
        </details>
      </Panel>
    </div>
    <Panel title="Browser Companion" description="Open a platform to sign in or finish a guided post." action={<button onClick={browser.refresh}>Refresh status</button>}>
      <div className="list">{['facebook', 'instagram'].map(platform => <div key={platform}>
        <div><strong>{platform === 'facebook' ? 'Facebook' : 'Instagram'}</strong><small>{browserStatus[browser.data?.[platform]] || readable(browser.data?.[platform]) || 'Status unavailable'}</small></div>
        <button disabled={action.busy} onClick={() => action.run(() => request('/api/browser/open', {platform}), 'Browser requested.')}>Open {platform === 'facebook' ? 'Facebook' : 'Instagram'}</button>
      </div>)}</div>
    </Panel>
  </>;
}

export function Settings() {
  const state = useResource('/api/state');
  const desktop = useResource('/api/desktop');
  const action = useAction(() => Promise.all([state.refresh(), desktop.refresh()]));
  const settings = state.data?.settings;
  return <>
    <Status {...action} error={state.error || desktop.error}/>
    <div className="two-col">
      <Panel title="Publishing controls">
        {settings && <>
          <label><input type="checkbox" role="switch" checked={Boolean(settings.dry_run_mode)} disabled={action.busy} onChange={event =>
            action.run(() => request('/api/dry-run', {enabled: event.target.checked}), 'Dry-run setting saved.')}/>Dry-run mode</label>
          <p>Run local approval, schedule, and media checks. Results appear in the Post Journal.</p>
          <label><input type="checkbox" role="switch" checked={Boolean(settings.automation_master)} disabled={action.busy} onChange={event =>
            action.run(() => request('/api/automation', {enabled: event.target.checked}), 'Automation setting saved.')}/>Automation Master</label>
          <p>{state.data.held_publish_jobs} held publishing jobs. Enable automation to allow approved Instagram and Facebook Page publishing.</p>
        </>}
        {desktop.data && <label><input type="checkbox" checked={desktop.data.autostart} disabled={!desktop.data.can_configure || action.busy} onChange={event =>
          action.run(() => request('/api/desktop', {autostart: event.target.checked}), 'Desktop startup setting saved.')}/>Start the scheduler when I sign in</label>}
      </Panel>
      <Panel title="AI provider" action={<Badge tone={state.data?.verified ? 'good' : 'neutral'}>{state.data?.verified ? 'Verified' : 'Unverified'}</Badge>}>
        <SubmitForm onSubmit={async (values, _, form) => {
          if (await action.run(() => request('/api/opencode/key', values), 'API key verified and saved.')) form.reset();
        }}>
          <label>Provider<select key={state.data?.provider} name="provider" defaultValue={state.data?.provider || 'gemini'}><option value="gemini">Google Gemini</option><option value="opencode">OpenCode</option></select></label>
          <label>API key<input type="password" name="key" maxLength="512" autoComplete="off" required/></label>
          <button className="primary" disabled={action.busy}>Test and connect key</button>
        </SubmitForm>
      </Panel>
    </div>
    {settings && <Panel title="Facebook drafting" description="Set the writing brief and how often Dispatch generates drafts.">
      <SubmitForm onSubmit={values => action.run(() => request('/api/settings', {...values, hours: Number(values.hours)}), 'Draft settings saved.')}>
        <label>Dispatch services and writing style<textarea name="brief" rows="4" maxLength="4000" defaultValue={settings.brief} required/></label>
        <label>Hours between drafts (0 pauses drafting)<input type="number" name="hours" min="0" max="720" defaultValue={settings.hours} required/></label>
        {settings.error && <p>{settings.error}</p>}
        <button disabled={action.busy}>Save drafting settings</button>
      </SubmitForm>
    </Panel>}
  </>;
}

export function Journal() {
  const resource = useResource('/api/journal');
  const [filter, setFilter] = useState('');
  const entries = resource.data?.entries ?? [];
  const matching = entries.filter(entry => JSON.stringify(entry).toLowerCase().includes(filter.trim().toLowerCase()));
  function download() {
    const link = document.createElement('a');
    const url = URL.createObjectURL(new Blob([JSON.stringify(entries, null, 2)], {type: 'application/json'}));
    link.href = url;
    link.download = 'dispatch-post-journal.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <>
    <Status error={resource.error}/>
    <Panel title="Recorded publications" action={<div className="actions"><button onClick={resource.refresh}>Refresh</button><button disabled={!resource.data} onClick={download}>Export JSON</button></div>}>
      <label>Search journal<input type="search" value={filter} onChange={event => setFilter(event.target.value)}/></label>
      {matching.length ? <div className="stack">{matching.map(entry => <details className="card" key={entry.journal_id}>
        <summary>{readable(entry.platform)} · {entry.published_at ? formatTime(entry.published_at) + ' PKT' : 'Publication time unavailable'}</summary>
        <p>{readable(entry.execution_mode)} · {entry.destination_id || 'Unknown destination'}</p>
        <External href={entry.post_url}>View publication ↗</External>
        <pre>{'Caption SHA-256: ' + entry.caption_sha256 + '\nMedia SHA-256: ' + (entry.media_sha256 || 'Unavailable')}</pre>
      </details>)}</div> : <Empty title={!resource.data ? 'Loading journal' : filter ? 'No matching publications' : 'No recorded publications'}/>}
    </Panel>
    <Panel title="Dry-run checks">{resource.data?.dry_runs.length ? <div className="stack">{resource.data.dry_runs.map(run =>
      <details className="card" key={run.id}><summary>{readable(run.platform)} · {formatTime(run.created_at)} PKT</summary><pre>{JSON.stringify(JSON.parse(run.result_json), null, 2)}</pre></details>)}</div> : <Empty title="No dry-run results to display"/>}</Panel>
  </>;
}
