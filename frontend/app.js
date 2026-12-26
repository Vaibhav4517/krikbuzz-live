'use strict'
const $ = id => document.getElementById(id)
const base = '/api/matches/demo/'
const paths = {
  chart:'M3 20h18M5 16V9m7 7V4m7 12v-5',
  bell:'M18 9a6 6 0 1 0-12 0c0 6-3 6-3 8h18c0-2-3-2-3-8M10 21h4',
  share:'M8 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0M22 5a3 3 0 1 1-6 0 3 3 0 1 1 6 0M22 19a3 3 0 1 1-6 0 3 3 0 1 1 6 0M8 11l8-5M8 13l8 5',
  target:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M18 12a6 6 0 1 1-12 0 6 6 0 1 1 12 0M13 12a1 1 0 1 1-2 0 1 1 0 1 1 2 0',
  cup:'M6 3h12v5a6 6 0 0 1-12 0zM6 5H2q0 6 5 6M18 5h4q0 6-5 6M12 14v6m-5 1h10',
  chat:'M21 11a9 9 0 0 1-13 8l-6 2 2-6a9 9 0 1 1 17-4M8 11h8',
  stars:'M10 4l2.5 7 6.5 2-6.5 2.5L10 22l-2.5-6.5L1 13l6.5-2zM19 2v6m-3-3h6',
  list:'M3 5h1m4 0h13M3 12h1m4 0h13M3 19h1m4 0h13',
  radio:'M5 5a10 10 0 0 0 0 14M19 5a10 10 0 0 1 0 14M8 8a6 6 0 0 0 0 8M16 8a6 6 0 0 1 0 8M14 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  mic:'M9 6a3 3 0 0 1 6 0v5a3 3 0 0 1-6 0zM5 10a7 7 0 0 0 14 0m-7 7v5',
  send:'M3 3l18 9-18 9 3-9zM6 12h15'
}
document.querySelectorAll('[data-icon]').forEach(el=>el.insertAdjacentHTML('afterbegin',
  '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="'+paths[el.dataset.icon]+'"/></svg>'))
const flags = {
  IND:'<rect width="60" height="40" fill="white"/><path fill="#ff9933" d="M0 0h60v13H0z"/><path fill="#138808" d="M0 27h60v13H0z"/><circle cx="30" cy="20" r="5" fill="none" stroke="#00358b"/>'+Array.from({length:12},(_,i)=>'<path stroke="#00358b" stroke-width=".6" transform="rotate('+i*30+' 30 20)" d="M30 20v5"/>').join(''),
  AUS:'<rect width="60" height="40" fill="#082b87"/><path stroke="white" stroke-width="4" d="M0 0l30 19M0 19L30 0M15 0v20M0 10h30"/><path stroke="#e52d42" stroke-width="2" d="M0 0l30 19M0 19L30 0M15 0v20M0 10h30"/><g fill="white" font-size="9"><text x="10" y="35" font-size="13">★</text><text x="41" y="10">★</text><text x="32" y="22">★</text><text x="50" y="18">★</text><text x="43" y="34">★</text><text x="46" y="24" font-size="5">★</text></g>'
}
const escapeText = s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')
function readSaved(key){
  try{return JSON.parse(localStorage.getItem(key))}catch{return null}
}
let session = readSaved('sessionData')
let balls=[], chat=[], leaderboard=[], summary, pushKey, picks=[], online=false, asking=false, timer, ws
const first = ()=>balls[0]
const key = p=>[p.game,p.innings,p.over].join('-')
function toast(text){
  clearTimeout(timer)
  $('toast').textContent=text
  $('toast').hidden=false
  timer=setTimeout(()=>$('toast').hidden=true,4200)
}
async function api(path,body){
  const headers={'Content-Type':'application/json'}
  if(session) headers.Authorization='Bearer '+session.token
  const res=await fetch(path.startsWith('/')?path:base+path,{
    method:body?'POST':'GET',body:JSON.stringify(body),headers,signal:AbortSignal.timeout(12000)})
  const data=await res.json().catch(()=>({error:'Server unavailable. Try again shortly.'}))
  if(res.status===401 && session) setSession(null)
  if(!res.ok||!data||data.error)throw Error(data?.error||'Please retry.')
  return data
}
function team(code,s,active){
  return '<div class="team '+(active?'':'inactive')+'"><svg class="flag" aria-hidden="true" viewBox="0 0 60 40">'+flags[code]+'</svg><span>'+code+'</span>'+
    (s?'<strong>'+s.runs+'/'+s.wickets+'</strong><small>('+s.overs+' ov)</small>':'<small>Yet to bat</small>')+'</div>'
}
function dot(x){return '<span class="dot d'+x+'">'+x+'</span>'}
function table(title, headings, rows){
  return `<table aria-label="${title}"><thead><tr>${headings.map(h=>`<th scope="col">${h}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map(cell=>`<td>${cell}</td>`).join('')}</tr>`).join('')}</tbody></table>`
}

