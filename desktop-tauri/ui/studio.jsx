import React, {useEffect, useState} from 'react';
import {Empty, Status} from './shared.jsx';

const run = (action, payload) => window.__TAURI__.core.invoke('render_packs', {action, payload});

export default function Studio({catalog}) {
  const [index, setIndex] = useState({models: [], packs: []});
  const [brief, setBrief] = useState('');
  const [plan, setPlan] = useState('');
  const [selected, setSelected] = useState([]);
  const [result, setResult] = useState(null);
  const [model, setModel] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);

  useEffect(() => {
    let active = true;
    run('list').then(data => { if (active) setIndex(data); })
      .catch(error => { if (active) setMessage({message: String(error), error: true}); });
    return () => { active = false; };
  }, []);

  async function perform(action) {
    setBusy(true);
    setMessage(null);
    try { await action(); }
    catch (error) { setMessage({message: String(error), error: true}); }
    finally { setBusy(false); }
  }

  return <>
    <Status feedback={message} busy={busy}/>
    {!catalog && <>
      <section className="card">
        <label>Creative brief<textarea rows="3" maxLength="8000" value={brief} onChange={e => setBrief(e.target.value)}/></label>
        <button disabled={busy || !brief.trim()} onClick={() => perform(async () =>
          setPlan(JSON.stringify(await run('plan', {brief}), null, 2)))}>Generate scene plan</button>
      </section>
      <section className="card">
        <label>Scene plan JSON<textarea rows="10" value={plan} onChange={e => setPlan(e.target.value)}/></label>
        <fieldset className="actions"><legend>Video models</legend>{index.models.map(id =>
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
            setMessage({message: 'Prompt copied.'});
          })}>Copy prompt</button></>}
      </section>}
    </>}
    {catalog && (index.packs.length === 0 ? <section className="card"><Empty title="No Render Packs to display"><a href="#studio">Create a Render Pack ↗</a></Empty></section> : index.packs.map(pack =>
      <section className="card" key={pack.pack_id}>
        <h2>{pack.pack_id}</h2><p className="pack-path">{pack.pack_path}</p>
        <p>{JSON.parse(pack.models_json).join(' · ')}</p>
        <label>Rating <select disabled={busy} value={pack.rating ?? ''} onChange={e => {
          const rating = Number(e.target.value);
          perform(async () => setIndex(await run('rate', {pack_id: pack.pack_id, rating})));
        }}><option value="" disabled>Unrated</option>
          {[1,2,3,4,5].map(score => <option key={score} value={score}>{score} / 5</option>)}</select></label>
      </section>))}
  </>;
}
