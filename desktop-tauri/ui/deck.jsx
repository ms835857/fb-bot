import React, {useEffect, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {Badge, Empty, Panel, Status, formatTime, isNative, readable, request, useAction, useResource} from './shared.jsx';
import './browser-bridge.js';
import './deck.css';
import Publishing from './publishing.jsx';
import Workspace from './workspace.jsx';
import Studio from './studio.jsx';
import Facebook from './facebook.jsx';
import Instagram from './instagram.jsx';
import {Connections, Groups, Journal, Settings} from './operations.jsx';

const sections = [
  ['Workspace', [
    ['overview', '◈', 'Overview', 'Your publishing and scheduler activity.'],
    ['studio', '✧', 'Content Studio', 'Plan scenes and build prompts for video models.'],
    ['packs', '▱', 'Render Packs', 'Browse and rate exported prompt packs.'],
  ]],
  ['Channels', [
    ['facebook', 'f', 'Facebook', 'Write and approve posts for your profile, groups, and Page.'],
    ['instagram', '◎', 'Instagram', 'Draft, preview, and approve your Digital Handyman Reels.'],
    ['groups', '♧', 'Facebook Groups', 'Keep audience, tone, and posting rules in one place.'],
  ]],
  ['Publishing', [
    ['approvals', '✓', 'Approvals', 'Review Instagram Reels before they go live.'],
    ['calendar', '▦', 'Calendar', 'See upcoming Instagram and Facebook Page posts in PKT.'],
    ['insights', '⌁', 'Insights', 'See the metrics available for published Reels.'],
    ['journal', '▤', 'Post Journal', 'Find recorded publications and dry-run results.'],
  ]],
  ['System', [
    ['connections', '◇', 'Connections', 'Manage publishing accounts and browser sessions.'],
    ['settings', '⚙', 'Settings', 'Manage drafting, automation, and local startup.'],
    ['jobs', '≡', 'Jobs', 'Inspect work queued by the local scheduler.'],
    ['logs', '≋', 'Logs', 'See the latest recorded job states.'],
  ]],
];
const webRoutes = new Set(['facebook', 'instagram', 'groups', 'journal']);
const routes = sections.flatMap(([, items]) => items).filter(([id]) => !isNative || !webRoutes.has(id));
const currentRoute = () => {
  const fragment = location.hash.slice(1);
  const route = fragment === 'drafts' && !isNative ? 'facebook' : fragment;
  return routes.find(([id]) => id === route)?.[0] || 'overview';
};
const themes = ['light', 'dark', 'system'];
const getTheme = () => {
  try { return localStorage.getItem('dispatch-theme') || 'system'; }
  catch { return 'system'; }
};
const setThemePreference = theme => {
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem('dispatch-theme', theme); } catch { /* Theme still applies for this session. */ }
};
setThemePreference(getTheme());

function useTelemetry() {
  const [telemetry, setTelemetry] = useState({data: null, error: false});
  useEffect(() => {
    let active = true;
    let timer;
    async function poll() {
      try {
        const next = await window.__TAURI__.core.invoke('read_telemetry');
        if (active) setTelemetry(({data: last}) => {
          const elapsed = last?.process_instance === next.process_instance ? next.sample_seconds - last.sample_seconds : 0;
          const cpu = elapsed > 0 ? Math.max(0, (next.cpu_seconds - last.cpu_seconds) * 100 / elapsed) : null;
          return {data: {...next, cpu}, error: false};
        });
      } catch {
        if (active) setTelemetry({data: null, error: true});
      } finally {
        if (active) timer = setTimeout(poll, 2500);
      }
    }
    poll();
    return () => { active = false; clearTimeout(timer); };
  }, []);
  return telemetry;
}

function Clock({expanded = false}) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 15_000);
    return () => clearInterval(timer);
  }, []);
  const time = zone => new Intl.DateTimeFormat('en', {timeZone: zone, hour: '2-digit', minute: '2-digit', hour12: false}).format(now);
  return <span className={expanded ? 'clock expanded' : 'clock'}><span>{time('Asia/Karachi')} <small>PKT</small></span>
    {expanded && <span>{time('America/New_York')} <small>ET</small></span>}</span>;
}

