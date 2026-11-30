import './browser-bridge.js';
import React, {useEffect, useState} from 'react';
import {createRoot} from 'react-dom/client';
import './deck.css';
import Publishing from './publishing.jsx';
import Workspace from './workspace.jsx';
import Studio from './studio.jsx';

const invoke = (command, args) => window.__TAURI__.core.invoke(command, args);
const zones = [['PKT', 'Asia/Karachi'], ['ET', 'America/New_York']];
const format = (stamp, zone) => new Intl.DateTimeFormat('en', {
  timeZone: zone, weekday: 'short', hour: 'numeric', minute: '2-digit', timeZoneName: 'short'
}).format(stamp * 1000);

function Metric({label, value, samples = [], maximum = 100}) {
  return <section className="card"><h2>{label}</h2><strong>{value}</strong>
    {samples.length > 0 && <div className="spark" aria-hidden="true">
      {samples.map((sample, index) => <progress key={index} value={sample} max={maximum}/>)}
    </div>}
  </section>;
}

function Deck() {
  const [samples, setSamples] = useState([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    let alive = true, timer;
    async function poll() {
      try {
        const next = await invoke('read_telemetry');
        if (alive) setSamples(items => {
          const last = items.at(-1);
          const elapsed = last && last.process_instance === next.process_instance
            ? next.sample_seconds - last.sample_seconds : 0;
          const cpu = elapsed > 0 ? Math.max(0, (next.cpu_seconds - last.cpu_seconds) * 100 / elapsed) : null;
          return [...(elapsed > 0 ? items.slice(-23) : []), {...next, cpu}];
        });
      } catch {
        if (alive) setSamples([]);
      }
      if (alive) timer = setTimeout(poll, 2500);
    }
    poll();
    const clock = setInterval(() => setNow(Date.now()), 1000);
    return () => { alive = false; clearTimeout(timer); clearInterval(clock); };
  }, []);
  const data = samples.at(-1);
  const state = data?.state ?? 'offline';
  const actions = {offline: ['start'], running: ['pause', 'drain'], paused: ['resume', 'drain']}[state] ?? [];
  const stamp = data?.next_publish;
  const minutes = stamp ? Math.max(0, Math.ceil((stamp * 1000 - now) / 60000)) : null;
  async function control(action) {
    setBusy(true);
    setError('');
    try { await invoke('deck_control', {action}); }
    catch (err) { setError(String(err)); }
    finally { setBusy(false); }
  }
  return <main>
    <header><div className="brand">Dispatch Desktop</div><h1>Command Deck</h1></header>
    <section className="card scheduler">
      <div><h2>Scheduler</h2><strong className={'state ' + state}>{state}</strong>
        {data?.job_active && <small>Job in progress</small>}</div>
      <div className="actions">{actions.map(action =>
        <button key={action} disabled={busy} onClick={() => control(action)}>{action === 'drain' ? 'Drain and stop' : action}</button>
      )}</div>
      {error && <p role="alert">{error}</p>}
    </section>
    <div className="metrics">
      <Metric label="Backend CPU" value={data?.cpu == null ? '—' : data.cpu.toFixed(1) + '%'}
        samples={samples.flatMap(item => item.cpu == null ? [] : [item.cpu])}/>
      <Metric label="Backend memory" value={data?.rss_kib == null ? '—' : Math.round(data.rss_kib / 1024) + ' MiB'}
        samples={samples.flatMap(item => item.rss_kib ?? [])} maximum={Math.max(1, ...samples.map(item => item.rss_kib ?? 0))}/>
      <Metric label="Gemini quota remaining" value={data?.gemini_remaining ?? 'Unavailable'}/>
    </div>
    <section className="card"><h2>Next Instagram publish</h2>
      <strong>{minutes === null ? 'No approved Reel scheduled' : minutes === 0 ? 'Due now' : `${Math.floor(minutes / 60)}h ${minutes % 60}m`}</strong>
      {stamp && <dl>{zones.map(([label, zone]) => <div key={label}><dt>{label}</dt><dd>{format(stamp, zone)}</dd></div>)}</dl>}
    </section>
  </main>;
}

function App() {
  const [tab, setTab] = useState('Command Deck');
  const browserTools = window.location.protocol === 'http:' && window.location.hostname === '127.0.0.1';
  return <>
    <nav className="studio-nav" aria-label="Workspace">{['Command Deck', 'Content Studio', 'Render Packs', 'Approvals', 'Calendar', 'Insights', 'Connections', 'Settings', 'Jobs', 'Logs', ...(browserTools ? ['Facebook and Instagram tools'] : [])].map(name =>
      <button key={name} aria-pressed={name === tab} onClick={() => setTab(name)}>{name}</button>)}</nav>
    {tab === 'Facebook and Instagram tools' ? <iframe title="Facebook and Instagram tools" className="platform-tools" src="/tools/"/> : tab === 'Command Deck'  ? <Deck/> : ['Content Studio', 'Render Packs'].includes(tab) ? <Studio catalog={tab === 'Render Packs'}/> : ['Settings', 'Jobs', 'Logs'].includes(tab) ? <Workspace key={tab} screen={tab}/> : <Publishing key={tab} screen={tab}/>}
  </>;
}

createRoot(document.getElementById('root')).render(<App/>);