function batting(s, stats, live){
  const players = live ? [s.batters[s.strike],s.batters[s.partner]] : s.batters.filter((p,i)=>
    p.balls || p.out || i===s.partner || (i===s.strike && s.wickets<10))
  return table('Batting figures',['Batter','R','B','4s','6s','SR'],players.map(p=>{
    const boundaries=stats.boundaries.get(p.name)
    const striker=!s.ended && p===s.batters[s.strike]
    const dismissal=stats.falls.find(f=>f.name===p.name)
    const state=p.out?(dismissal?'b '+dismissal.bowler:'out'):'not out'
    return [`<b>${p.name}</b>${striker?'<span class="striker" aria-label="on strike"> *</span>':''}${live?'':'<small>'+state+'</small>'}`,
      `<b>${p.runs}</b>`,p.balls,stats.complete?boundaries?.[4]||0:'–',stats.complete?boundaries?.[6]||0:'–',
      p.balls?(100*p.runs/p.balls).toFixed(1):'–']
  }))
}

function bowling(stats, name){
  if(!stats.complete)return ''
  const players=name?[stats.bowlers.get(name)]:[...stats.bowlers.values()]
  return table('Bowling figures',['Bowler','O','M','R','W','Econ'],players.map(p=>[
    `<b>${p.name}</b>`,oversText(p.balls),p.maidens,p.runs,`<b>${p.wickets}</b>`,
    p.balls?(6*p.runs/p.balls).toFixed(2):'–']))
}

function scorecard(s,stats){
  const waiting=s.batters.filter((p,i)=>!p.balls && !p.out && i!==s.strike && i!==s.partner)
  const extras=stats.complete?` (wd ${stats.wides}, nb ${stats.noBalls})`:''
  return `<section class="innings"><h2>${s.team==='IND'?'India':'Australia'} <span>${s.runs}/${s.wickets} (${s.overs} ov)</span></h2>
    ${batting(s,stats,false)}
    <p><b>Extras</b> ${s.extras}${extras} · Run rate ${s.runRate.toFixed(2)}</p>
    ${waiting.length?'<p><b>Yet to bat</b> '+waiting.map(p=>p.name).join(', ')+'</p>':''}
    ${bowling(stats)}
    ${stats.complete&&stats.falls.length?'<p><b>Fall of wickets</b> '+stats.falls.map(f=>f.score+' ('+f.name+', '+f.at+')').join(' · ')+'</p>':''}
    </section>`
}

function overView(s,stats){
  if(!stats.complete)return '<p>Connect to load over history.</p>'
  const max=Math.max(1,...stats.overs.map(o=>o.runs))
  const bars=stats.overs.map(o=>`<div title="Over ${o.number}, ${o.runs} runs"><b>${o.runs}</b><i style="height:${Math.round(o.runs*76/max)}px"></i>${o.number}</div>`).join('')
  return `<section class="innings"><h2>${s.team} · Runs per over</h2><div class="chart">${bars}</div>`+
    stats.overs.slice().reverse().map(o=>`<div class="overRow">
      <div class="row"><b>Over ${o.number} · ${o.bowler}</b><span>${o.score}</span></div>
      <div class="row"><div class="balls">${o.deliveries.map(dot).join('')}</div><b>${o.runs} runs${o.wickets?' · '+o.wickets+' W':''}</b></div>
    </div>`).join('')+'</section>'
}