function Overview({telemetry}) {
  const facebook = useResource(isNative ? null : '/api/state');
  const instagram = useResource(isNative ? null : '/api/instagram');
  const jobs = useResource(isNative ? null : '/api/workspace/jobs');
  const control = useAction();
  const {data, error} = telemetry;
  const state = data?.state;
  const actions = {offline: isNative ? ['start'] : [], running: ['pause', 'drain'], paused: ['resume', 'drain']}[state ?? 'offline'] || [];
  const drafts = facebook.data?.drafts.filter(draft => draft.status === 'review') ?? [];
  const reels = instagram.data?.posts.filter(post => ['draft', 'review'].includes(post.state)) ?? [];
  const queue = [
    ...drafts.map(draft => ({...draft, channel: 'Facebook', route: '#facebook'})),
    ...reels.map(reel => ({...reel, channel: 'Instagram', route: '#instagram'})),
  ].sort((a, b) => (b.created ?? 0) - (a.created ?? 0)).slice(0, 4);
  const stats = [
    ['▤', 'Facebook drafts', facebook.data ? drafts.length : '—', 'Awaiting review', '#facebook'],
    ['◎', 'Instagram Reels', instagram.data ? reels.length : '—', 'Awaiting review', '#instagram'],
    ['▦', 'Next Reel slot', data?.next_publish ? formatTime(data.next_publish) : '—', data?.next_publish ? 'Pakistan time' : data ? 'No approved Reel scheduled' : 'Schedule unavailable', '#calendar'],
  ];

  return <>
    <section className="hero">
      <div className="hero-content">
        <div className="hero-label"><span aria-hidden="true">◈</span> Dispatch Desktop</div>
        <h1>Command center<span>.</span></h1>
        <p>Review what’s next, open your channels, and see what the scheduler is doing.</p>
        <div className="actions">
          <a className="button primary" href={isNative ? '#approvals' : '#facebook'}>Review posts <span aria-hidden="true">↗</span></a>
          <a className="button hero-secondary" href="#calendar">View calendar</a>
        </div>
      </div>
    </section>
    <section className="metrics" aria-label="Publishing at a glance">{stats.filter(([, , , , route]) => !isNative || route === '#calendar').map(([icon, label, value, note, route]) =>
      <a className="card metric" href={route} key={label}><div className="metric-top"><span className="tile-icon" aria-hidden="true">{icon}</span><span aria-hidden="true">↗</span></div>
        <div><h2>{label}</h2><strong className={typeof value === 'number' || value === '—' ? 'metric-value' : 'metric-value long'}>{value}</strong><p>{note}</p></div>
      </a>)}</section>
    <div className="overview-grid">
      <Panel title={isNative ? 'Quick access' : 'Review queue'} action={!isNative && <a href="#approvals" className="text-link">Reel approvals ↗</a>}>
        {isNative ? <div className="list"><a href="#studio">Open Content Studio</a><a href="#jobs">Open scheduler jobs</a></div>
          : queue.length ? <div className="list">{queue.map(item => <a href={item.route} key={item.channel + item.id}><span><strong>{item.topic}</strong><small>{item.channel}</small></span><span aria-hidden="true">↗</span></a>)}</div>
          : <Empty title={facebook.error || instagram.error ? 'Queue unavailable' : facebook.data && instagram.data ? 'You’re caught up' : 'Loading the queue'}>
            {facebook.data && instagram.data && 'New drafts awaiting review will appear here.'}</Empty>}
      </Panel>
      <Panel title="Scheduler" action={<Badge tone={state === 'running' ? 'good' : 'neutral'}><i/>{state ? readable(state) : error ? 'Offline' : 'Checking'}</Badge>}>
        <dl className="system-rows">
          <div><dt>Active job</dt><dd>{data ? (data.job_active ? 'In progress' : 'Idle') : '—'}</dd></div>
          <div><dt>CPU</dt><dd>{data?.cpu == null ? '—' : data.cpu.toFixed(1) + '%'}</dd></div>
          <div><dt>Memory</dt><dd>{data?.rss_kib == null ? '—' : Math.round(data.rss_kib / 1024) + ' MiB'}</dd></div>
          <div><dt>Gemini quota remaining</dt><dd>{data?.gemini_remaining ?? 'Unavailable'}</dd></div>
          {!isNative && <div><dt>Tracked jobs</dt><dd>{jobs.data?.jobs.length ?? '—'}</dd></div>}
        </dl>
        <Status {...control}/>
        {actions.length > 0 && <div className="actions">{actions.map(action => <button key={action} disabled={control.busy} onClick={() =>
          control.run(() => isNative ? window.__TAURI__.core.invoke('deck_control', {action}) : request('/api/lifecycle', {action}), 'Scheduler updated.')
        }>{action === 'drain' ? 'Drain and stop' : action[0].toUpperCase() + action.slice(1)}</button>)}</div>}
      </Panel>
    </div>
  </>;
}

