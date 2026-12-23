'use strict'

// Derive the detailed tables from the same deliveries the fan can replay.
// Events arrive newest first. Overs and partnerships must be counted in order.
function inningsStats(score, events) {
  const innings = events.filter(b => b.game === score.game && b.innings === score.innings).reverse()
  const bowlers = new Map(), boundaries = new Map(), overs = [], falls = []
  let runs = 0, legal = 0, standRuns = 0, standBalls = 0, wides = 0, noBalls = 0
  for (const b of innings) {
    if (!bowlers.has(b.bowler)) {
      bowlers.set(b.bowler, {name:b.bowler, balls:0, runs:0, wickets:0, maidens:0})
    }
    const bowler = bowlers.get(b.bowler)
    bowler.balls += Number(b.legal)
    bowler.runs += b.runs
    bowler.wickets += Number(b.wicket)
    if (!boundaries.has(b.batter)) boundaries.set(b.batter, {4:0, 6:0})
    if (b.outcome === 4 || b.outcome === 6) boundaries.get(b.batter)[b.outcome]++
    if (b.outcome === 'Wd') wides++
    if (b.outcome === 'Nb') noBalls++
    runs += b.runs
    standRuns += b.runs
    if (b.legal) {legal++; standBalls++}
    if (b.wicket) {
      falls.push({name:b.batter, bowler:b.bowler, score:runs + '/' + (falls.length + 1), at:oversText(legal)})
      standRuns = standBalls = 0
    }
    if (overs.at(-1)?.number !== b.over) {
      overs.push({number:b.over, bowler:b.bowler, deliveries:[], wickets:0})
    }
    const over = overs.at(-1)
    over.deliveries.push(b.outcome)
    over.wickets += Number(b.wicket)
    over.runs = b.overRuns
    over.score = runs + '/' + falls.length
    over.closed = b.closed
    if (b.closed && !b.overRuns && legal === b.over * 6) bowler.maidens++
  }
  const complete = innings.length && innings[0].over === 1 &&
    legal === score.legalBalls && runs === score.runs && falls.length === score.wickets
  return {bowlers, boundaries, overs, falls, standRuns, standBalls, wides, noBalls, complete}
}

function oversText(balls) {
  return Math.floor(balls / 6) + '.' + balls % 6
}

if (typeof module !== 'undefined') module.exports = {inningsStats, oversText}
