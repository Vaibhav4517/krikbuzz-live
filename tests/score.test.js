// Run with node --test tests/score.test.js. No browser or server required.
const test = require('node:test')
const assert = require('node:assert/strict')
const {inningsStats, oversText} = require('../frontend/score.js')

test('legal balls, maidens, extras, boundaries and partnerships', () => {
  const score = {game:3, innings:2, runs:12, wickets:1, legalBalls:9}
  const events = [0,0,0,0,0,0,'Wd','Nb',4,'W',6].map((outcome,i) => ({
    outcome, game:3, innings:2, over:i<6?1:2, closed:i===5,
    batter:i<10?'A':'B', bowler:i<6?'C':'D',
    legal:!['Wd','Nb'].includes(outcome), wicket:outcome==='W',
    runs:typeof outcome==='number'?outcome:outcome==='W'?0:1,
    overRuns:i<6?0:[1,2,6,6,12][i-6]
  })).reverse()
  events.push({...events[0],innings:1}, {...events[0],game:2})
  const stats = inningsStats(score, events)
  assert.equal(stats.complete,true)
  assert.equal(oversText(9),'1.3')
  assert.equal(stats.bowlers.get('C').maidens,1)
  assert.deepEqual(stats.bowlers.get('D'),{name:'D',balls:3,runs:12,wickets:1,maidens:0})
  assert.deepEqual(stats.falls,[{name:'A',bowler:'D',score:'6/1',at:'1.2'}])
  assert.equal(stats.boundaries.get('A')[4],1)
  assert.equal(stats.boundaries.get('B')[6],1)
  assert.deepEqual([stats.wides,stats.noBalls,stats.standRuns,stats.standBalls],[1,1,6,1])
  assert.equal(stats.overs[1].score,'12/1')
  assert.equal(inningsStats(score,events.slice(1)).complete,false)
})
