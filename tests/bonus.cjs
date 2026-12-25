// Launched by python -m tests.bonus_test against a disposable instance.
const { chromium } = require('playwright')
const assert = require('node:assert/strict')

async function smoke(page) {
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  page.setDefaultTimeout(9500)
  await page.addInitScript(() => {
    window.SpeechRecognition = class {
      start(){ window.recognizer = this }
      abort(){ this.aborted = true }
    }
    let current
    window.PushManager.prototype.getSubscription = async () => current
    window.PushManager.prototype.subscribe = async ({applicationServerKey}) => {
      if(applicationServerKey.length!==65)throw Error('Invalid push key')
      const b64 = bytes => btoa(String.fromCharCode(...bytes)).replaceAll('+','-').replaceAll('/','_').replaceAll('=','')
      const pair = await crypto.subtle.generateKey({name:'ECDH',namedCurve:'P-256'},true,['deriveBits'])
      const p256dh = b64(new Uint8Array(await crypto.subtle.exportKey('raw',pair.publicKey)))
      current = {
        endpoint:'https://fcm.googleapis.com/fcm/send/test-only',
        toJSON(){return {endpoint:this.endpoint,keys:{p256dh,auth:b64(crypto.getRandomValues(new Uint8Array(16)))}}},
        async unsubscribe(){current=null;return true}
      }
      return current
    }
  })
  const host = process.env.TEST_HOST
  assert.equal(new URL(host).hostname,'127.0.0.1')
  await page.goto(host)
  await page.waitForSelector('#status.live')
  await page.evaluate(()=>navigator.serviceWorker.ready)
  await page.waitForFunction(()=>document.querySelector('#cacheStatus').textContent.includes('saved'))
  for (const width of [320,390,768,1280]){
    await page.setViewportSize({width,height:844})
    await page.click('[data-tab=card]')
    assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth), 'Layout overflow '+width)
  }
  await page.setViewportSize({width:390,height:844})
  await page.evaluate(()=>{
    const event = new Event('beforeinstallprompt',{cancelable:true})
    event.prompt = async ()=>{window.installRequested=true}
    window.dispatchEvent(event)
  })
  await page.click('#install')
  assert(await page.evaluate(()=>window.installRequested))
  await page.click('#account')
  await page.click('#toggle')
  await page.fill('[name=name]','Fan')
  await page.fill('[name=email]','bonus@example.org')
  await page.fill('[name=password]','password01')
  await page.click('#login button')
  await page.waitForSelector('#modal',{state:'hidden'})
  let predictions=0
  page.on('request',r=>{
    if(r.method()==='POST'&&r.url().endsWith('/predictions'))predictions++
  })
  await page.evaluate(()=>{
    const options=document.querySelectorAll('.choices button')
    options[0].click()
    options[1].click()
  })
  await page.waitForSelector('.choices .picked')
  assert.equal(predictions,1)
  await page.click('#ranking')
  await page.waitForSelector('#content h3')
  await page.keyboard.press('Escape')
  await page.fill('#message','Go India!')
  await page.click('[aria-label=Send]')
  await page.waitForSelector('#chat article')
  assert((await page.innerText('#chat')).includes('Go India!'))
  console.log('Prediction double click, leaderboard and fan chat passed')
  await page.click('#bell')
  await page.waitForSelector('#bell[aria-pressed=true]')
  await page.click('#bell')
  await page.waitForSelector('#bell[aria-pressed=false]')
  const worker = page.context().serviceWorkers()[0]
  const note = await worker.evaluate(async()=>{
    let shown, finished
    self.registration.showNotification = async (title,options)=>{shown={title,...options}}
    const event = new Event('push')
    event.data={json:()=>({seq:27,title:'Wicket! · IND 80/3',body:'S. Gill b M. Starc · 9.1 ov'})}
    event.waitUntil=promise=>{finished=promise}
    self.dispatchEvent(event)
    await finished
    return shown
  })
  assert.equal(note.tag,'wicket-27')
  assert(note.title.includes('80/3')&&note.body.includes('Gill'))
  console.log('Wicket toggle and service worker notification passed')
  await page.click('#goAsk')
  await page.click('#mic')
  await page.waitForSelector('#voiceStatus')
  await page.evaluate(()=>window.recognizer.onresult({resultIndex:0,results:[{isFinal:false,0:{transcript:'Who is'}}]}))
  assert.equal(await page.innerText('#voiceStatus'),'Who is')
  await page.click('#mic')
  assert(await page.evaluate(()=>window.recognizer.aborted))
  await page.click('#mic')
  await page.evaluate(()=>window.recognizer.onresult({resultIndex:0,results:[{isFinal:true,0:{transcript:'Who is the top scorer?'}}]}))
  await page.waitForFunction(()=>document.querySelector('#answer').textContent.includes('Delivery'))
  assert.equal(await page.innerText('#question'),'Who is the top scorer?')
  await page.click('#mic')
  await page.evaluate(()=>window.recognizer.onerror({error:'not-allowed'}))
  assert((await page.innerText('#toast')).includes('microphone'))
  await page.click('#mic')
  await page.click('#goChat')
  assert(await page.evaluate(()=>window.recognizer.aborted))
  console.log('Voice question, cancellation, microphone denial and tab switch passed')
  await page.context().setOffline(true)
  await page.waitForSelector('#saved')
  const stored = await page.evaluate(()=>JSON.parse(localStorage.demoScore).balls[0].seq)
  await page.goto(host+'?view=card')
  await page.waitForSelector('#figures table')
  assert((await page.innerText('#saved')).includes('#'+stored))
  assert((await page.innerText('#card')).includes('Bowler'))
  assert.equal(await page.innerText('#status').then(s=>s.toLowerCase()),'offline')
  assert(await page.isDisabled('.choices button:first-child'))
  await page.context().setOffline(false)
  await page.waitForSelector('#status.live')
  await page.waitForFunction(seq=>JSON.parse(localStorage.demoScore).balls[0].seq>seq,stored)
  assert(await page.isHidden('#saved'))
  assert.deepEqual(errors,[])
  console.log('Offline scorecard shortcut, reconnect and fresh delivery passed')
}

;(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM})
  try{
    const page=await browser.newPage({permissions:['notifications'],viewport:{width:390,height:844}})
    await smoke(page)
  }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1})
