import React, {useEffect, useState} from 'react';
import './studio.css';

const run = (action, payload) => window.__TAURI__.core.invoke('render_packs', {action, payload});

export default function Studio({catalog}) {
  const [index, setIndex] = useState({models: [], packs: []});
  const [brief, setBrief] = useState('');
  const [plan, setPlan] = useState('');
  const [selected, setSelected] = useState([]);
  const [result, setResult] = useState(null);
  const [model, setModel] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');

  useEffect(() => {
    let active = true;
    run('list').then(data => { if (active) setIndex(data); })
      .catch(error => { if (active) setMessage(String(error)); });
    return () => { active = false; };
  }, []);

  async function perform(action) {
    setBusy(true);
    setMessage('');
    try { await action(); }
    catch (error) { setMessage(String(error)); }
    finally { setBusy(false); }
  }

  return <main className="studio">
    <h1>{catalog ? 'Render Packs' : 'Content Studio'}</h1>
    {!catalog && <>
      <section className="card">
        <label htmlFor="creative-brief">Creative brief</label>
        <textarea id="creative-brief" rows="3" maxLength="8000" value={brief} onChange={e => setBrief(e.target.value)}/>
        <button disabled={busy || !brief.trim()} onClick={() => perform(async () =>
          setPlan(JSON.stringify(await run('plan', {brief}), null, 2)))}>Generate scene plan</button>
      </section>
      <section className="card">
        <label htmlFor="scene-plan">Scene plan JSON</label>
        <textarea id="scene-plan" rows="10" value={plan} onChange={e => setPlan(e.target.value)}/>
        <fieldset><legend>Video models</legend>{index.models.map(id =>
          <label key={id}><input type="checkbox" checked={selected.includes(id)} onChange={() =>
            setSelected(previous => previous.includes(id) ? previous.filter(item => item !== id) : [...previous, id])}/>{id}</label>)}</fieldset>
        <button disabled={busy || !plan.trim() || !selected.length} onClick={() => perform(async () => {
          setResult(null);
          const output = await run('export', {plan: JSON.parse(plan), models: selected});
          setResult(output);
          setModel(Object.keys(output.prompts)[0] ?? '');
          if (output.path) setIndex(await run('list'));
        })}>Export Render Pack</button>
      </section>
      {result && <section className="card">
        <h2>{result.path ? 'Render Pack saved' : 'Review lint findings'}</h2>
        {result.path && <p className="pack-path">{result.path}</p>}
        {result.findings.length > 0 && <ul>{result.findings.map((finding, index) =>
          <li key={index}>{finding.model} · {finding.severity} · {finding.message}</li>)}</ul>}
        <div className="actions">{Object.keys(result.prompts).map(id =>
          <button key={id} aria-pressed={id === model} onClick={() => setModel(id)}>{id}</button>)}</div>
        {model && <><pre>{result.prompts[model]}</pre><button disabled={busy} onClick={() =>
          perform(async () => {
            await navigator.clipboard.writeText(result.prompts[model]);
            setMessage('Prompt copied.');
          })}>Copy prompt</button></>}
      </section>}
    </>}
    {catalog && (index.packs.length === 0 ? <p>No Render Packs yet.</p> : index.packs.map(pack =>
      <section className="card" key={pack.pack_id}>
        <h2>{pack.pack_id}</h2><p className="pack-path">{pack.pack_path}</p>
        <p>{JSON.parse(pack.models_json).join(' · ')}</p>
        <label>Rating <select disabled={busy} value={pack.rating ?? ''} onChange={e => {
          const rating = Number(e.target.value);
          perform(async () => setIndex(await run('rate', {pack_id: pack.pack_id, rating})));
        }}><option value="" disabled>Unrated</option>
          {[1,2,3,4,5].map(score => <option key={score} value={score}>{score} / 5</option>)}</select></label>
      </section>))}
    {busy && <p role="status">Working…</p>}
    {message && <p role="status">{message}</p>}
  </main>;
}
