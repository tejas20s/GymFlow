import { useEffect, useState } from 'react'
import { AreaChart, Area, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { LayoutDashboard, Users, Layers3, WalletCards, Clock3, QrCode, BarChart3, UserCog, Settings as SettingsIcon, Search, Plus, Bell, Menu, X, LogOut, Download, RotateCcw, CheckCircle2, AlertCircle } from 'lucide-react'
import './App.css'
import './PlatformAdmin.css'

type User = { name:string; role:string; gym:string; gym_id:number; demo:boolean; must_change_password:boolean }
type PlatformGym = {id:number;name:string;account_status:'active'|'suspended';subscription_plan:string;subscription_status:'trial'|'active'|'past_due'|'cancelled';subscription_end_date:string|null;registration_token:string;owner_name:string;owner_email:string;member_count:number}

const nav = [
  ['Dashboard', LayoutDashboard], ['Members', Users], ['Membership Plans', Layers3], ['Payments', WalletCards],
  ['Expiring Soon', Clock3], ['Personal Training', Layers3], ['QR Registration', QrCode], ['Reports', BarChart3], ['Staff', UserCog], ['Settings', SettingsIcon],
] as const

async function api(path:string, options:RequestInit = {}, tokenKey='gymflow_token') {
  const token = localStorage.getItem(tokenKey)
  const res = await fetch(`/api${path}`, { ...options, headers: { 'Content-Type':'application/json', ...(token ? {Authorization:`Bearer ${token}`} : {}), ...options.headers } })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(data.detail || 'Request failed')
  return data
}

function Login({onLogin}:{onLogin:(u:User)=>void}) {
  const [email,setEmail]=useState('')
  const [password,setPassword]=useState('')
  const [error,setError]=useState('')
  const [loading,setLoading]=useState(false)
  const [resetMode,setResetMode]=useState(false)
  const [resetCode,setResetCode]=useState('')
  const [resetCodeSent,setResetCodeSent]=useState(false)
  const [newPassword,setNewPassword]=useState('')
  async function submit(e:React.FormEvent) {
    e.preventDefault(); setLoading(true); setError('')
    if(resetMode){
      try{
        if(!resetCodeSent){
          await api('/auth/password-reset/request',{method:'POST',body:JSON.stringify({email})})
          setResetCodeSent(true)
        }else{
          await api('/auth/password-reset/verify',{method:'POST',body:JSON.stringify({email,code:resetCode,new_password:newPassword})})
          setResetMode(false)
          setResetCodeSent(false)
          setPassword(newPassword)
          setNewPassword('')
          setResetCode('')
          setError('Password reset successfully. Sign in with your new password.')
        }
      }catch(e){setError((e as Error).message)}finally{setLoading(false)}
      return
    }
    try {
      const data=await api('/auth/login',{method:'POST',body:JSON.stringify({email,password})})
      localStorage.setItem('gymflow_token',data.token); onLogin(data.user)
    } catch(e) { setError((e as Error).message) } finally { setLoading(false) }
  }
  return <div className="login-page">
    <div className="login-visual"><div className="brand-mark">GF</div><h1>GymFlow</h1><p>Simple operations. Stronger memberships.</p></div>
    <form className="login-card" onSubmit={submit}>
      <div className="login-brand"><div className="brand-mark small">GF</div><span>GymFlow</span></div>
      <h2>{resetMode?(resetCodeSent?'Verify reset code':'Reset password'):'Welcome back'}</h2><p className="muted">{resetMode?'Use the email linked to your gym staff account.':'Sign in to manage your gym'}</p>
      {error && <div className="alert error"><AlertCircle size={16}/>{error}</div>}
      <label>Email address<input value={email} onChange={e=>setEmail(e.target.value)} type="email" required /></label>
      {!resetMode&&<label>Password<input value={password} onChange={e=>setPassword(e.target.value)} type="password" required /></label>}
      {resetMode&&resetCodeSent&&<><label>6-digit code<input value={resetCode} onChange={e=>setResetCode(e.target.value)} maxLength={6} required/></label><label>New password (at least 12 characters)<input value={newPassword} onChange={e=>setNewPassword(e.target.value)} type="password" minLength={12} required/></label></>}
      <button className="primary full" disabled={loading}>{loading?'Please wait…':resetMode?(resetCodeSent?'Reset password':'Send reset code'):'Sign in'}</button>
      <p className="login-admin-link"><button type="button" className="text-button" onClick={()=>{setResetMode(!resetMode);setResetCodeSent(false);setError('')}}>{resetMode?'Back to sign in':'Forgot password?'}</button></p>
      <p className="login-admin-link"><a href="/super-admin">Platform administrator sign in</a></p>
    </form>
  </div>
}

function Modal({title,children,onClose}:{title:string;children:React.ReactNode;onClose:()=>void}) {
  return <div className="modal-backdrop"><div className="modal"><div className="modal-head"><h3>{title}</h3><button className="icon-button" onClick={onClose}><X size={18}/></button></div>{children}</div></div>
}

function App() {
  const path=window.location.pathname
  if(path.startsWith('/register/')) return <PublicRegistration token={path.split('/').pop()||''}/>
  if(path.startsWith('/super-admin')) return <PlatformAdmin/>
  if(path.startsWith('/member')) return <MemberPortal/>
  return <GymApp/>
}

function GymApp() {
  const [user,setUser]=useState<User|null>(null)
  const [page,setPage]=useState('Dashboard')
  const [mobileNav,setMobileNav]=useState(false)
  useEffect(() => {
    if (window.location.pathname === '/') {
      window.history.replaceState({}, '', '/login')
    }
  }, [])
  useEffect(()=>{ if(localStorage.getItem('gymflow_token')) api('/auth/me').then(setUser).catch(()=>localStorage.removeItem('gymflow_token')) },[])
  if(!user) return <Login onLogin={setUser}/>
  if(user.must_change_password) return <ChangePassword onChanged={()=>setUser({...user,must_change_password:false})}/>
  if(user.role==='trainer') return <TrainerPortal user={user}/>
  return <div className="app-shell">
    {mobileNav && <div className="nav-overlay" onClick={()=>setMobileNav(false)}/>}
    <aside className={mobileNav?'sidebar open':'sidebar'}>
      <div className="sidebar-brand"><div className="brand-mark">GF</div><div><strong>GymFlow</strong><small>{user.gym}</small></div></div>
      <nav>{nav.map(([label,Icon])=><button key={label} className={page===label?'active':''} onClick={()=>{setPage(label);setMobileNav(false)}}><Icon size={19}/><span>{label}</span></button>)}</nav>
      <button className="logout" onClick={async()=>{try{await api('/auth/logout',{method:'POST'})}catch{}localStorage.removeItem('gymflow_token');setUser(null)}}><LogOut size={18}/> Sign out</button>
    </aside>
    <main>
      <header className="topbar"><button className="menu-button" onClick={()=>setMobileNav(true)}><Menu size={22}/></button><div><small>Welcome back</small><strong>{user.name}</strong></div><div className="top-actions">{user.demo&&<span className="demo-badge">DEMO MODE</span>}<button className="icon-button"><Bell size={18}/></button><div className="avatar">{user.name.split(' ').map(s=>s[0]).join('').slice(0,2)}</div></div></header>
      <div className="content">{page==='Dashboard'&&<Dashboard setPage={setPage}/>} {page==='Members'&&<Members/>} {page==='Membership Plans'&&<Plans/>} {page==='Payments'&&<Payments/>} {page==='Expiring Soon'&&<Expiry/>} {page==='Personal Training'&&<PersonalTraining/>} {page==='QR Registration'&&<QR/>} {page==='Reports'&&<Reports/>} {page==='Staff'&&<Staff/>} {page==='Settings'&&<Settings/>}</div>
    </main>
  </div>
}

function ChangePassword({onChanged}:{onChanged:()=>void}) {
  const [error,setError]=useState('')
  const [saving,setSaving]=useState(false)
  async function submit(e:React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setError('')
    setSaving(true)
    const form=new FormData(e.currentTarget)
    const currentPassword=String(form.get('current_password')||'')
    const newPassword=String(form.get('new_password')||'')
    if(newPassword!==String(form.get('confirm_password')||'')){setError('The new passwords do not match');setSaving(false);return}
    try {
      const result=await api('/auth/change-password',{method:'POST',body:JSON.stringify({current_password:currentPassword,new_password:newPassword})})
      localStorage.setItem('gymflow_token',result.token)
      onChanged()
    } catch(e){setError((e as Error).message)} finally{setSaving(false)}
  }
  return <div className="login-page"><div className="login-visual"><div className="brand-mark">GF</div><h1>GymFlow</h1><p>Secure your account before continuing.</p></div>
    <form className="login-card" onSubmit={submit}><h2>Set a new password</h2><p className="muted">Replace the temporary password to continue.</p>
      {error&&<div className="alert error"><AlertCircle size={16}/>{error}</div>}
      <label>Temporary password<input name="current_password" type="password" required/></label>
      <label>New password (at least 12 characters)<input name="new_password" type="password" minLength={12} required/></label>
      <label>Confirm new password<input name="confirm_password" type="password" minLength={12} required/></label>
      <button className="primary full" disabled={saving}>{saving?'Saving…':'Change password'}</button>
    </form></div>
}

function MemberPortal() {
  const [data,setData]=useState<any>(null)
  const [registrationToken,setRegistrationToken]=useState('')
  const [phone,setPhone]=useState('')
  const [email,setEmail]=useState('')
  const [password,setPassword]=useState('')
  const [activationCode,setActivationCode]=useState('')
  const [error,setError]=useState('')
  const [loading,setLoading]=useState(false)
  const [setupMode,setSetupMode]=useState(false)
  const [activationRequested,setActivationRequested]=useState(false)
  async function login(e:React.FormEvent){
    e.preventDefault()
    setLoading(true)
    setError('')
    try{
      if(setupMode){
        const activation={registration_token:registrationToken,phone,email}
        if(!activationRequested){
          await api('/member/auth/setup/request',{method:'POST',body:JSON.stringify(activation)})
          setActivationRequested(true)
          setError('')
          alert('If those details match an eligible member, a verification code was sent to the registered email.')
        }else{
          await api('/member/auth/setup/verify',{method:'POST',body:JSON.stringify({...activation,code:activationCode,password})})
          setSetupMode(false)
          setActivationRequested(false)
          setActivationCode('')
          setPassword('')
          alert('Member account activated. Sign in with your new password.')
        }
        return
      }
      const result=await api('/member/auth/login',{method:'POST',body:JSON.stringify({registration_token:registrationToken,email,password})},'gymflow_member_token')
      localStorage.setItem('gymflow_member_token',result.token)
      setData(await api('/member/dashboard',{},'gymflow_member_token'))
    }catch(e){setError((e as Error).message)}finally{setLoading(false)}
  }
  useEffect(()=>{
    if(localStorage.getItem('gymflow_member_token')) api('/member/dashboard',{},'gymflow_member_token').then(setData).catch(()=>localStorage.removeItem('gymflow_member_token'))
  },[])
  if(data)return <div className="member-portal-shell"><header className="platform-header"><div className="sidebar-brand"><div className="brand-mark">GF</div><div><strong>{data.gym.name}</strong><small>Member portal</small></div></div><button className="secondary" onClick={()=>{localStorage.removeItem('gymflow_member_token');setData(null)}}><LogOut size={16}/> Sign out</button></header><main className="platform-content"><div className="page-heading"><div><h1>Hello, {data.member.name}</h1><p>View your memberships, payments, and personal training.</p></div></div><div className="member-profile-grid"><section className="member-detail-card"><h4>Memberships</h4>{data.memberships.map((m:any,i:number)=><div className="membership-history-row" key={i}><strong>{m.plan}</strong><span>{m.start} to {m.expiry}</span><span className={`status ${m.active?'active':'expired'}`}>{m.active?'Active':'Inactive'}</span></div>)}</section><section className="member-detail-card"><h4>Payment history</h4>{data.payments.map((p:any)=><div className="payment-history-row" key={p.id}><div><strong>#{String(p.id).padStart(6,'0')}</strong><small>{p.date} · {p.method}</small></div><div><strong>₹{p.received}</strong><small>{p.status}</small></div></div>)}</section></div><section className="panel"><h3>Personal training</h3>{data.pt_plans.length?data.pt_plans.map((p:any)=><div className="membership-history-row" key={p.id}><div><strong>{p.name}</strong><small>{p.trainer}</small></div><span>{p.completed_sessions}/{p.total_sessions} sessions · {p.expiry_date}</span></div>):<p className="muted">No personal training plan is assigned.</p>}</section></main></div>
  return <div className="login-page"><div className="login-visual"><div className="brand-mark">GF</div><h1>Member Portal</h1><p>View membership, payments, and personal training.</p></div><form className="login-card" onSubmit={login}><h2>{setupMode?'Activate member account':'Member sign in'}</h2><p className="muted">{setupMode?'Use the gym code from your registration link and verify the email registered with your gym.':'Use the gym code and email registered with your gym.'}</p>{error&&<div className="alert error"><AlertCircle size={16}/>{error}</div>}<label>Gym registration code<input value={registrationToken} onChange={e=>setRegistrationToken(e.target.value)} required/></label>{setupMode&&<label>Registered mobile number<input value={phone} onChange={e=>setPhone(e.target.value)} type="tel" required/></label>}<label>Email<input value={email} onChange={e=>setEmail(e.target.value)} type="email" required/></label>{setupMode&&activationRequested&&<label>6-digit verification code<input value={activationCode} onChange={e=>setActivationCode(e.target.value)} inputMode="numeric" maxLength={6} required/></label>}{(!setupMode||activationRequested)&&<label>{setupMode?'New password':'Password'}<input value={password} onChange={e=>setPassword(e.target.value)} type="password" minLength={12} required/></label>}<button className="primary full" disabled={loading}>{loading?'Please wait…':setupMode?(activationRequested?'Verify and activate':'Send verification code'):'Sign in'}</button>{setupMode&&activationRequested&&<p className="login-admin-link"><button type="button" className="text-button" onClick={()=>{setActivationRequested(false);setActivationCode('');setError('')}}>Use different account details</button></p>}<p className="login-admin-link"><button type="button" className="text-button" onClick={()=>{setSetupMode(!setupMode);setActivationRequested(false);setActivationCode('');setError('')}}>{setupMode?'Already activated? Sign in':'First time? Activate account'}</button></p><p className="login-admin-link"><a href="/login">Gym staff sign in</a></p></form></div>
}

function TrainerPortal({user}:{user:User}) {
  const [rows,setRows]=useState<any[]>([])
  const [error,setError]=useState('')
  const [activePlan,setActivePlan]=useState<number|null>(null)
  const [notes,setNotes]=useState('')
  useEffect(()=>{api('/trainer/pt-plans').then(setRows).catch(e=>setError(e.message))},[])
  async function saveSession(e:React.FormEvent){
    e.preventDefault()
    if(!activePlan)return
    try{
      await api(`/pt-plans/${activePlan}/sessions`,{method:'POST',body:JSON.stringify({session_date:new Date().toISOString().slice(0,10),notes})})
      setRows(await api('/trainer/pt-plans'))
      setNotes('')
      setActivePlan(null)
    }catch(e){setError((e as Error).message)}
  }
  return <div className="trainer-shell"><header className="platform-header"><div className="sidebar-brand"><div className="brand-mark">GF</div><div><strong>Trainer Portal</strong><small>{user.gym}</small></div></div><button className="secondary" onClick={async()=>{try{await api('/auth/logout',{method:'POST'})}catch{}localStorage.removeItem('gymflow_token');location.href='/login'}}><LogOut size={16}/> Sign out</button></header><main className="platform-content"><div className="page-heading"><div><h1>Assigned personal training</h1><p>Only your assigned members and PT plans are shown.</p></div></div>{error&&<div className="alert error">{error}</div>}<div className="trainer-plan-grid">{rows.map(plan=><section className="panel trainer-plan-card" key={plan.id}><h3>{plan.member}</h3><p>{plan.name}</p><div className="trainer-progress"><strong>{plan.completed_sessions}/{plan.total_sessions}</strong><span>sessions complete</span></div><p>{plan.start_date} to {plan.expiry_date}</p><button className="primary" disabled={plan.remaining_sessions===0} onClick={()=>setActivePlan(plan.id)}><Plus size={16}/> Record session</button></section>)}</div>{!rows.length&&<section className="panel"><p className="muted">No PT plans are assigned to you.</p></section>}{activePlan&&<Modal title="Record training session" onClose={()=>setActivePlan(null)}><form className="form-grid" onSubmit={saveSession}><label>Session notes<textarea value={notes} onChange={e=>setNotes(e.target.value)} rows={4}/></label><div className="modal-actions"><button type="button" className="secondary" onClick={()=>setActivePlan(null)}>Cancel</button><button className="primary">Save session</button></div></form></Modal>}</main></div>
}

function PlatformAdmin() {
  const [authenticated,setAuthenticated]=useState(false)
  const [checking,setChecking]=useState(true)
  const [rows,setRows]=useState<PlatformGym[]>([])
  const [modal,setModal]=useState(false)
  const [error,setError]=useState('')
  const [message,setMessage]=useState('')
  const tokenKey='gymflow_platform_token'
  async function loadGyms(){try{setRows(await api('/platform/gyms',{},tokenKey));setError('')}catch(e){setError((e as Error).message)}}
  useEffect(()=>{if(!localStorage.getItem(tokenKey)){setChecking(false);return}api('/platform/auth/me',{},tokenKey).then(()=>setAuthenticated(true)).catch(()=>localStorage.removeItem(tokenKey)).finally(()=>setChecking(false))},[])
  useEffect(()=>{if(authenticated)loadGyms()},[authenticated])
  async function updateGym(gym:PlatformGym){try{const saved=await api(`/platform/gyms/${gym.id}`,{method:'PUT',body:JSON.stringify({account_status:gym.account_status,subscription_plan:gym.subscription_plan,subscription_status:gym.subscription_status,subscription_end_date:gym.subscription_end_date||null})},tokenKey);setRows(current=>current.map(row=>row.id===gym.id?saved:row));setMessage(`${gym.name} account updated`);setError('')}catch(e){setError((e as Error).message)}}
  async function createGym(payload:Record<string,string>){try{const created=await api('/platform/gyms',{method:'POST',body:JSON.stringify({...payload,subscription_end_date:payload.subscription_end_date||null})},tokenKey);setRows(current=>[created,...current]);setModal(false);setMessage(created.owner_welcome_email?.sent?`Created ${created.name}. Login details were emailed to ${created.owner_email}.`:`Created ${created.name}, but the welcome email could not be sent. Share the login details securely.`);setError('')}catch(e){setError((e as Error).message)}}
  function changeGym(id:number,field:keyof PlatformGym,value:string){setRows(current=>current.map(row=>row.id===id?{...row,[field]:value}:row))}
  if(checking)return <div className="loading">Checking administrator session…</div>
  if(!authenticated)return <PlatformLogin onLogin={()=>setAuthenticated(true)}/>
  return <div className="platform-shell"><header className="platform-header"><div className="sidebar-brand"><div className="brand-mark">GF</div><div><strong>GymFlow</strong><small>Platform administration</small></div></div><button className="secondary" onClick={()=>{localStorage.removeItem(tokenKey);setAuthenticated(false)}}><LogOut size={16}/> Sign out</button></header>
    <main className="platform-content"><div className="page-heading"><div><h1>Gyms</h1><p>Create customer accounts and manage subscriptions.</p></div><button className="primary" onClick={()=>setModal(true)}><Plus size={17}/> Add gym</button></div>
      {error&&<div className="alert error">{error}</div>}{message&&<div className="alert success">{message}</div>}
      <section className="panel"><div className="table-wrap"><table><thead><tr><th>Gym / owner</th><th>Members</th><th>Plan</th><th>Subscription</th><th>Access</th><th>Renewal date</th><th></th></tr></thead><tbody>{rows.map(gym=><tr key={gym.id}><td><strong>{gym.name}</strong><small className="platform-owner">{gym.owner_name} · {gym.owner_email}</small><a className="platform-registration" href={`/register/${gym.registration_token}`} target="_blank" rel="noreferrer">Registration page</a></td><td>{gym.member_count}</td><td><input className="platform-input" value={gym.subscription_plan} onChange={e=>changeGym(gym.id,'subscription_plan',e.target.value)}/></td><td><select className="platform-select" value={gym.subscription_status} onChange={e=>changeGym(gym.id,'subscription_status',e.target.value)}><option value="trial">Trial</option><option value="active">Active</option><option value="past_due">Past due</option><option value="cancelled">Cancelled</option></select></td><td><select className="platform-select" value={gym.account_status} onChange={e=>changeGym(gym.id,'account_status',e.target.value)}><option value="active">Active</option><option value="suspended">Suspended</option></select></td><td><input className="platform-input" type="date" value={gym.subscription_end_date||''} onChange={e=>changeGym(gym.id,'subscription_end_date',e.target.value)}/></td><td><button className="secondary small" onClick={()=>updateGym(gym)}>Save</button></td></tr>)}</tbody></table></div>{!rows.length&&<p className="muted">No gym accounts yet.</p>}</section>
    </main>{modal&&<Modal title="Create a gym account" onClose={()=>setModal(false)}><PlatformGymForm onCancel={()=>setModal(false)} onSubmit={createGym}/></Modal>}
  </div>
}

function PlatformLogin({onLogin}:{onLogin:()=>void}) {
  const [email,setEmail]=useState(''),[password,setPassword]=useState(''),[error,setError]=useState(''),[loading,setLoading]=useState(false)
  async function submit(e:React.FormEvent){e.preventDefault();setLoading(true);setError('');try{const result=await api('/platform/auth/login',{method:'POST',body:JSON.stringify({email,password})});localStorage.setItem('gymflow_platform_token',result.token);onLogin()}catch(e){setError((e as Error).message)}finally{setLoading(false)}}
  return <div className="login-page"><div className="login-visual"><div className="brand-mark">GF</div><h1>GymFlow</h1><p>Platform administration</p></div><form className="login-card" onSubmit={submit}><div className="login-brand"><div className="brand-mark small">GF</div><span>GymFlow Admin</span></div><h2>Administrator sign in</h2><p className="muted">Manage customer gym accounts.</p>{error&&<div className="alert error"><AlertCircle size={16}/>{error}</div>}<label>Email address<input value={email} onChange={e=>setEmail(e.target.value)} type="email" required/></label><label>Password<input value={password} onChange={e=>setPassword(e.target.value)} type="password" required/></label><button className="primary full" disabled={loading}>{loading?'Signing in…':'Sign in'}</button><p className="login-admin-link"><a href="/login">Back to gym sign in</a></p></form></div>
}

function PlatformGymForm({onCancel,onSubmit}:{onCancel:()=>void;onSubmit:(payload:Record<string,string>)=>void}) {
  function submit(e:React.FormEvent<HTMLFormElement>){e.preventDefault();const form=new FormData(e.currentTarget);onSubmit({gym_name:String(form.get('gym_name')||''),owner_name:String(form.get('owner_name')||''),owner_email:String(form.get('owner_email')||''),owner_password:String(form.get('owner_password')||''),subscription_plan:String(form.get('subscription_plan')||''),subscription_status:String(form.get('subscription_status')||'trial'),subscription_end_date:String(form.get('subscription_end_date')||'')})}
  return <form className="form-grid" onSubmit={submit}><label>Gym name<input name="gym_name" required/></label><label>Owner name<input name="owner_name" required/></label><label>Owner email<input name="owner_email" type="email" required/></label><label>Temporary password<input name="owner_password" type="password" minLength={12} required/><small>Use a unique password and share it privately.</small></label><label>Subscription plan<input name="subscription_plan" defaultValue="Starter" required/></label><label>Subscription status<select name="subscription_status"><option value="trial">Trial</option><option value="active">Active</option><option value="past_due">Past due</option><option value="cancelled">Cancelled</option></select></label><label>Renewal date (optional)<input name="subscription_end_date" type="date"/></label><div className="modal-actions"><button type="button" className="secondary" onClick={onCancel}>Cancel</button><button className="primary">Create account</button></div></form>
}

function Dashboard({setPage}:{setPage:(p:string)=>void}) {
  const [data,setData]=useState<any>(null); const [error,setError]=useState('')
  useEffect(()=>{api('/dashboard').then(setData).catch(e=>setError(e.message))},[])
  if(error)return <div className="alert error">{error}</div>; if(!data)return <div className="loading">Loading dashboard…</div>
  const s=data.stats
  const cards=[['Total Members',s.total,'all'],['Active Members',s.active,'active'],['Expired Members',s.expired,'expired'],['Expiring in 3 Days',s.expiring,'expiring'],['Pending Payments','₹'+s.pending,'pending'],["Today's Collection",'₹'+s.today,'today'],['Monthly Revenue','₹'+s.monthly,'monthly']]
  const chart=[{name:'Jan',value:42},{name:'Feb',value:58},{name:'Mar',value:65},{name:'Apr',value:72},{name:'May',value:s.monthly/100||68},{name:'Jun',value:86}]
  return <>
    <div className="page-heading"><div><h1>Dashboard</h1><p>Here is what is happening at your gym today.</p></div><div className="heading-actions"><button className="secondary" onClick={()=>setPage('QR Registration')}><QrCode size={17}/> Generate QR</button><button className="primary" onClick={()=>setPage('Members')}><Plus size={17}/> Add Member</button></div></div>
    <div className="stat-grid">{cards.map(([label,value,key])=><div className={`stat-card ${key}`} key={String(key)}><div className="stat-label">{label}</div><strong>{value}</strong><span className="stat-trend">Updated live</span></div>)}</div>
    <div className="dashboard-grid"><section className="panel chart-panel"><div className="panel-head"><div><h3>Monthly revenue</h3><p>Revenue overview</p></div><button className="text-button">This year</button></div><div className="chart"><ResponsiveContainer width="100%" height="100%"><AreaChart data={chart}><defs><linearGradient id="colorRevenue" x1="0" y1="0" x2="0" y2="1"><stop offset="5%" stopColor="#711D35" stopOpacity={0.25}/><stop offset="95%" stopColor="#711D35" stopOpacity={0}/></linearGradient></defs><XAxis dataKey="name" axisLine={false} tickLine={false}/><YAxis axisLine={false} tickLine={false}/><Tooltip/><Area type="monotone" dataKey="value" stroke="#711D35" fill="url(#colorRevenue)" strokeWidth={3}/></AreaChart></ResponsiveContainer></div></section>
    <section className="panel recent"><div className="panel-head"><div><h3>Recent payments</h3><p>Latest transactions</p></div></div>{data.recent_payments.map((p:any)=><div className="list-row" key={p.id}><div className="initial">{p.member?.char? p.member.charAt(0):p.member[0]}</div><div><strong>{p.member}</strong><small>{p.method} · {p.date}</small></div><b>₹{p.received}</b></div>)}</section></div>
    <section className="panel"><div className="panel-head"><div><h3>Expiring soon</h3><p>Members needing renewal</p></div><button className="text-button" onClick={()=>setPage('Expiring Soon')}>View all</button></div><div className="table-wrap"><table><thead><tr><th>Member</th><th>Phone</th><th>Plan</th><th>Expiry</th><th>Status</th></tr></thead><tbody>{data.expiring.map((m:any)=><tr key={m.id}><td><strong>{m.name}</strong></td><td>{m.phone}</td><td>{m.plan}</td><td>{m.expiry}</td><td><span className={`status ${m.status}`}>{m.status}</span></td></tr>)}</tbody></table></div></section>
  </>
}

function Members() {
  const [rows,setRows]=useState<any[]>([]);const [search,setSearch]=useState('');const [status,setStatus]=useState('');const [modal,setModal]=useState(false);const [plans,setPlans]=useState<any[]>([])
  const [selectedMember,setSelectedMember]=useState<number|null>(null)
  const [detail,setDetail]=useState<any>(null)
  const [renewing,setRenewing]=useState(false)
  const [renewPlan,setRenewPlan]=useState('')
  const [renewDate,setRenewDate]=useState(new Date().toISOString().slice(0,10))
  const [renewPaid,setRenewPaid]=useState('')
  const [renewMethod,setRenewMethod]=useState('Cash')
  const [renewReference,setRenewReference]=useState('')
  const [detailError,setDetailError]=useState('')
  const load=()=>api(`/members?search=${encodeURIComponent(search)}&status=${status}`).then(setRows).catch(()=>{})
  useEffect(()=>{load();api('/plans').then(setPlans)},[])
  async function openMember(memberId:number){
    setSelectedMember(memberId)
    setDetail(null)
    setDetailError('')
    try{setDetail(await api(`/members/${memberId}`))}catch(e){setDetailError((e as Error).message)}
  }
  async function renew(e:React.FormEvent){
    e.preventDefault()
    if(!selectedMember || !renewPlan){return}
    try{
      const result=await api(`/members/${selectedMember}/renew`,{method:'POST',body:JSON.stringify({
        plan_id:Number(renewPlan),
        renewal_date:renewDate,
        amount_received:Number(renewPaid||0),
        payment_method:renewMethod,
        reference:renewReference,
      })})
      setRenewing(false)
      setDetail(await api(`/members/${selectedMember}`))
      setDetailError('')
      alert(`Membership renewed: ${result.membership.start} to ${result.membership.expiry}`)
      load()
    }catch(e){setDetailError((e as Error).message)}
  }
  async function submit(e:React.FormEvent<HTMLFormElement>) {e.preventDefault();const f=new FormData(e.currentTarget);try{await api('/members',{method:'POST',body:JSON.stringify({name:f.get('name'),phone:f.get('phone'),email:f.get('email'),plan_id:Number(f.get('plan'))||null,start_date:f.get('start'),consent_whatsapp:f.get('consent')==='on'})});setModal(false);load()}catch(e){alert((e as Error).message)}}
  return <>
    <div className="page-heading"><div><h1>Members</h1><p>Manage registrations, renewals, and payment history.</p></div><button className="primary" onClick={()=>setModal(true)}><Plus size={17}/> Add Member</button></div>
    <section className="panel"><div className="toolbar"><div className="search"><Search size={17}/><input value={search} onChange={e=>setSearch(e.target.value)} onKeyUp={e=>e.key==='Enter'&&load()} placeholder="Search name or mobile"/></div><select value={status} onChange={e=>{setStatus(e.target.value)}}><option value="">All statuses</option><option value="active">Active</option><option value="expired">Expired</option><option value="expiring">Expiring soon</option></select><button className="secondary" onClick={load}>Search</button></div><div className="table-wrap"><table><thead><tr><th>Member ID</th><th>Name</th><th>WhatsApp</th><th>Plan</th><th>Expiry</th><th>Status</th><th>Fee</th><th></th></tr></thead><tbody>{rows.map(m=><tr key={m.id}><td>#GF-{String(m.id).padStart(4,'0')}</td><td><button className="member-name-button" onClick={()=>openMember(m.id)}><strong>{m.name}</strong><small>View profile & payments</small></button></td><td>{m.phone}</td><td>{m.plan}</td><td>{m.expiry||'-'}</td><td><span className={`status ${m.status}`}>{m.status}</span></td><td><span className={`status ${m.fee==='Paid'?'paid':'pending'}`}>{m.fee}</span></td><td><button className="icon-button" onClick={async()=>{if(confirm('Archive this member?')){await api('/members/'+m.id,{method:'DELETE'});load()}}}><X size={15}/></button></td></tr>)}</tbody></table></div></section>
    {modal&&<Modal title="Add new member" onClose={()=>setModal(false)}><form className="form-grid" onSubmit={submit}><label>Full name<input name="name" required/></label><label>WhatsApp number<input name="phone" required/></label><label>Email<input name="email" type="email"/></label><label>Membership plan<select name="plan"><option value="">Select plan</option>{plans.map(p=><option value={p.id} key={p.id}>{p.name} — ₹{p.price}</option>)}</select></label><label>Start date<input name="start" type="date" defaultValue={new Date().toISOString().slice(0,10)}/></label><label className="checkbox"><input name="consent" type="checkbox"/> WhatsApp reminder consent</label><div className="modal-actions"><button type="button" className="secondary" onClick={()=>setModal(false)}>Cancel</button><button className="primary">Register Member</button></div></form></Modal>}
    {selectedMember&&<Modal title={detail?.member?.name||'Member profile'} onClose={()=>{setSelectedMember(null);setDetail(null);setRenewing(false);setDetailError('')}}>
      {detailError&&<div className="alert error"><AlertCircle size={16}/>{detailError}</div>}
      {!detail?<div className="loading">Loading member profile…</div>:<>
        <div className="member-profile-summary"><div className="avatar">{detail.member.name.split(' ').map((s:string)=>s[0]).join('').slice(0,2)}</div><div><strong>{detail.member.name}</strong><p>{detail.member.phone} · {detail.member.email||'No email'}</p></div><span className={`status ${detail.member.status}`}>{detail.member.status}</span></div>
        <div className="member-profile-grid">
          <section className="member-detail-card"><h4>Current membership</h4><strong>{detail.member.plan}</strong><p>{detail.member.start||'-'} to {detail.member.expiry||'-'}</p></section>
          <section className="member-detail-card"><h4>Payment status</h4><strong>{detail.member.fee}</strong><p>View the complete payment history below.</p></section>
        </div>
        <div className="member-detail-section"><div className="panel-head"><h3>Payment history</h3><button className="primary small" onClick={()=>setRenewing(true)}><RotateCcw size={14}/> Renew membership</button></div>{detail.payments.length?detail.payments.map((p:any)=><div className="payment-history-row" key={p.id}><div><strong>#{String(p.id).padStart(6,'0')}</strong><small>{p.date} · {p.method}</small></div><div><strong>₹{p.received}</strong><small>{p.status} · Remaining ₹{p.remaining}</small></div></div>):<p className="muted">No payment history yet.</p>}</div>
        <div className="member-detail-section"><h3>Membership history</h3>{detail.memberships.length?detail.memberships.map((m:any,i:number)=><div className="membership-history-row" key={i}><strong>{m.plan}</strong><span>{m.start} to {m.expiry}</span></div>):<p className="muted">No membership history yet.</p>}</div>
        {renewing&&<form className="renewal-form form-grid" onSubmit={renew}>
          <h3>Renew membership</h3>
          <label>Membership plan<select value={renewPlan} onChange={e=>setRenewPlan(e.target.value)} required><option value="">Select plan</option>{plans.map(p=><option value={p.id} key={p.id}>{p.name} — ₹{p.price} / {p.duration_days} days</option>)}</select></label>
          <label>Renewal date<input type="date" value={renewDate} onChange={e=>setRenewDate(e.target.value)} required/></label>
          <label>Amount received (₹)<input type="number" min="0" value={renewPaid} onChange={e=>setRenewPaid(e.target.value)} required/></label>
          <label>Payment method<select value={renewMethod} onChange={e=>setRenewMethod(e.target.value)}><option>Cash</option><option>UPI</option><option>Card</option><option>Bank Transfer</option><option>Online</option></select></label>
          <label>Reference<input value={renewReference} onChange={e=>setRenewReference(e.target.value)} placeholder="Receipt or transaction reference"/></label>
          <div className="modal-actions"><button type="button" className="secondary" onClick={()=>setRenewing(false)}>Cancel</button><button className="primary">Complete renewal</button></div>
        </form>}
      </>}
    </Modal>}
  </>
}

function Plans() {
  const [rows,setRows]=useState<any[]>([]);const [modal,setModal]=useState(false)
  const load=()=>api('/plans').then(setRows)
  useEffect(()=>{load()},[])
  async function submit(e:React.FormEvent<HTMLFormElement>) {e.preventDefault();const f=new FormData(e.currentTarget);try{await api('/plans',{method:'POST',body:JSON.stringify({name:f.get('name'),duration_days:Number(f.get('days')),price:Number(f.get('price')),description:f.get('description'),active:true})});setModal(false);load()}catch(e){alert((e as Error).message)}}
  return <><div className="page-heading"><div><h1>Membership Plans</h1><p>Create and manage gym membership packages.</p></div><button className="primary" onClick={()=>setModal(true)}><Plus size={17}/> Add Plan</button></div><div className="plan-grid">{rows.map(p=><div className="plan-card" key={p.id}><div className="plan-icon"><Layers3 size={20}/></div><span className="status active">{p.active?'Active':'Inactive'}</span><h3>{p.name}</h3><div className="plan-price">₹{p.price}<small> / {p.duration_days} days</small></div><p>{p.description}</p></div>)}</div>{modal&&<Modal title="Create membership plan" onClose={()=>setModal(false)}><form className="form-grid" onSubmit={submit}><label>Plan name<input name="name" required/></label><label>Duration (days)<input name="days" type="number" min="1" required/></label><label>Price (₹)<input name="price" type="number" min="0" required/></label><label>Description<input name="description"/></label><div className="modal-actions"><button type="button" className="secondary" onClick={()=>setModal(false)}>Cancel</button><button className="primary">Create Plan</button></div></form></Modal>}</>
}

function Payments() {
  const [rows,setRows]=useState<any[]>([]);const [members,setMembers]=useState<any[]>([]);const [modal,setModal]=useState(false);const [method,setMethod]=useState('Cash')
  const load=()=>api('/payments').then(setRows)
  useEffect(()=>{load();api('/members').then(setMembers)},[])
  async function save(e:React.FormEvent<HTMLFormElement>) {e.preventDefault();const f=new FormData(e.currentTarget);try{await api('/payments',{method:'POST',body:JSON.stringify({member_id:Number(f.get('member')),total_amount:Number(f.get('total')),amount_received:Number(f.get('received')),payment_date:f.get('date'),method:f.get('method'),reference:f.get('reference')})});setModal(false);load()}catch(e){alert((e as Error).message)}}
  return <><div className="page-heading"><div><h1>Payments</h1><p>Record transactions and track outstanding balances.</p></div><button className="primary" onClick={()=>setModal(true)}><Plus size={17}/> Record Payment</button></div><section className="panel"><div className="table-wrap"><table><thead><tr><th>Receipt</th><th>Member</th><th>Date</th><th>Method</th><th>Total</th><th>Received</th><th>Remaining</th><th>Status</th></tr></thead><tbody>{rows.map(p=><tr key={p.id}><td>#RC-{String(p.id).padStart(4,'0')}</td><td><strong>{p.member}</strong></td><td>{p.date}</td><td>{p.method}</td><td>₹{p.total}</td><td>₹{p.received}</td><td>₹{p.remaining}</td><td><span className={`status ${p.status==='paid'?'paid':p.status==='partial'?'expiring':'pending'}`}>{p.status}</span></td></tr>)}</tbody></table></div></section>{modal&&<Modal title="Record payment" onClose={()=>setModal(false)}><form className="form-grid" onSubmit={save}><label>Member<select name="member" required><option value="">Select member</option>{members.map(m=><option value={m.id} key={m.id}>{m.name}</option>)}</select></label><label>Total amount (₹)<input name="total" type="number" min="1" required/></label><label>Amount received (₹)<input name="received" type="number" min="0" defaultValue="0" required/></label><label>Payment date<input name="date" type="date" defaultValue={new Date().toISOString().slice(0,10)} required/></label>  <label>Payment method<select name="method" value={method} onChange={e=>setMethod(e.target.value)}><option>Cash</option><option>UPI</option><option>Card</option><option>Bank Transfer</option></select></label><label>{method==='UPI'?'UPI UTR/reference':method==='Cash'?'Receipt/reference (optional)':'Reference'}<input name="reference" placeholder={method==='UPI'?'Enter UTR or bank reference':''}/></label><div className="modal-actions"><button type="button" className="secondary" onClick={()=>setModal(false)}>Cancel</button><button className="primary">Save Payment</button></div></form></Modal>}</>
}

function Expiry() {
  const [rows,setRows]=useState<any[]>([])
  useEffect(()=>{api('/expiry').then(setRows)},[])
  async function remind(id:number){try{const r=await api('/members/'+id+'/remind',{method:'POST'});alert(r.status==='simulated'?'Reminder simulated — WhatsApp credentials are not configured.':'Reminder queued.')}catch(e){alert((e as Error).message)}}
  const categories=['today','tomorrow','soon','expired']
  return <><div className="page-heading"><div><h1>Expiring Soon</h1><p>Keep track of renewals and member reminders.</p></div></div><section className="panel"><div className="table-wrap"><table><thead><tr><th>Member</th><th>WhatsApp</th><th>Expiry</th><th>Remaining</th><th>Status</th><th>Action</th></tr></thead><tbody>{rows.filter(r=>categories.includes(r.category)).sort((a,b)=>a.days-b.days).map(r=><tr key={r.id}><td><strong>{r.name}</strong></td><td>{r.phone}</td><td>{r.expiry}</td><td>{r.days<0?`${Math.abs(r.days)} days overdue`:`${r.days} days`}</td><td><span className={`status ${r.category==='expired'?'expired':'expiring'}`}>{r.category}</span></td><td><button className="secondary small" onClick={()=>remind(r.id)}><Bell size={14}/> Send reminder</button></td></tr>)}</tbody></table></div></section></>
}

function QR() {
  const [settings,setSettings]=useState<any>(null)
  const [paymentAmount,setPaymentAmount]=useState('')
  useEffect(()=>{
    api('/settings').then(setSettings).catch(()=>setSettings(null))
  },[])
  function printQR(){window.print()}
  const registrationToken=settings?.registration_token||''
  const publicUrl=registrationToken?`${location.origin}/register/${registrationToken}`:''
  const qrUrl=registrationToken?`/api/registration/${registrationToken}/qr.png?url=${encodeURIComponent(publicUrl)}`:''
  const upiQrUrl=`/api/payment/upi-qr.png${paymentAmount?`?amount=${encodeURIComponent(paymentAmount)}`:''}`
  const upiConfigured=Boolean(settings?.upi_id?.includes('@'))
  return <><div className="page-heading"><div><h1>Gym QR Codes</h1><p>Use separate QR codes for registration and verified UPI payments.</p></div></div><div className="qr-layout"><section className="panel qr-card"><div className="qr-preview"><img src={qrUrl} alt="QR code for member registration" /></div><h3>{settings?.name || 'FitZone Fitness Studio'}</h3><p>Scan to register a new member</p><div className="qr-actions"><a className="primary" href={qrUrl} download="gym-registration-qr.png"><Download size={17}/> Download</a><button className="secondary" onClick={printQR}>Print</button><button className="secondary" onClick={()=>navigator.clipboard.writeText(publicUrl)}>Copy link</button></div></section><section className="panel qr-settings"><h3>Registration link</h3><p className="muted">Use this public link for member registration. No login is required.</p><input value={publicUrl} readOnly/><div className="notice"><CheckCircle2 size={18}/><span>Staff must verify registration and record the payment manually.</span></div></section></div><div className="qr-layout"><section className="panel qr-card"><div className="qr-preview">{upiConfigured?<img src={upiQrUrl} alt="UPI payment QR code"/>:<div className="muted">Configure your UPI ID in Settings.</div>}</div><h3>UPI payment</h3><p>{upiConfigured?`Pay to ${settings.upi_id}`:'UPI ID not configured'}</p></section><section className="panel qr-settings"><h3>UPI payment QR</h3><label>Optional fixed amount (₹)<input type="number" min="1" value={paymentAmount} onChange={e=>setPaymentAmount(e.target.value)} placeholder="Leave blank for member-entered amount"/></label><div className="notice"><AlertCircle size={18}/><span>UPI QR does not confirm payment automatically. Check the bank notification or UTR before recording the payment in GymFlow.</span></div></section></div></>
}

function Reports() {
  return <><div className="page-heading"><div><h1>Reports</h1><p>Review revenue, memberships and collections.</p></div><button className="primary" onClick={()=>window.open('/api/reports/csv','_blank')}><Download size={17}/> Export CSV</button></div><div className="report-grid">{[['Total Revenue','₹3,42,800','+12.4%'],['Monthly Revenue','₹82,450','+8.2%'],['Pending Fees','₹24,900','-3.1%'],['Active Memberships','38','+5']].map(r=><div className="panel report-card" key={r[0]}><p>{r[0]}</p><h2>{r[1]}</h2><span>{r[2]} vs last period</span></div>)}</div></>
}

function Staff() {
  const [rows,setRows]=useState<any[]>([])
  const [modal,setModal]=useState(false)
  const [error,setError]=useState('')
  useEffect(()=>{api('/staff').then(setRows)},[])
  async function createTrainer(e:React.FormEvent<HTMLFormElement>){
    e.preventDefault()
    const form=new FormData(e.currentTarget)
    try{
      await api('/staff',{method:'POST',body:JSON.stringify({name:form.get('name'),email:form.get('email'),password:form.get('password')})})
      setRows(await api('/staff'))
      setModal(false)
      setError('')
    }catch(e){setError((e as Error).message)}
  }
  return <><div className="page-heading"><div><h1>Staff</h1><p>Manage gym owners, receptionists, and trainer accounts.</p></div><button className="primary" onClick={()=>setModal(true)}><Plus size={17}/> Add trainer</button></div>{error&&<div className="alert error">{error}</div>}<section className="panel"><div className="table-wrap"><table><thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th></tr></thead><tbody>{rows.map(s=><tr key={s.id}><td><strong>{s.name}</strong></td><td>{s.email}</td><td>{s.role}</td><td><span className="status active">Active</span></td></tr>)}</tbody></table></div></section>{modal&&<Modal title="Create trainer account" onClose={()=>setModal(false)}><form className="form-grid" onSubmit={createTrainer}><label>Name<input name="name" required/></label><label>Email<input name="email" type="email" required/></label><label>Temporary password<input name="password" type="password" minLength={12} required/></label><div className="modal-actions"><button type="button" className="secondary" onClick={()=>setModal(false)}>Cancel</button><button className="primary">Create trainer</button></div></form></Modal>}</>
}

function PersonalTraining() {
  const [rows,setRows]=useState<any[]>([])
  const [members,setMembers]=useState<any[]>([])
  const [trainers,setTrainers]=useState<any[]>([])
  const [modal,setModal]=useState(false)
  const [error,setError]=useState('')
  useEffect(()=>{api('/pt-plans').then(setRows);api('/members').then(setMembers);api('/staff').then(value=>setTrainers(value.filter((staff:any)=>staff.role==='trainer')))},[])
  async function submit(e:React.FormEvent<HTMLFormElement>){
    e.preventDefault()
    const form=new FormData(e.currentTarget)
    try{
      await api('/pt-plans',{method:'POST',body:JSON.stringify({
        member_id:Number(form.get('member')),
        trainer_id:Number(form.get('trainer')),
        name:form.get('name'),
        total_sessions:Number(form.get('sessions')),
        start_date:form.get('start'),
        amount:Number(form.get('amount')),
      })})
      setRows(await api('/pt-plans'))
      setModal(false)
      setError('')
    }catch(e){setError((e as Error).message)}
  }
  return <><div className="page-heading"><div><h1>Personal Training</h1><p>Create PT packages and assign members to trainers.</p></div><button className="primary" onClick={()=>setModal(true)}><Plus size={17}/> Add PT plan</button></div>{error&&<div className="alert error">{error}</div>}<div className="trainer-plan-grid">{rows.map(plan=><section className="panel trainer-plan-card" key={plan.id}><div className="panel-head"><h3>{plan.member}</h3><span className={`status ${plan.status}`}>{plan.status}</span></div><p>{plan.name} · {plan.trainer}</p><div className="trainer-progress"><strong>{plan.completed_sessions}/{plan.total_sessions}</strong><span>sessions complete</span></div><p>₹{plan.amount} · {plan.start_date} to {plan.expiry_date}</p></section>)}</div>{!rows.length&&<section className="panel"><p className="muted">No personal training plans yet.</p></section>}{modal&&<Modal title="Create personal training plan" onClose={()=>setModal(false)}><form className="form-grid" onSubmit={submit}><label>Member<select name="member" required><option value="">Select member</option>{members.map(member=><option value={member.id} key={member.id}>{member.name}</option>)}</select></label><label>Trainer<select name="trainer" required><option value="">Select trainer</option>{trainers.map(trainer=><option value={trainer.id} key={trainer.id}>{trainer.name}</option>)}</select></label><label>Package name<input name="name" required/></label><label>Total sessions<input name="sessions" type="number" min="1" required/></label><label>Start date<input name="start" type="date" defaultValue={new Date().toISOString().slice(0,10)} required/></label><label>Amount (₹)<input name="amount" type="number" min="1" required/></label><div className="modal-actions"><button type="button" className="secondary" onClick={()=>setModal(false)}>Cancel</button><button className="primary">Create PT plan</button></div></form></Modal>}</>
}

function Settings() {
  const [message,setMessage]=useState('')
  const [whatsapp,setWhatsapp]=useState<any>(null)
  const [gym,setGym]=useState({name:'',address:'',phone:'',upi_id:''})
  useEffect(()=>{
    api('/whatsapp/status').then(setWhatsapp).catch(()=>setWhatsapp(null))
    api('/settings').then(setGym).catch(()=>{})
  },[])
  async function saveGym(e:React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    try {
      const saved=await api('/settings',{method:'PUT',body:JSON.stringify(gym)})
      setGym(saved)
      setMessage('Gym profile and UPI ID saved successfully')
    } catch(e) {
      setMessage((e as Error).message)
    }
  }
  async function reset(){if(!confirm('Reset all demo data to the original sample dataset?'))return;try{await api('/demo/reset',{method:'POST'});setMessage('Demo data reset successfully')}catch(e){setMessage((e as Error).message)}}
  return <><div className="page-heading"><div><h1>Settings</h1><p>Configure your gym, UPI ID, and WhatsApp preferences.</p></div></div><div className="settings-grid"><section className="panel"><h3>Gym profile</h3><form className="form-grid" onSubmit={saveGym}><label>Gym name<input value={gym.name} onChange={e=>setGym({...gym,name:e.target.value})} required/></label><label>Contact number<input value={gym.phone} onChange={e=>setGym({...gym,phone:e.target.value})}/></label><label>Address<input value={gym.address} onChange={e=>setGym({...gym,address:e.target.value})}/></label><label>Gym UPI ID<input value={gym.upi_id} onChange={e=>setGym({...gym,upi_id:e.target.value})} placeholder="gymname@bank"/></label><div className="notice"><AlertCircle size={18}/><span>Use a real UPI ID before printing the QR. GymFlow will not verify UPI payments automatically.</span></div><button className="primary">Save Changes</button></form></section><section className="panel"><h3>WhatsApp automation</h3>{whatsapp?.mode==='live'?<p className="muted">WhatsApp Live mode is active. Template: <strong>{whatsapp.template}</strong>.</p>:<p className="muted">WhatsApp credentials are not configured. GymFlow is running in simulation mode.</p>}<div className="notice"><AlertCircle size={18}/><span>{whatsapp?.mode==='live'?'Only approved templates and consented members will receive messages.':'Real WhatsApp messages are never claimed when credentials are unavailable.'}</span></div></section><section className="panel"><h3>Demo data</h3><p className="muted">Reset FitZone demo records to a fresh 50-member dataset.</p>{message&&<div className="alert success">{message}</div>}<button className="secondary" onClick={reset}><RotateCcw size={17}/> Reset demo data</button></section></div></>
}

function PublicRegistration({token}:{token:string}) {
  const [data,setData]=useState<any>(null)
  const [success,setSuccess]=useState('')
  const [error,setError]=useState('')
  const [renewalToken,setRenewalToken]=useState('')
  const [otpCode,setOtpCode]=useState('')
  const [otpSent,setOtpSent]=useState(false)
  const [otpLoading,setOtpLoading]=useState(false)
  const [renewExisting,setRenewExisting]=useState(false)
  useEffect(()=>{api('/registration/'+token).then(setData).catch(e=>setError(e.message))},[token])
  async function loadRazorpay() {
    if(document.querySelector('script[data-razorpay-checkout]')) return
    await new Promise<void>((resolve,reject)=>{
      const script=document.createElement('script')
      script.src='https://checkout.razorpay.com/v1/checkout.js'
      script.dataset.razorpayCheckout='true'
      script.onload=()=>resolve()
      script.onerror=()=>reject(new Error('Could not load the payment checkout'))
      document.body.appendChild(script)
    })
  }
  async function sendRenewalOtp(){
    const phone=(document.querySelector('input[name="phone"]') as HTMLInputElement)?.value||''
    const email=(document.querySelector('input[name="email"]') as HTMLInputElement)?.value||''
    if(!phone || !email){setError('Enter the registered phone and email to receive the renewal OTP.');return}
    setOtpLoading(true)
    setError('')
    try{
      await api(`/registration/${token}/renewal/otp`,{method:'POST',body:JSON.stringify({phone,email})})
      setOtpSent(true)
    }catch(e){setError((e as Error).message)}finally{setOtpLoading(false)}
  }
  async function verifyRenewalOtp(){
    const phone=(document.querySelector('input[name="phone"]') as HTMLInputElement)?.value||''
    const email=(document.querySelector('input[name="email"]') as HTMLInputElement)?.value||''
    if(!otpCode){setError('Enter the 6-digit OTP.');return}
    setOtpLoading(true)
    setError('')
    try{
      const result=await api(`/registration/${token}/renewal/verify`,{method:'POST',body:JSON.stringify({phone,email,code:otpCode})})
      setRenewalToken(result.renewal_token)
    }catch(e){setError((e as Error).message)}finally{setOtpLoading(false)}
  }
  async function submit(e:React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setError('')
    const f=new FormData(e.currentTarget)
    try {
      let verifiedRenewalToken=renewalToken
      if(renewExisting && !verifiedRenewalToken){
        throw new Error('Verify the OTP sent to the registered email before renewing.')
      }
      const result=await api('/registration/'+token,{method:'POST',body:JSON.stringify({
        name:f.get('name'),phone:f.get('phone'),email:f.get('email')||'',plan_id:Number(f.get('plan')),
        start_date:f.get('start'),consent_whatsapp:f.get('consent')==='on',payment_method:f.get('payment_method'),
        renew_existing:renewExisting,
        renewal_token:verifiedRenewalToken
      })})
      if(result.payment_method==='cash'){
        setSuccess(result.message)
        return
      }
      await loadRazorpay()
      const Razorpay=(window as any).Razorpay
      const checkout=new Razorpay({
        key:result.key_id,
        amount:Math.round(result.amount*100),
        currency:'INR',
        name:result.gym_name,
        description:`Membership registration for ${result.member_name}`,
        order_id:result.order.id,
        prefill:{name:result.member_name,contact:String(f.get('phone')||''),email:String(f.get('email')||'')},
        theme:{color:'#711D35'},
        handler:async (response:any)=>{
          try{
            const verified=await api(`/registration/${token}/payment/verify`,{method:'POST',body:JSON.stringify({
              member_id:result.member_id,
              razorpay_order_id:response.razorpay_order_id,
              razorpay_payment_id:response.razorpay_payment_id,
              razorpay_signature:response.razorpay_signature,
            })})
            setSuccess(verified.receipt?.status==='sent'
              ? 'Payment completed. The receipt was sent to WhatsApp.'
              : verified.email_receipt?.sent
                ? 'Payment completed. The receipt was sent to your email.'
                : 'Payment completed successfully. Receipt delivery could not be completed; the gym can provide the receipt.')
          }catch(e){setError((e as Error).message)}
        },
        modal:{ondismiss:()=>setError('Payment was cancelled. You can try again.')},
      })
      checkout.open()
    } catch(e) { setError((e as Error).message) }
  }
  if(error&&!data)return <div className="login-page"><div className="login-card"><div className="alert error">{error}</div></div></div>
  if(!data)return <div className="login-page"><div className="login-card">Loading registration…</div></div>
  if(success)return <div className="login-page"><div className="login-card"><div className="brand-mark small">GF</div><h2>Registration submitted</h2><div className="alert success"><CheckCircle2 size={18}/>{success}</div></div></div>
  return <div className="login-page"><div className="login-visual"><h1>{data.gym.name}</h1><p>New member registration</p></div><form className="login-card" onSubmit={submit}>
    <h2>Join the gym</h2><p className="muted">Complete the form to submit your registration.</p>
    {error&&<div className="alert error"><AlertCircle size={16}/>{error}</div>}
    <label>Full name<input name="name" required/></label>
    <label>WhatsApp mobile number<input name="phone" required/></label>
    <label>Email (optional)<input name="email" type="email"/></label>
    <label>Membership plan<select name="plan" required><option value="">Select a plan</option>{data.plans.map((p:any)=><option value={p.id} key={p.id}>{p.name} — ₹{p.price}</option>)}</select></label>
    <label>Membership start date<input name="start" type="date" defaultValue={new Date().toISOString().slice(0,10)} required/></label>
    <label>Payment method<select name="payment_method" required><option value="cash">Pay cash at the gym</option><option value="online">Pay online now</option></select></label>
    <label className="checkbox"><input name="renew_existing" type="checkbox" checked={renewExisting} onChange={e=>{setRenewExisting(e.target.checked);setRenewalToken('');setOtpSent(false)}}/> Renew an existing membership using this mobile number</label>
    {renewExisting&&<div className="otp-renewal-panel"><p className="muted">Verify ownership with the registered email before renewal.</p><button type="button" className="secondary" disabled={otpLoading} onClick={sendRenewalOtp}>{otpLoading?'Please wait…':'Send renewal OTP'}</button>{otpSent&&<div className="otp-renewal-fields"><label>6-digit OTP<input value={otpCode} onChange={e=>setOtpCode(e.target.value)} maxLength={6} inputMode="numeric"/></label><button type="button" className="primary" disabled={otpLoading||Boolean(renewalToken)} onClick={verifyRenewalOtp}>{renewalToken?'Verified':'Verify OTP'}</button></div>}</div>}
    <label className="checkbox"><input name="consent" type="checkbox"/> I consent to receiving WhatsApp reminders about my membership.</label>
    <button className="primary full">Submit registration</button>
  </form></div>
}

export default App
