import React, {useEffect, useState} from 'react';
import {readSettings, saveSettings, readJobs} from './workspace-client';

const date = new Intl.DateTimeFormat('en-PK', {timeZone: 'Asia/Karachi', dateStyle: 'medium', timeStyle: 'short'});
const time = stamp => date.format(stamp * 1000);

export default function Workspace({screen}) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const isSettings = screen === 'Settings';
  const load = isSettings ? readSettings : readJobs;

  useEffect(() => {
    let active = true;
    load().then(result => { if (active) setData(result); })
      .catch(reason => { if (active) setError(String(reason)); });
    return () => { active = false; };
  }, [load]);

  async function run(operation, success) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await operation();
      setData(await load());
      setNotice(success);
    } catch (reason) {
      setError(String(reason));
    } finally {
      setBusy(false);
    }
  }

  return <main>
    <header><div className="brand">Dispatch Desktop</div><h1>{screen}</h1></header>
    {error && <p role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {!data && !error && <p role="status">Loading…</p>}
    {data && isSettings && <section className="card">
      <h2>Facebook draft generation</h2>
      <p>AI provider {data.provider || 'unconfigured'} · {data.verified ? 'Verified' : 'Unverified'}</p>
      <form onSubmit={event => {
        event.preventDefault();
        const values = new FormData(event.currentTarget);
        run(() => saveSettings({hours: Number(values.get('hours')), brief: values.get('brief')}), 'Settings saved.');
      }}>
        <label>Generate every (hours, 0 to pause) <input name="hours" type="number" required min="0" max="720" defaultValue={data.settings.hours}/></label>
        <label>Draft brief <textarea name="brief" required maxLength={4000} defaultValue={data.settings.brief}/></label>
        <button disabled={busy}>Save settings</button>
      </form>
    </section>}
    {!isSettings && <button disabled={busy} onClick={() => run(async () => {}, 'Updated.')}>Refresh</button>}
    {data && !isSettings && <section className="card">
      <h2>{screen === 'Logs' ? 'Latest recorded job states' : 'Scheduler jobs'}</h2>
      {!data.jobs.length && <p>No jobs recorded.</p>}
      {screen === 'Logs' ? <ul>{data.jobs.map(job =>
        <li key={job.id}>{time(job.updated_at)} PKT · {job.kind} #{job.id} · {job.state}</li>)}</ul>
        : <table><thead><tr><th>Job</th><th>State</th><th>Attempts</th><th>Scheduled (PKT)</th></tr></thead>
          <tbody>{data.jobs.map(job => <tr key={job.id}><td>{job.kind} #{job.id}</td><td>{job.state}</td>
            <td>{job.attempts}/{job.max_attempts}</td><td>{time(job.next_run_at)}</td></tr>)}</tbody></table>}
    </section>}
  </main>;
}