function render(){
  const b=first(), s=b.score
  const stats=inningsStats(s,balls)
  $('game').textContent='T20 demo · Game '+b.game
  $('score').innerHTML=team(s.team,s,true)+(s.first?team('IND',s.first,false):team('AUS',null,false))
  const diff=s.first?s.first.runs-s.runs:0
  const situation=!s.first?(s.ended?'Australia need '+(s.runs+1)+' to win':'India batting first'):
    s.ended?(diff===0?'Match tied':diff<0?'Australia won by '+(10-s.wickets)+' wickets':'India won by '+diff+' runs'):
    'Australia need '+(diff+1)+' from '+(120-s.legalBalls)+' balls'
  const required=s.first&&!s.ended?' · RRR '+(6*(diff+1)/(120-s.legalBalls)).toFixed(2):''
  $('situation').innerHTML=situation+' <span>CRR '+s.runRate.toFixed(2)+required+'</span>'+(s.freeHit&&!s.ended?' · Free hit':'')
  $('dots').innerHTML=b.deliveries.map(dot).join('')+'<span class="dot empty"></span>'.repeat(b.closed?0:6-s.legalBalls%6)
  $('over').textContent='Over '+b.over
  $('total').textContent=b.overRuns+(b.overRuns===1?' run':' runs')
  $('stand').innerHTML=s.ended?'Innings complete':stats.complete?`Partnership <b>${stats.standRuns} (${stats.standBalls})</b>`:''
  $('players').innerHTML=s.ended?'':batting(s,stats,true)+bowling(stats,b.bowler)
  $('mobileStand').innerHTML=$('stand').innerHTML
  const other=s.first?inningsStats(s.first,balls):null
  $('figures').innerHTML=scorecard(s,stats)+(other?scorecard(s.first,other):'')
  $('overs').innerHTML=overView(s,stats)+(other?overView(s.first,other):'')
  renderFeed()
  renderPick()
  renderSummary()
  saveScore()
}

let cacheReady=false, scoreSaved=false
function saveScore(){
  // Replace the whole snapshot in one write so a reload cannot mix two deliveries.
  try{
    localStorage.setItem('demoScore',JSON.stringify({balls,summary}))
    scoreSaved=true
  }catch{scoreSaved=false}
  cacheStatus()
}
function cacheStatus(){
  $('cacheStatus').textContent=cacheReady===null?'Offline mode unavailable in this browser.':
    !cacheReady?'Preparing offline scorecard…':!first()?'Waiting for a score to save…':
    scoreSaved?'Scorecard saved for offline use':'Could not save. Check browser storage.'
}

function compact({score,next,deliveries,...event}){return event}

