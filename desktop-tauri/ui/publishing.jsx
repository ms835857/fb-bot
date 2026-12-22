import React, {useEffect, useState} from 'react';
import {Badge, Empty, Panel, Status, readable} from './shared.jsx';

const request = (action, payload = {}) =>
  window.__TAURI__.core.invoke('instagram_workflow', {action, payload});
const metrics = ['reach', 'views', 'likes', 'comments', 'shares', 'saved'];

export default function Publishing({screen}) {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    request('read').then(value => { if (active) setData(value); })
      .catch(err => { if (active) setError(String(err)); });
    return () => { active = false; };
  }, []);
  async function act(action, payload) {
    setBusy(true);
    setError('');
    try {
      const result = await request(action, payload);
      setData(await request('read'));
      return result;
    } catch (err) { setError(String(err)); }
    finally { setBusy(false); }
  }
  const posts = data?.posts ?? [];
  return <>
    <Status error={error} busy={busy}/>
    {!data && !error && <p role="status">Loading Instagram workflow…</p>}
    {data && screen === 'Connections' && <section className="card">
      <h2>Instagram publishing</h2>
      <p>{data.connected ? 'Instagram token saved.' : 'Connect your professional Instagram account.'}</p>
      <details open={!data.connected}><summary>{data.connected ? 'Replace Instagram token' : 'Connect Instagram'}</summary>
        <form onSubmit={event => {
          event.preventDefault();
          const form = event.currentTarget;
          const token = new FormData(form).get('token');
          form.reset();
          void act('connect', {token});
        }}>
          <label>Instagram access token <input required type="password" name="token" autoComplete="off"/></label>
          <button disabled={busy}>Verify and save</button>
        </form>
      </details>
    </section>}
    {data && screen === 'Calendar' && <Calendar data={data} busy={busy} act={act}/>}
    {data && screen === 'Approvals' && posts.filter(post => ['draft', 'approved', 'review'].includes(post.state)).map(post =>
      <section className="card" key={post.id}><h2>{post.topic}</h2><p>{post.state} · {post.delivery}</p>
        {post.has_media && <video controls preload="none" width="240" src={`http://127.0.0.1:8765/api/instagram/video/${post.id}`}/>}
        {post.result && <p>{post.result}</p>}
        <form onSubmit={event => {
          event.preventDefault();
          const values = new FormData(event.currentTarget);
          void act(event.nativeEvent.submitter?.value || "save", {id: post.id, caption: values.get('caption')});
        }}>
          <label>Caption and hashtags <textarea name="caption" defaultValue={post.caption} readOnly={post.state !== 'draft'} required maxLength={2200}/></label>
          {post.state === 'draft' && <><button value="save" disabled={busy}>Save changes</button><button value="approve" disabled={busy || !post.has_media}>Approve Reel</button></>}
          {post.state === 'approved' && <><button value="reopen" disabled={busy}>Return to draft</button>{post.delivery === 'api' && <button value="publish" disabled={busy || !data.connected}>Publish approved Reel</button>}</>}
          {post.state === 'review' && <button value="reconcile" disabled={busy}>Check publish status</button>}
        </form>
      </section>)}
    {data && screen === 'Insights' && posts.filter(post => post.state === 'published').map(post =>
      <Panel title={post.topic} key={post.id} action={<Badge tone="good">Published</Badge>}>
        <dl className="system-rows">{metrics.map(metric => <div key={metric}><dt>{metric}</dt><dd title={post.insights.reason_if_missing?.[metric]}>{post.insights[metric] ?? 'Unavailable'}</dd></div>)}</dl>
        {post.insights.updated_pkt && <p>Updated {post.insights.updated_pkt}</p>}
        <button disabled={busy || !data.connected} onClick={() => act('insights', {id: post.id})}>Refresh Insights</button>
      </Panel>)}
    {data && screen === 'Approvals' && !posts.some(post => ['draft', 'approved', 'review'].includes(post.state)) && <p>No Reels to review.</p>}
    {data && screen === 'Insights' && !posts.some(post => post.state === 'published') && <Panel><Empty title="No Reel metrics yet">Insights appear after publication.</Empty></Panel>}
  </>;
}

function dayKey(date) { return date.toISOString().slice(0, 10); }
function offset(date, days) { return new Date(date.getTime() + days * 86400000); }
function pktToday() {
  const parts = new Intl.DateTimeFormat('en', {
    timeZone: 'Asia/Karachi', year: 'numeric', month: 'numeric', day: 'numeric',
  }).formatToParts(new Date());
  const date = Object.fromEntries(parts.map(({type, value}) => [type, Number(value)]));
  return new Date(Date.UTC(date.year, date.month - 1, date.day));
}

const calendarDay = new Intl.DateTimeFormat('en', {timeZone: 'UTC', weekday: 'short', day: 'numeric'});
const calendarMonth = new Intl.DateTimeFormat('en', {timeZone: 'UTC', month: 'long', year: 'numeric'});

