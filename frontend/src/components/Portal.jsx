import { useEffect, useState } from 'react'
import './Portal.css'

async function request(path, body, token) {
  const response = await fetch('/api/' + path, {
    method: body ? 'POST' : 'GET',
    headers: {'Content-Type': 'application/json', ...(token ? { Authorization: 'Bearer ' + token } : {})},
    body: body ? JSON.stringify(body) : undefined,
    cache: 'no-store',
  })
  const data = await response.json()
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Check the required fields.')
  return data
}

function readImage(file) {
  return new Promise((resolve, reject) => {
    if (file.size > 2100000) return reject(new Error('Choose a photo smaller than 2.1 MB.'))
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result.split(',')[1])
    reader.onerror = () => reject(new Error('Could not read the photo.'))
    reader.readAsDataURL(file)
  })
}

const types = {menu:'Menu photo or link', special:'Lunch special or promotion', student_discount:'Student discount',
  happy_hour:'Happy hour', price:'Price correction', hours:'Operating hours', closure:'Closed restaurant',
  opening:'New restaurant', event:'Free food event'}

function Contribution({owner}) {
  const [kind,setKind] = useState(owner ? 'ownership' : 'menu')
  const [list,setList] = useState([])
  const [message,setMessage] = useState('')
  const [busy,setBusy] = useState(false)
  const choices = owner ? {ownership:'Request ownership verification',...types,withdraw:'Withdraw an offer'} : types
  useEffect(() => { request('listings').then(setList).catch(() => setMessage('Could not load restaurant listings.')) },[])
  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    const form = event.currentTarget
    try {
      const fields = Object.fromEntries([...new FormData(form)].filter(([,v]) => v !== ''))
      fields.role = owner ? 'restaurant' : 'community'
      fields.observed = Math.floor(new Date(fields.observed).getTime()/1000)
      if (fields.restaurant_id) fields.restaurant_id = Number(fields.restaurant_id)
      if (fields.ownership_id) fields.ownership_id = Number(fields.ownership_id)
      if (fields.photo.size) fields.photo = await readImage(fields.photo)
      else delete fields.photo
      const result = await request('contributions',fields)
      setMessage('Pending review · Request ' + result.id + (result.proof ? '. Give staff this verification code through your official business channel only — ' + result.challenge + '. Save this private key now. It is shown only once and works after staff verification. ' + result.proof : ''))
      form.reset()
      setKind(owner?'ownership':'menu')
    } catch (error) { setMessage(error.message) }
    finally { setBusy(false) }
  }
  return <>
    <h1>{owner ? 'Restaurant updates' : 'Share a food tip'}</h1>
    <p>{owner ? 'Staff verify ownership through an independent business contact. Each change goes through review.' : 'Help students find current prices and specials. Staff review each tip before it can appear.'}</p>
    <form onSubmit={submit}>
      <label>Update type<select name="kind" value={kind} onChange={e=>setKind(e.target.value)}>
        {Object.entries(choices).map(([key,label])=><option value={key} key={key}>{label}</option>)}
      </select></label>
      <label>Restaurant<select required={owner} name="restaurant_id">
        <option value="">Select a listing</option>
        {list.map(r=><option key={r.id} value={r.id}>{r.name} · #{r.id}</option>)}
      </select></label>
      {!owner && <label>New restaurant name, if missing<input name="suggestion" /></label>}
      {owner && kind!=='ownership' && <>
        <label>Approved request number<input type="number" name="ownership_id" required /></label>
        <label>Private key<input type="password" name="proof" autoComplete="off" required /></label>
      </>}
      <label>What did you see? Include the address and applicable dates and times.
        <textarea name="description" required minLength={5} maxLength={2000} rows={4} /></label>
      <label>Observed at, in your local time<input type="datetime-local" required name="observed" /></label>
      <label>Public source link<input name="url" type="url" required={kind==='ownership'} /></label>
      <label>Price in USD, if known<input name="price" inputMode="decimal" placeholder="8.95"/></label>
      <label>Restrictions or eligibility<input name="restrictions" maxLength={500} /></label>
      <label>Supporting photo · JPEG or PNG up to 2.1 MB<input name="photo" type="file" accept="image/jpeg,image/png" /></label>
      <p>Leave out names, faces, receipts and other personal information.</p>
      <button disabled={busy}>Send for review</button>
    </form>
    <p role="status">{message}</p>
  </>
}

function Records({title,rows,buttons}) {
  return <section><h2>{title}</h2>{!rows.length && <p>No records</p>}
    {rows.map(row=><article key={row.id}>
      <strong>#{row.id} {row.reason || row.kind || row.provider || row.state}</strong>
      <p>{Object.entries(row).filter(([k,v])=>k!=='id' && v!=null).map(([k,v])=>k+' '+(typeof v==='object'?JSON.stringify(v):String(v))).join(' · ')}</p>
      <div>{buttons(row)}</div>
    </article>)}
  </section>
}

function Dashboard() {
  const [token,setToken]=useState('')
  const [data,setData]=useState(null)
  const [detail,setDetail]=useState(null)
  const [message,setMessage]=useState('')
  const [challenge,setChallenge]=useState('')
  const [reason,setReason]=useState('')
  async function run(path='report',body) {
    try {
      const result=await request('ops/'+path,body,token)
      if (path==='report') setData(result)
      else if (!body) setDetail(result)
      else {
        setData(await request('ops/report',null,token))
        setReason('')
        setChallenge('')
      }
      setMessage(body?'Saved. Review the updated queues.':'')
    } catch(error){setMessage(error.message)}
  }
  function actions(entity,id,items) {
    return items.map(action=><button key={action} disabled={!reason.trim()}
      onClick={()=>run([entity,id,action].join('/'),{reason,challenge:entity==='submission'?challenge:undefined})}>{action}</button>)
  }
  function inspect(entity,id) {
    return <button onClick={()=>run(entity+'/'+id)}>View {entity}</button>
  }
  function download() {
    const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
    const a=document.createElement('a')
    a.href=url
    a.download='bitewise-health.json'
    a.click()
    URL.revokeObjectURL(url)
  }
  return <>
    <h1>Data health</h1>
    <form onSubmit={e=>{e.preventDefault();run()}}>
      <label>Admin token<input type="password" autoComplete="off" value={token} required onChange={e=>{setToken(e.target.value);setData(null);setDetail(null)}} /></label>
      <button>Load report</button>
    </form>
    <p role="status">{message}</p>
    {data && <>
      <button onClick={download}>Export JSON</button>
      <dl>{Object.entries(data.metrics).map(([k,v])=><div key={k}><dt>{k.replaceAll('_',' ')}</dt><dd>{v??'Unknown'}</dd></div>)}</dl>
      <details><summary>Coverage, history and job performance</summary>
        {['neighborhood_coverage','monthly_observations','price_trends','job_states','provider_failures','source_activity','recurring_candidates'].map(key=><div key={key}><h3>{key.replaceAll('_',' ')}</h3><pre>{JSON.stringify(data[key],null,2)}</pre></div>)}
      </details>
      <label>Decision reason required for changes<input value={reason} maxLength={255} onChange={e=>setReason(e.target.value)} /></label>
      <label>Verification code for ownership requests<input autoComplete="off" value={challenge} onChange={e=>setChallenge(e.target.value)} /></label>
      <p>Verify ownership through an independently obtained contact before approval. Retry and resume authorize polling again.</p>
      {detail && <dialog open aria-label="Private evidence"><button onClick={()=>setDetail(null)}>Close</button>
        {detail.photo && <img alt="Submitted supporting evidence" src={'data:image/jpeg;base64,'+detail.photo}/>}
        <pre>{JSON.stringify({...detail,photo:undefined},null,2)}</pre></dialog>}
      <Records title="Submissions" rows={data.submissions} buttons={r=><>{inspect('submission',r.id)}{actions('submission',r.id,['approve','reject'])}</>} />
      <Records title="Verification queue" rows={data.reviews} buttons={r=><>{r.evidence && inspect('evidence',r.evidence)}{actions('review',r.id,['approve','reject'])}</>} />
      <Records title="Sources" rows={data.sources} buttons={r=>actions('source',r.id,r.enabled?['disable',r.permitted?'refresh':'resume']:['enable'])} />
      <Records title="Recent jobs" rows={data.jobs} buttons={r=>actions('job',r.id,r.state==='failed'?['retry']:['running','retry','queued'].includes(r.state)?['cancel']:[])} />
      <Records title="Evidence" rows={data.evidence} buttons={r=>inspect('evidence',r.id)} />
      <details><summary>Publish a reviewed correction</summary>
        <form onSubmit={e=>{e.preventDefault();try {run('publish',{...JSON.parse(e.target.elements.payload.value),reason})} catch {setMessage('Invalid JSON')}}}>
          <label>Registration and snapshot JSON<textarea name="payload" required rows={10} /></label>
          <button disabled={!reason.trim()}>Submit evidence</button>
        </form>
      </details>
    </>}
  </>
}

export default function Portal({page}) {
  return <main className="portal"><a href="/">BiteWise home</a>
    {page==='/ops' ? <Dashboard/> : <Contribution owner={page==='/restaurant'}/>}
  </main>
}
