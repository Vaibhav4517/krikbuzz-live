'use strict'
const $ = id => document.getElementById(id)
const base = '/api/matches/demo/'
const paths = {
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
let session = JSON.parse(localStorage.sessionData||'null')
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
  const data=await res.json()
  if(res.status===401 && session) setSession(null)
  if(!res.ok) throw Error(data.error||'Please retry.')
  return data
}
function team(code,s,active){
  return '<div class="team '+(active?'':'inactive')+'"><svg class="flag" aria-hidden="true" viewBox="0 0 60 40">'+flags[code]+'</svg><span>'+code+'</span>'+
    (s?'<strong>'+s.runs+'/'+s.wickets+'</strong><small>('+s.overs+' ov)</small>':'<small>Yet to bat</small>')+'</div>'
}
function dot(x){return '<span class="dot d'+x+'">'+x+'</span>'}
function scorecard(s){
  return '<h2>'+s.team+' • '+s.runs+'/'+s.wickets+'</h2><table><thead><tr><th>Batter</th><th>R</th><th>B</th><th>SR</th></tr></thead><tbody>'+
    s.batters.map((p,i)=>'<tr><td>'+p.name+(p.out?' · out':!s.ended&&i===s.strike?' *':'')+'</td><td>'+p.runs+'</td><td>'+p.balls+'</td><td>'+(p.balls?(100*p.runs/p.balls).toFixed(1):'–')+'</td></tr>').join('')+
    '</tbody></table><p>Extras '+s.extras+' · '+s.overs+' overs</p><br>'
}
function render(){
  const b=first(), s=b.score
  $('game').textContent='• Game '+b.game
  $('score').innerHTML=team(s.team,s,true)+(s.first?team('IND',s.first,false):team('AUS',null,false))
  const diff=s.first?s.first.runs-s.runs:0
  const situation=!s.first?(s.ended?'Australia need '+(s.runs+1):'India batting first'):
    s.ended?(diff===0?'Match tied':diff<0?'Australia won':'India won'):
    'Australia need '+(diff+1)+' from '+(120-s.legalBalls)+' balls'
  $('situation').textContent=situation+'   •   CRR '+s.runRate.toFixed(2)+(s.freeHit&&!s.ended?' • Free hit':'')
  $('dots').innerHTML=b.deliveries.map(dot).join('')+'<span class="dot empty"></span>'.repeat(b.closed?0:6-s.legalBalls%6)
  $('over').textContent='Over '+b.over
  $('total').textContent=b.overRuns+(b.overRuns===1?' run':' runs')
  $('card').innerHTML=scorecard(s)+(s.first?scorecard(s.first):'')
  renderFeed()
  renderPick()
  renderSummary()
  localStorage.lastBall=JSON.stringify(b)
}
function renderFeed(){
  $('feed').innerHTML=balls.filter(b=>b.game===first().game&&b.innings===first().innings).map(b=>
    '<article class="delivery"><small>'+(b.over-1)+'.'+b.ball+'</small>'+dot(b.outcome)+
    '<div><strong>'+b.bowler+' to '+b.batter+'</strong><p>'+escapeText(b.commentary.replace(b.bowler+' to '+b.batter+' — ',''))+'</p></div></article>').join('')
}
function renderSummary(){
  $('recap').innerHTML=summary?'<h2>Game '+summary.game+' · Innings '+summary.innings+'</h2><ol>'+summary.highlights.map(h=>'<li>'+escapeText(h)+'</li>').join('')+'</ol>':'Three highlights will appear after the first innings.'
}
function renderPick(){
  if(!first())return
  const n=first().next, pick=picks.find(p=>key(p)===key(n))
  $('prompt').textContent='How many runs in over '+n.over+'? • '+(n.innings===1?'IND':'AUS')
  for(const btn of document.querySelectorAll('.choices button')){
    btn.disabled=!!pick||!online
    btn.classList.toggle('picked',pick?.bucket===btn.textContent)
  }
  const last=picks.find(p=>p.points!=null)
  $('points').textContent=(pick?'Locked in • '+pick.bucket+' runs':'10 pts for exact · 3 pts for adjacent')+(last?' · Last +'+last.points:'')
}
async function refreshPicks(){
  if(!session)return
  try{picks=(await api('predictions')).picks; renderPick()}catch(e){toast(e.message)}
}
document.querySelectorAll('.choices button').forEach(btn=>btn.onclick=async()=>{
  if(!first()||!online)return toast('Waiting for the live match…')
  if(!session)return auth()
  try{picks.unshift(await api('predictions',{...first().next,bucket:btn.textContent}));renderPick()}
  catch(e){toast(e.message);refreshPicks()}
})
function renderChat(){
  $('chat').innerHTML=chat.length?chat.map(m=>'<article><strong>'+escapeText(m.name)+'</strong><small>'+
    new Date(m.created*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'})+'</small><p>'+escapeText(m.text)+'</p></article>').join(''):
    '<p>No messages yet. Start the conversation about this match.</p>'
  $('chat').scrollTop=$('chat').scrollHeight
}
function showBoard(){
  $('content').innerHTML='<h2>Leaderboard</h2>'+(leaderboard.length?
    '<table><tr><th>Fan</th><th>Picks</th><th>Points</th></tr>'+leaderboard.map((u,i)=>'<tr><td>'+(i+1)+'. '+escapeText(u.name)+'</td><td>'+u.predictions+'</td><th>'+u.points+'</th></tr>').join('')+'</table>':
    '<p>Scores appear after the first predicted over ends.</p>')
  $('content').dataset.mode='board'
  $('modal').showModal()
}
$('leaders').onclick=$('ranking').onclick=showBoard
$('close').onclick=()=>$('modal').close()
function setSession(value){
  session=value
  localStorage.sessionData=JSON.stringify(value)
  $('account').textContent=value?'Sign out':'Sign in'
  picks=[]
  renderPick()
  refreshPicks()
}
function auth(signup=false){
  $('content').dataset.mode='auth'
  $('content').innerHTML='<h2>'+(signup?'Create account':'Sign in')+'</h2><form id="login">'+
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
$('account').onclick=async()=>{
  if(!session)return auth()
  try{await api('/api/auth/logout',{})}catch(e){toast(e.message)}
  setSession(null)
}
$('share').onclick=async()=>{
  try{
    if(navigator.share) await navigator.share({url:location.href})
    else {await navigator.clipboard.writeText(location.href);toast('Link copied')}
  }catch(e){if(e.name!=='AbortError')toast('Copy the address from your browser.')}
}
document.querySelectorAll('[data-tab]').forEach(btn=>btn.onclick=()=>{
  for(const el of btn.parentElement.children){
    el.setAttribute('aria-pressed',el===btn)
    $(el.dataset.tab).hidden=el!==btn
  }
  asking=!$('ask').hidden
  $('mic').hidden=!asking
  $('message').placeholder=asking?'Ask a question…':'Send a message…'
  $('message').maxLength=asking?240:280
})
$('compose').onsubmit=async e=>{
  e.preventDefault()
  if(!asking&&!session)return auth()
  const text=$('message').value.trim()
  if(!text)return
  $('message').value=''
  const ask=asking
  try{
    if(ask){
      $('answer').textContent='Checking the scorecard…'
      const result=await api('ask',{question:text})
      $('answer').textContent=result.answer+' • Delivery #'+result.seq
    }else await api('chat',{text})
  }catch(err){if(ask)$('answer').textContent=err.message;else toast(err.message)}
}
document.querySelectorAll('#ask button').forEach(btn=>btn.onclick=()=>{
  $('message').value=btn.textContent
  $('compose').requestSubmit()
})
$('mic').onclick=()=>{
  const Speech=window.SpeechRecognition||window.webkitSpeechRecognition
  if(!Speech)return toast('Voice input is unavailable in this browser.')
  const voice=new Speech()
  voice.lang='en-IN'
  voice.onresult=e=>{$('message').value=e.results[0][0].transcript;$('compose').requestSubmit()}
  voice.onerror=()=>toast('Voice unavailable. Check microphone permission.')
  voice.start()
  toast('Listening…')
}
$('bell').onclick=async()=>{
  try{
    if(!('PushManager' in window)||!pushKey)return toast('Wicket alerts need Web Push setup on this server and browser.')
    if(!session)return auth()
    const manager=(await navigator.serviceWorker.ready).pushManager
    const current=await manager.getSubscription()
    if(current){await current.unsubscribe();return toast('Wicket alerts off')}
    const sub=await manager.subscribe({userVisibleOnly:true,applicationServerKey:pushKey})
    try{await api('push',sub.toJSON())}catch(e){await sub.unsubscribe();throw e}
    toast('Wicket alerts on')
  }catch(e){toast(e.message)}
}
function connectionStatus(live){
  online=live
  $('status').textContent=live?'Live':navigator.onLine?'Reconnecting':'Offline'
  $('status').classList.toggle('live',live)
  renderPick()
}
function receive(m){
  if(m.type==='ball'){
    if(m.seq<=first().seq)return
    if(m.seq!==first().seq+1){ws.close();return}
    balls=[m,...balls.slice(0,35)]
    render()
  }else if(m.type==='chat'){
    if(chat.some(c=>c.id===m.id))return
    chat=[...chat.slice(-49),m];renderChat()
  }else if(m.type==='commentary'){
    const b=balls.find(b=>b.seq===m.seq)
    if(b){b.commentary=m.commentary;renderFeed()}
  }else if(m.type==='leaderboard'){
    leaderboard=m.leaderboard
    if($('modal').open&&$('content').dataset.mode==='board')showBoard()
    refreshPicks()
  }else if(m.type==='summary'){summary=m;renderSummary()}
}
async function connect(){
  try{
    const snapshot=await api('snapshot')
    if(!first()||first().seq>=snapshot.balls[0].seq)balls=snapshot.balls
    chat=snapshot.chat;leaderboard=snapshot.leaderboard;summary=snapshot.summary;pushKey=snapshot.pushKey
    render();renderChat();refreshPicks()
    ws=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+'/ws?matchId=demo&since='+first().seq)
    ws.onopen=()=>connectionStatus(true)
    ws.onmessage=e=>receive(JSON.parse(e.data))
    ws.onclose=()=>{connectionStatus(false);setTimeout(connect,1300)}
  }catch(e){
    connectionStatus(false)
    if(!first())$('score').textContent='Score unavailable. Retrying…'
    setTimeout(connect,2500)
  }
}
if('serviceWorker' in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>toast('Offline cache unavailable.'))
if(localStorage.lastBall){balls=[JSON.parse(localStorage.lastBall)];render();connectionStatus(false)}
setSession(session)
connect()
$('goChat').onclick=()=>document.querySelector('[data-tab=chat]').click()
$('goAsk').onclick=()=>document.querySelector('[data-tab=ask]').click()