function Calendar({data, busy, act}) {
  const [view, setView] = useState('week');
  const [anchor, setAnchor] = useState(pktToday);
  const [dragged, setDragged] = useState(null);
  const first = view === 'month' ? new Date(Date.UTC(anchor.getUTCFullYear(), anchor.getUTCMonth(), 1)) : anchor;
  const start = offset(first, -((first.getUTCDay() + 6) % 7));
  const days = Array.from({length: view === 'month' ? 42 : 7}, (_, index) => offset(start, index));
  const [matches, setMatches] = useState({});
  const pending = [...data.posts.filter(post => ['approved', 'draft', 'review'].includes(post.state)), ...(data.page_posts ?? [])];
  const postKey = post => post.delivery + ':' + post.id;
  const time = post => post.scheduled_pkt || post.planned_pkt;
  const manual = post => post.state === 'approved' && post.delivery === 'manual';
  function shift(direction) {
    setAnchor(view === 'week' ? offset(anchor, direction * 7)
      : new Date(Date.UTC(anchor.getUTCFullYear(), anchor.getUTCMonth() + direction, 1)));
  }
  return <section className="card calendar">
    <div className="panel-heading"><div><h2>{calendarMonth.format(first)}</h2><p>Pakistan time (PKT)</p></div>
      <button disabled={busy || !data.connected} onClick={() => act('wake', {awake: !data.awake})}>
        {data.awake ? 'Put scheduler to sleep' : 'Wake scheduler'}
      </button>
    </div>
    <nav className="actions" aria-label="Calendar controls">
      {['week', 'month'].map(name => <button key={name} aria-pressed={view === name} onClick={() => setView(name)}>{name === 'week' ? 'Week' : 'Month'}</button>)}
      <button onClick={() => shift(-1)}>Previous</button><button onClick={() => setAnchor(pktToday())}>Today</button><button onClick={() => shift(1)}>Next</button>
    </nav>
    <div className="calendar-scroll" tabIndex="0" aria-label="Calendar dates"><div className="calendar-grid">{days.map(day => {
      const date = dayKey(day);
      const entries = pending.filter(post => time(post)?.startsWith(date));
      return <section key={date} aria-label={date}
        onDragOver={event => { if (dragged && !busy) event.preventDefault(); }}
        onDrop={event => {
          event.preventDefault();
          if (dragged && !busy && manual(dragged)) {
            act('plan', {id: dragged.id, planned_pkt: date + ' ' + (dragged.planned_pkt?.slice(11) || '13:00')});
          }
          setDragged(null);
        }}>
        <strong>{calendarDay.format(day)}</strong>
        {entries.map(post => <p key={postKey(post)} draggable={manual(post) && !busy}
          onDragStart={event => { event.dataTransfer.setData('text/plain', String(post.id)); setDragged(post); }}
          onDragEnd={() => setDragged(null)}>{time(post).slice(11)} {post.topic}</p>)}
        {entries.length > 1 && <small>Multiple posts on this date</small>}
      </section>;
    })}</div></div>
    <h3>Publishing queue</h3>
    {pending.length === 0 && <p>No pending posts.</p>}
    {pending.map(post => <article key={postKey(post)}>
      <h4>{post.topic}</h4><p className="post-body">{post.caption}</p>
      {post.delivery === 'page' && <p>Facebook Page · {post.destination_label}</p>}
      <p>{readable(post.state)} · {time(post) ? time(post) + ' PKT' : 'Unscheduled'}
        {post.scheduled_us && ' · ' + post.scheduled_us}
        {post.planned_at && !post.scheduled_us && ' · ' + new Intl.DateTimeFormat('en-US', {
          timeZone: data.settings.timezone, dateStyle: 'medium', timeStyle: 'short'
        }).format(post.planned_at * 1000)}</p>
      {(manual(post) || (post.delivery === 'page' && post.state === 'approved')) && <form onSubmit={event => {
        event.preventDefault();
        act(post.delivery === 'page' ? 'page_plan' : 'plan', {id: post.id, planned_pkt: new FormData(event.currentTarget).get('date').replace('T', ' ')});
      }}>
        <label>Posting time (PKT) <input key={post.planned_pkt} type="datetime-local" name="date"
          required defaultValue={post.planned_pkt?.replace(' ', 'T')}/></label>
        <button disabled={busy}>Save time</button>
      </form>}
      {post.delivery === 'page' && post.state === 'approved' && <button disabled={busy || !post.planned_at}
        onClick={() => act('page_schedule', {id: post.id})}>Schedule on Facebook</button>}
      {post.state === 'page_scheduled' && <button disabled={busy}
        onClick={() => act('page_refresh', {id: post.id})}>Check publication</button>}
      {post.state === 'page_check' && <>
        <button disabled={busy} onClick={async () => {
          const result = await act('page_reconcile', {id: post.id});
          if (result) setMatches(previous => ({...previous, [post.id]: result.candidates}));
        }}>Find scheduled matches</button>
        {matches[post.id]?.length === 0 && <p>No matching scheduled post found.</p>}
        {matches[post.id]?.map(id => <button key={id} disabled={busy}
          onClick={() => act('page_reconcile', {id: post.id, confirmed_id: id})}>Confirm Page post {id}</button>)}
      </>}
    </article>)}
  </section>;
}