function renderFeed(){
  if(!first())return
  const filter=$('filter').value
  const matches=b=>filter==='all'||(filter==='boundary'&&[4,6].includes(b.outcome))||
    (filter==='wicket'&&b.wicket)||(filter==='extra'&&!b.legal)
  const shown=balls.filter(b=>b.game===first().game&&matches(b))
  $('timeline').innerHTML=shown.map((b,i)=>{
    const heading=i&&shown[i-1].innings!==b.innings?'<div class="end">First innings · India</div>':''
    const end=filter==='all'&&b.closed?`<div class="end">End of over ${b.over} <b>${b.overRuns} runs</b></div>`:''
    const lead=b.bowler+' to '+b.batter
    const line=b.commentary.startsWith(lead+' — ')?b.commentary.slice(lead.length+3):b.commentary
    return heading+end+`<article class="delivery"><small>${b.over-1}.${b.ball}</small>${dot(b.outcome)}
      <div><strong>${lead}</strong><p>${escapeText(line.charAt(0).toUpperCase()+line.slice(1))}</p></div></article>`
  }).join('')||'<p class="emptyFeed">No matching deliveries in this game yet.</p>'
}
$('filter').onchange=renderFeed
function renderSummary(){
  const previous=summary&&summary.game<first().game
  const waiting=first().score.ended&&(!summary||previous||summary.innings<first().innings)
  const label=previous?'Previous game ':'Game '
  $('recap').innerHTML=(waiting?'<p role="status">Preparing innings highlights…</p>':'')+
    (summary?'<h2>'+label+summary.game+' · Innings '+summary.innings+'</h2><ol>'+summary.highlights.map(h=>'<li>'+escapeText(h)+'</li>').join('')+'</ol>':waiting?'':'Three highlights will appear after the first innings.')
}
let sendingPick=false, pickRevision=0
function renderPick(){
  if(!first())return
  const n=first().next, pick=picks.find(p=>key(p)===key(n))
  $('prompt').textContent='How many runs in over '+n.over+'? • '+(n.innings===1?'IND':'AUS')
  for(const btn of document.querySelectorAll('.choices button')){
    btn.disabled=sendingPick||!!pick||!online
    btn.classList.toggle('picked',pick?.bucket===btn.textContent)
  }
  const last=picks.find(p=>p.points!=null)
  $('points').textContent=sendingPick?'Submitting prediction…':
    (pick?'Locked in • '+pick.bucket+' runs':'10 pts for exact · 3 pts for adjacent')+(last?' · Last +'+last.points:'')
}
async function refreshPicks(){
  if(!session)return
  try{const owner=session, revision=++pickRevision
    const result=await api('predictions')
    if(session!==owner||revision!==pickRevision)return
    picks=result.picks
    renderPick()
    if($('modal').open&&$('content').dataset.mode==='board')showBoard()}catch(e){toast(e.message)}
}
document.querySelectorAll('.choices button').forEach(btn=>btn.onclick=async()=>{
  if(!first()||!online)return toast('Waiting for the live match…')
  if(!session)return auth()
  if(sendingPick)return
  const owner=session
  sendingPick=true
  renderPick()
  try{
    const pick=await api('predictions',{...first().next,bucket:btn.textContent})
    if(session!==owner)return
    // A refresh started before the POST committed can still be in flight.
    pickRevision++
    if(!picks.some(p=>key(p)===key(pick)))picks.unshift(pick)
    if(key(first().next)!==key(pick))refreshPicks()
  }catch(e){toast(e.message);refreshPicks()}
  finally{sendingPick=false;renderPick()}
})
function renderChat(){
  $('chat').innerHTML=chat.length?chat.map(m=>'<article><strong>'+escapeText(m.name)+'</strong><small>'+
    new Date(m.created*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'})+'</small><p>'+escapeText(m.text)+'</p></article>').join(''):
    '<div class="quiet"><strong>Start the conversation</strong><p>Be the first to chat about this match.</p></div>'
  $('chat').scrollTop=$('chat').scrollHeight
}
function showBoard(){
  $('content').innerHTML='<h2 id="dialogTitle">Leaderboard</h2>'+(leaderboard.length?
    '<table><tr><th>Fan</th><th>Picks</th><th>Points</th></tr>'+leaderboard.map((u,i)=>'<tr><td>'+(i+1)+'. '+escapeText(u.name)+'</td><td>'+u.predictions+'</td><th>'+u.points+'</th></tr>').join('')+'</table>':
    '<p>Scores appear after the first predicted over ends.</p>')
  if(session&&picks.length&&first()){
    const rows=picks.slice(0,5).map(p=>['#'+p.game+' · '+(p.innings===1?'IND':'AUS')+' '+p.over,p.bucket,
      p.points!=null?'+'+p.points:key(p)===key(first().next)?'Locked':key(p)===key(first())?'In play':'Void'])
    $('content').innerHTML+='<h3>My recent predictions</h3>'+table('My predictions',['Game · Over','Pick','Points'],rows)
  }
  $('content').dataset.mode='board'
  if(!$('modal').open)$('modal').showModal()
}
$('leaders').onclick=$('ranking').onclick=showBoard
$('close').onclick=()=>$('modal').close()
function setSession(value){
  session=value
  try{localStorage.sessionData=JSON.stringify(value)}catch{if(value)toast('Sign-in will last for this tab only.')}
  $('account').textContent=value?value.user.name:'Sign in'
  picks=[]
  renderPick()
  refreshPicks()
}
function auth(signup=false){
  $('content').dataset.mode='auth'
  $('content').innerHTML='<h2 id="dialogTitle">'+(signup?'Create account':'Sign in')+'</h2><form id="login">'+
    (signup?'<label>Name<input name="name" autocomplete="name" required maxlength="32"></label>':'')+
    '<label>Email<input name="email" type="email" autocomplete="email" required></label><label>Password<input name="password" type="password" minlength="8" placeholder="At least 8 characters" autocomplete="'+(signup?'new':'current')+'-password" required></label>'+
    '<p role="alert" id="error"></p><button class="primary">'+(signup?'Create account':'Sign in')+'</button></form><button id="toggle">'+(signup?'Already registered? Sign in':'New fan? Create account')+'</button>'
  $('modal').showModal()
  $('toggle').onclick=()=>auth(!signup)
  $('login').onsubmit=async e=>{
    e.preventDefault()
    try{
      setSession(await api('/api/auth/'+(signup?'signup':'login'),Object.fromEntries(new FormData(e.target))))
      $('modal').close()
      toast('Welcome, '+session.user.name)
    }catch(err){$('error').textContent=err.message}
  }
}
$('account').onclick=()=>{
  if(!session)return auth()
  $('content').dataset.mode='account'
  $('content').innerHTML='<h2 id="dialogTitle">'+escapeText(session.user.name)+'</h2><p>'+escapeText(session.user.email)+' · '+session.user.role+'</p>'+
    (session.user.role==='admin'?'<button class="primary" id="force">Simulate a ball</button>':'')+
    '<button id="logout">Sign out</button>'
  $('modal').showModal()
  if($('force'))$('force').onclick=async()=>{
    try{await api('simulate',{});$('modal').close()}catch(e){$('modal').close();toast(e.message)}
  }
  $('logout').onclick=async()=>{
    try{await api('/api/auth/logout',{})}catch(e){toast(e.message)}
    setSession(null)
    $('modal').close()
  }
}
$('share').onclick=async()=>{
  try{
    if(navigator.share) await navigator.share({url:location.href})
    else {await navigator.clipboard.writeText(location.href);toast('Link copied')}
  }catch(e){if(e.name!=='AbortError')toast('Copy the address from your browser.')}
}
const drafts={chat:'',ask:''}
document.querySelectorAll('[data-tab]').forEach(btn=>btn.onclick=()=>{
  for(const el of btn.parentElement.children){
    el.setAttribute('aria-pressed',el===btn)
    $(el.dataset.tab).hidden=el!==btn
  }
  if(btn.parentElement.id!=='chatTabs')return
  stopVoice()
  drafts[asking?'ask':'chat']=$('message').value
  asking=!$('ask').hidden
  $('message').value=drafts[asking?'ask':'chat']
  if(!asking)$('chat').scrollTop=$('chat').scrollHeight
  $('mic').hidden=!asking
  $('message').placeholder=asking?'Ask a question…':'Send a message…'
  $('message').maxLength=asking?240:280
})
let lastQuestion=0
$('compose').onsubmit=async e=>{
  e.preventDefault()
  stopVoice()
  if(!asking&&!session)return auth()
  const text=$('message').value.trim()
  if(!text)return
  if(!online)return toast('Reconnect before sending. Your message is saved here.')
  $('message').value=''
  const ask=asking
  const questionId=ask?++lastQuestion:0
  try{
    if(ask){
      $('question').textContent=text
      $('source').textContent='Answers use recorded deliveries.'
      $('answer').textContent='Checking the scorecard…'
      const result=await api('ask',{question:text})
      if(questionId!==lastQuestion)return
      $('source').textContent=result.source==='model'?'AI checked the question against the scorecard.':
        result.source==='scorecard'?'Answered directly from the scorecard.':'Answers use recorded deliveries.'
      $('answer').textContent=result.answer+' • Delivery #'+result.seq
      $('ask').scrollTop=$('ask').scrollHeight
    }else await api('chat',{text})
  }catch(err){
    if(ask&&questionId!==lastQuestion)return
    const message=err.name==='TimeoutError'?'Request timed out. Check your connection.':err.message
    if(ask)$('answer').textContent=message
    else toast(message)
    if(ask===asking){
      if(!$('message').value)$('message').value=text
    }else if(!drafts[ask?'ask':'chat'])drafts[ask?'ask':'chat']=text
  }
}
document.querySelectorAll('#ask button').forEach(btn=>btn.onclick=()=>{
  $('message').value=btn.textContent
  $('compose').requestSubmit()
})
let recognition
function stopVoice(){
  const active=recognition
  recognition=null
  $('mic').setAttribute('aria-pressed','false')
  $('mic').setAttribute('aria-label','Ask by voice')
  $('voiceStatus').hidden=true
  active?.abort()
}
$('message').addEventListener('input',stopVoice)
window.addEventListener('pagehide',stopVoice)
$('mic').onclick=()=>{
  if(recognition)return stopVoice()
  if(!online)return toast('Reconnect to ask the match.')
  const Speech=window.SpeechRecognition||window.webkitSpeechRecognition
  if(!Speech){
    $('message').focus()
    return toast('Voice input is unavailable here. Type your question instead.')
  }
  let voice
  try{voice=new Speech()}catch{return toast('Could not start voice input. Type your question instead.')}
  recognition=voice
  voice.lang='en-IN'
  voice.interimResults=true
  $('mic').setAttribute('aria-pressed','true')
  $('mic').setAttribute('aria-label','Cancel voice input')
  $('voiceStatus').hidden=false
  $('voiceStatus').textContent='Listening… Tap the mic again to cancel.'
  voice.onresult=e=>{
    if(voice!==recognition||!asking)return
    const result=e.results[e.resultIndex]
    const transcript=result[0].transcript.trim()
    if(!result.isFinal){$('voiceStatus').textContent=transcript;return}
    stopVoice()
    if(!transcript||transcript.length>240)return toast('Try a short question about this innings.')
    $('message').value=transcript
    $('compose').requestSubmit()
  }
  voice.onerror=e=>{
    if(voice!==recognition)return
    stopVoice()
    toast(({'not-allowed':'Allow microphone access or type your question.',
      'no-speech':'No speech detected. Tap the mic to retry.',
      'network':'Speech service unavailable. Type your question instead.'})[e.error]||'Voice input unavailable. Type your question instead.')
  }
  voice.onend=()=>{if(voice===recognition)stopVoice()}
  try{voice.start()}catch{stopVoice();toast('Check microphone permission and try again.')}
}
function alertState(enabled){
  $('bell').setAttribute('aria-pressed',String(enabled))
  $('bell').title=enabled?'Turn off wicket alerts':'Turn on wicket alerts'
  $('bell').setAttribute('aria-label',$('bell').title)
}
function backgroundAlerts(){
  return pushKey && 'PushManager' in window && 'serviceWorker' in navigator && cacheReady!==null
}
async function alertSetup(){
  if(backgroundAlerts()){
    const manager=(await navigator.serviceWorker.ready).pushManager
    const current=await manager.getSubscription()
    alertState(!!current)
    if(current&&session)await api('push',current.toJSON())
  }else{
    alertState(localStorage.wicketAlerts==='on' && window.Notification?.permission==='granted')
  }
}
async function notifyWicket(ball){
  if(backgroundAlerts() || localStorage.wicketAlerts!=='on' || window.Notification?.permission!=='granted')return
  const title='Wicket! · '+ball.score.team+' '+ball.score.runs+'/'+ball.score.wickets
  const options={body:ball.commentary,tag:'wicket-'+ball.seq,icon:'/icon192.png'}
  const registration=await navigator.serviceWorker?.getRegistration()
  if(registration)await registration.showNotification(title,options)
  else new Notification(title,options)
}
$('bell').onclick=async()=>{
  if(!online)return toast('Reconnect to change wicket alerts.')
  $('bell').disabled=true
  try{
    if(!('Notification' in window))return toast('Notifications are unavailable on this browser or connection.')
    if(!backgroundAlerts()){
      const enable=localStorage.wicketAlerts!=='on'
      if(enable && await Notification.requestPermission()!=='granted')return toast('Allow notifications to receive wicket alerts.')
      localStorage.wicketAlerts=enable?'on':'off'
      alertState(enable)
      return toast(enable?'Wicket alerts on while this page is open':'Wicket alerts off')
    }
    if(!session){auth();return}
    if(await Notification.requestPermission()!=='granted')return toast('Allow notifications in browser settings for wicket alerts.')
    const manager=(await navigator.serviceWorker.getRegistration())?.pushManager
    if(!manager)return toast('Notifications are starting. Try again in a moment.')
    const current=await manager.getSubscription()
    if(current){
      await api('push/unsubscribe',{endpoint:current.endpoint})
      await current.unsubscribe()
      alertState(false)
      return toast('Wicket alerts off')
    }
    const padded=pushKey.replaceAll('-','+').replaceAll('_','/').padEnd(Math.ceil(pushKey.length/4)*4,'=')
    const applicationServerKey=Uint8Array.from(atob(padded),c=>c.charCodeAt(0))
    const sub=await manager.subscribe({userVisibleOnly:true,applicationServerKey})
    try{await api('push',sub.toJSON())}catch(e){await sub.unsubscribe();throw e}
    alertState(true)
    toast('Wicket alerts on, even when the match tab is closed.')
  }catch(e){toast(e.name==='NotAllowedError'?'Allow notifications in browser settings.':e.message)}
  finally{$('bell').disabled=false}
}
let cursor=0, catchingUpTo=0
function connectionStatus(live){
  online=live
  if(!live)stopVoice()
  $('saved').hidden=live||!first()
  if(!live&&first()){
    const stamp=new Date(first().created*1000).toLocaleString([], {dateStyle:'medium',timeStyle:'medium'})
    $('saved').textContent='Last update '+stamp+' · Delivery #'+first().seq+'. Live updates paused.'
  }
  $('status').textContent=live?'Live':!navigator.onLine?'Offline':cursor<catchingUpTo?'Syncing':'Reconnecting'
  $('status').classList.toggle('live',live)
  renderPick()
}

function receive(m){
  if(m.type==='ball'){
    if(m.seq<=cursor)return
    if(m.seq!==cursor+1){ws.close();return}
    cursor=m.seq
    // The refresh already contains the whole current game. Check every missed
    // sequence before resuming live updates, without rewinding the visible score.
    if(cursor<=catchingUpTo){
      if(cursor===catchingUpTo)connectionStatus(true)
      return
    }
    if(m.game!==first().game)balls=[]
    else balls[0]=compact(first())
    balls.unshift(m)
    render()
    if(m.wicket)notifyWicket(m).catch(()=>toast('Unable to show wicket alert.'))
  }else if(m.type==='chat-cleared'){
    chat=chat.filter(item=>item.created>=m.before)
    renderChat()
  }else if(m.type==='chat'){
    if(chat.some(c=>c.id===m.id))return
    chat=[...chat.slice(-49),m];renderChat()
  }else if(m.type==='commentary'){
    const b=balls.find(b=>b.seq===m.seq)
    if(b){b.commentary=m.commentary;renderFeed();saveScore()}
  }else if(m.type==='leaderboard'){
    leaderboard=m.leaderboard
    if($('modal').open&&$('content').dataset.mode==='board')showBoard()
    refreshPicks()
  }else if(m.type==='summary'){
    if(summary&&(m.game<summary.game||(m.game===summary.game&&m.innings<summary.innings)))return
    summary=m;renderSummary();saveScore()
  }
}

let reconnectTimer, connecting=false
function retryConnect(delay){
  clearTimeout(reconnectTimer)
  if(navigator.onLine)reconnectTimer=setTimeout(connect,delay)
}
async function connect(){
  if(!navigator.onLine){connectionStatus(false);return}
  if(connecting||ws?.readyState===WebSocket.OPEN||ws?.readyState===WebSocket.CONNECTING)return
  connecting=true
  try{
    const snapshot=await api('snapshot')
    const latest=snapshot.balls[0]
    let history=snapshot.history
    // A server from the previous release only includes the last 36 balls.
    if(!history){
      const oldest=snapshot.balls.at(-1).seq
      history=[]
      let before=oldest
      while(before>1){
        const page=(await api('balls?since='+Math.max(0,before-301))).balls.filter(b=>b.seq<before).reverse()
        history.push(...page)
        if(!page.length||page.at(-1).game!==latest.game)break
        before=page.at(-1).seq
      }
    }
    balls=[latest,...snapshot.balls.slice(1).concat(history).filter(b=>b.game===latest.game).map(compact)]
    chat=snapshot.chat;leaderboard=snapshot.leaderboard;summary=snapshot.summary;pushKey=snapshot.pushKey
    alertSetup().catch(()=>alertState(false))
    $('source').textContent='Answers use recorded deliveries.'
    render();renderChat();refreshPicks()
    catchingUpTo=latest.seq
    if(!cursor||cursor>latest.seq)cursor=latest.seq
    const params=new URLSearchParams({matchId:'demo',since:cursor})
    if(snapshot.eventId!=null)params.set('eventId',snapshot.eventId)
    ws=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+'/ws?'+params)
    ws.onopen=()=>connectionStatus(cursor===catchingUpTo)
    ws.onmessage=e=>receive(JSON.parse(e.data))
    ws.onclose=()=>{connectionStatus(false);retryConnect(1300)}
  }catch(e){
    connectionStatus(false)
    if(!first())$('score').textContent='Score unavailable. Retrying…'
    retryConnect(2500)
  }finally{connecting=false}
}

window.addEventListener('offline',()=>{clearTimeout(reconnectTimer);connectionStatus(false);ws?.close()})
window.addEventListener('online',()=>{if(!ws||ws.readyState===WebSocket.CLOSED)retryConnect(0)})
let installPrompt
window.addEventListener('beforeinstallprompt',event=>{
  event.preventDefault()
  installPrompt=event
  $('install').hidden=false
})
$('install').onclick=async()=>{
  if(installPrompt){
    try{await installPrompt.prompt()}catch{toast('Use the browser menu to install Krikbuzz.')}
    installPrompt=null
    $('install').hidden=true
  }else toast('Tap Share, then Add to Home Screen.')
}
window.addEventListener('appinstalled',()=>{$('install').hidden=true;toast('Krikbuzz installed')})
if('serviceWorker' in navigator){
  navigator.serviceWorker.addEventListener('message',e=>{
    if(e.data?.type==='show-match')$('match').scrollIntoView()
  })
  navigator.serviceWorker.register('/sw.js').then(()=>navigator.serviceWorker.ready).then(()=>{
    cacheReady=true
    cacheStatus()
    if(/iPhone|iPad|iPod/.test(navigator.userAgent)&&!navigator.standalone)$('install').hidden=false
  }).catch(()=>{cacheReady=null;cacheStatus()})
}else{cacheReady=null;cacheStatus()}
const saved=readSaved('demoScore')
try{
  if(saved?.balls?.length){
    balls=saved.balls
    summary=saved.summary
  }else{
    const latest=readSaved('lastBall')
    if(latest)balls=[latest,...(readSaved('gameHistory')||[]).filter(b=>b.game===latest.game&&b.seq<latest.seq)]
  }
  if(first()){
    render()
    cursor=first().seq
    connectionStatus(false)
  }
}catch{balls=[];summary=null}
if(!navigator.onLine&&!first())$('score').textContent='Connect once to save a scorecard.'
setSession(session)
connect()
$('navChat').onclick=$('goChat').onclick=()=>document.querySelector('[data-tab=chat]').click()
$('goAsk').onclick=()=>document.querySelector('[data-tab=ask]').click()
const view=new URLSearchParams(location.search).get('view')
if(view==='ask')$('goAsk').click()
else if(view==='card'||(!navigator.onLine&&first()))document.querySelector('[data-tab=card]').click()