function App() {
  const [route, setRoute] = useState(currentRoute);
  const [theme, setTheme] = useState(getTheme);
  const [menu, setMenu] = useState(false);
  const telemetry = useTelemetry();
  const [, icon, title, description] = routes.find(([id]) => id === route);
  useEffect(() => {
    function navigate() {
      setRoute(currentRoute());
      setMenu(false);
    }
    window.addEventListener('hashchange', navigate);
    return () => window.removeEventListener('hashchange', navigate);
  }, []);
  useEffect(() => {
    document.title = title + ' · Dispatch Desktop';
    window.scrollTo(0, 0);
  }, [route, title]);
  useEffect(() => {
    if (!menu) return;
    const close = event => { if (event.key === 'Escape') setMenu(false); };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [menu]);
  let screen;
  switch (route) {
    case 'overview': screen = <Overview telemetry={telemetry}/>; break;
    case 'studio': case 'packs': screen = <Studio catalog={route === 'packs'}/>; break;
    case 'facebook': screen = <Facebook/>; break;
    case 'instagram': screen = <Instagram/>; break;
    case 'approvals': screen = isNative ? <Publishing screen={title}/> : <Instagram approvalsOnly/>; break;
    case 'groups': screen = <Groups/>; break;
    case 'journal': screen = <Journal/>; break;
    case 'connections': screen = isNative ? <Publishing screen={title}/> : <Connections/>; break;
    case 'settings': screen = isNative ? <Workspace screen={title}/> : <Settings/>; break;
    case 'jobs': case 'logs': screen = <Workspace screen={title}/>; break;
    default: screen = <Publishing screen={title}/>;
  }
  const online = Boolean(telemetry.data);
  return <div className="app">
    <a className="skip-link" href="#main-content" onClick={event => {event.preventDefault(); document.getElementById('main-content').focus();}}>Skip to content</a>
    {menu && <button className="nav-backdrop" aria-label="Close navigation" onClick={() => setMenu(false)}/>}
    <aside className={'sidebar' + (menu ? ' open' : '')} id="sidebar">
      <a className="wordmark" href="#overview" onClick={() => setMenu(false)}><span className="logo" aria-hidden="true"><i/></span><span>Dispatch <small>DESKTOP</small></span></a>
      <nav aria-label="Main navigation">{sections.map(([group, items]) => <div className="nav-group" key={group}>
        <span className="nav-label">{group}</span>
        {items.filter(([id]) => !isNative || !webRoutes.has(id)).map(([id, symbol, label]) =>
          <a href={'#' + id} key={id} aria-current={route === id ? 'page' : undefined} onClick={() => setMenu(false)}><span className="nav-icon" aria-hidden="true">{symbol}</span>{label}</a>)}
      </div>)}</nav>
      <div className="sidebar-footer"><span className={'connection-dot' + (online ? ' online' : '')}/><div><strong>{online ? 'Local workspace' : telemetry.error ? 'Service offline' : 'Connecting'}</strong><Clock expanded/></div></div>
    </aside>
    <div className="body">
      <header className="topbar">
        <div className="breadcrumbs"><button className="icon-button menu-trigger" aria-label={menu ? 'Close navigation' : 'Open navigation'} aria-expanded={menu} aria-controls="sidebar" onClick={() => setMenu(!menu)}>☰</button>
          <span className="crumb-root">Dispatch</span><span aria-hidden="true" className="crumb-root">/</span><span>{title}</span></div>
        <div className="top-actions"><Clock/><div className="theme-controls" role="group" aria-label="Appearance">
          {themes.map(choice => <button type="button" key={choice} aria-label={choice[0].toUpperCase() + choice.slice(1) + ' mode'} title={choice[0].toUpperCase() + choice.slice(1) + ' mode'} aria-pressed={theme === choice} onClick={() => { setTheme(choice); setThemePreference(choice); }}>
            <span aria-hidden="true">{{light: '☼', dark: '☾', system: '◐'}[choice]}</span></button>)}
        </div></div>
      </header>
      <main id="main-content" className="page" tabIndex="-1">
        <div className="page-transition" key={route}>
          {route !== 'overview' && <header className="page-heading"><span className="tile-icon" aria-hidden="true">{icon}</span><div><h1>{title}</h1><p>{description}</p></div></header>}
          {screen}
        </div>
      </main>
    </div>
  </div>;
}

createRoot(document.getElementById('root')).render(<App/>);
