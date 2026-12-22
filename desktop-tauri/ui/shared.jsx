import React, {useCallback, useEffect, useRef, useState} from 'react';

export const isNative = Boolean(window.__TAURI__);
export const fields = form => Object.fromEntries(new FormData(form));
export const readable = value => String(value ?? '').replaceAll('_', ' ').replaceAll('-', ' ');
export const formatTime = (stamp, timeZone = 'Asia/Karachi') => stamp && new Intl.DateTimeFormat('en', {
  timeZone, dateStyle: 'medium', timeStyle: 'short',
}).format(stamp * 1000);

export async function request(path, body) {
  const options = body === undefined ? {} : body instanceof File
    ? {method: 'POST', headers: {'Content-Type': 'video/mp4'}, body}
    : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)};
  const response = await fetch(path, options);
  const result = await response.json().catch(() => null);
  if (!response.ok || !result) throw new Error(result?.error || 'Dispatch could not complete the local request.');
  return result;
}

export function useResource(path) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const revision = useRef(0);
  const refresh = useCallback(async () => {
    if (!path) return;
    const current = ++revision.current;
    try {
      const next = await request(path);
      if (revision.current === current) {
        setData(next);
        setError('');
      }
      return next;
    } catch (failure) {
      if (revision.current === current) setError(failure.message);
    }
  }, [path]);

  useEffect(() => {
    setData(null);
    setError('');
    refresh();
    return () => { revision.current += 1; };
  }, [refresh]);

  return {data, error, refresh};
}

export function useAction(refresh) {
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const working = useRef(false);
  async function run(operation, success = 'Changes saved.') {
    if (working.current) return;
    working.current = true;
    setBusy(true);
    setFeedback(null);
    try {
      const result = await operation();
      if (refresh) await refresh();
      const message = result?.dry_run ? 'Dry run completed.' : success;
      if (message) setFeedback({message});
      return result;
    } catch (error) {
      setFeedback({message: error.message || String(error), error: true});
    } finally {
      working.current = false;
      setBusy(false);
    }
  }
  return {busy, run, feedback};
}

export function Status({feedback, busy, error}) {
  const problem = error || (feedback?.error && feedback.message);
  if (problem) return <p className="notice error" role="alert">{problem}</p>;
  if (busy || feedback?.message) return <p className="notice" role="status">{busy ? 'Working…' : feedback.message}</p>;
  return null;
}

export function SubmitForm({onSubmit, children, ...props}) {
  return <form {...props} onSubmit={event => {
    event.preventDefault();
    onSubmit(fields(event.currentTarget), event.nativeEvent.submitter?.value, event.currentTarget);
  }}>{children}</form>;
}

export function Panel({title, description, action, children, className = ''}) {
  return <section className={'card ' + className}>
    {title && <div className="panel-heading"><div><h2>{title}</h2>{description && <p>{description}</p>}</div>{action}</div>}
    {children}
  </section>;
}

export function Empty({title, children, icon = '◫'}) {
  return <div className="empty"><span className="tile-icon" aria-hidden="true">{icon}</span><strong>{title}</strong>{children && <p>{children}</p>}</div>;
}

export function Badge({children, tone = ''}) {
  return <span className={'badge ' + tone}>{children}</span>;
}

export function External({href, children, ...props}) {
  if (!/^https?:\/\//i.test(href || '')) return null;
  return <a href={href} target="_blank" rel="noopener noreferrer" {...props}>{children}</a>;
}

export function Dialog({label, children, onClose}) {
  const ref = useRef(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog.showModal();
    return () => { if (dialog.open) dialog.close(); };
  }, []);
  return <dialog ref={ref} aria-label={label} onCancel={event => { event.preventDefault(); onClose(); }}>
    <div className="panel-heading"><h2>{label}</h2><button type="button" className="icon-button" aria-label="Close dialog" onClick={onClose}>×</button></div>
    {children}
  </dialog>;
}
