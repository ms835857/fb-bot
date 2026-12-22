import React, {useState} from 'react';
import {Empty, Panel, Status, SubmitForm, request, useAction, useResource} from './shared.jsx';

export function Blueprint({plan}) {
  return <div className="stack">
    <p><strong>Hook</strong> · {plan.hook}</p>
    {plan.scenes?.map((scene, index) => <details key={index}><summary>{scene.start}–{scene.end}s · {scene.beat}</summary>
      {Object.entries(scene).filter(([key]) => !['start', 'end', 'beat'].includes(key)).map(([key, value]) =>
        <p key={key}><strong>{key.replaceAll('_', ' ')}</strong> · {String(value)}</p>)}
    </details>)}
    {plan.first_comment && <p><strong>First comment</strong> · {plan.first_comment}</p>}
  </div>;
}

export default function ContentLab({platform, refresh}) {
  const resource = useResource('/api/content-lab');
  const action = useAction(resource.refresh);
  const [idea, setIdea] = useState('');
  const [output, setOutput] = useState(null);
  const ideas = resource.data?.ideas.filter(item => item.status === 'open') ?? [];
  return <Panel title="Idea Library" description="Save ideas for either channel and turn them into drafts.">
    <Status {...action} error={resource.error}/>
    <details><summary>Save a new idea</summary>
      <SubmitForm onSubmit={async (values, _, form) => {
        if (await action.run(() => request('/api/content-lab', {...values, action: 'create'}), 'Idea saved.')) form.reset();
      }}>
        <div className="form-grid"><label>Niche<input name="niche" maxLength="100" required/></label>
          <label>Idea title<input name="title" maxLength="140" required/></label></div>
        <label>Opening hook<input name="hook" maxLength="120" required/></label>
        <label>Angle<textarea name="angle" maxLength="1000" required/></label>
        <button className="primary" disabled={action.busy}>Save idea</button>
      </SubmitForm>
    </details>
    {ideas.length ? <SubmitForm onSubmit={async (values, verb) => {
      const result = await action.run(() => request('/api/content-lab', {
        action: verb || platform, idea_id: Number(values.idea_id), group_id: Number(values.group_id), rating: Number(values.rating),
      }), verb === 'rate' ? 'Rating saved.' : verb === 'archive' ? 'Idea archived.' : 'Draft added to the queue.');
      if (result && !verb) { setOutput(result); await refresh(); }
      if (result && verb === 'archive') setIdea('');
    }}>
      <label>Saved idea<select name="idea_id" value={idea} onChange={event => setIdea(event.target.value)} required>
        <option value="">Choose an idea</option>{ideas.map(item => <option value={item.idea_id} key={item.idea_id}>{item.niche} · {item.title}{item.rating ? ' · ' + item.rating + '/5' : ''}</option>)}</select></label>
      {platform === 'facebook' && <label>Target group<select name="group_id" required><option value="">Choose a saved group</option>
        {resource.data.groups.map(group => <option value={group.id} key={group.id}>{group.name}</option>)}</select></label>}
      <button type="submit" className="primary" disabled={action.busy || !idea}>Generate draft</button>
      <label>Rating<select name="rating" key={idea} defaultValue={ideas.find(item => String(item.idea_id) === idea)?.rating ?? 3}>{[1,2,3,4,5].map(score => <option key={score}>{score}</option>)}</select></label>
      <div className="actions"><button value="rate" formNoValidate disabled={action.busy || !idea}>Save rating</button><button value="archive" formNoValidate disabled={action.busy || !idea}>Archive idea</button></div>
    </SubmitForm> : <Empty title="No saved ideas to use"/>}
    {output?.plan && <Blueprint plan={output.plan}/>}
    {output?.visual_prompt && <label>Visual prompt<textarea value={output.visual_prompt} readOnly rows="4"/></label>}
  </Panel>;
}
