"""Pure scoring logic. Overs in the API start at 1, displayed overs count completed balls."""
import random

TEAMS = {
    "IND": ["S. Gill","Y. Jaiswal","S. Yadav","T. Varma","H. Pandya","R. Pant","A. Patel","K. Yadav","J. Bumrah","M. Siraj","A. Singh"],
    "AUS": ["T. Head","M. Marsh","J. Inglis","G. Maxwell","T. David","M. Stoinis","M. Wade","P. Cummins","M. Starc","A. Zampa","J. Hazlewood"]
}
BUCKETS = ["0-5","6-10","11+"]
# Five bowlers per side, four overs each. Maxwell takes the spin overs
# for Australia so the wicketkeeper stays behind the stumps.
BOWLERS = {"IND": [10,9,8,7,6], "AUS": [10,8,7,9,3]}
OUTCOMES = [0]*11 + [1]*13 + [2]*4 + [3] + [4]*5 + [6]*2 + ["W"]*2 + ["Wd","Nb"]


def points(bucket, runs):
    distance = abs(BUCKETS.index(bucket) - int(runs >= 6) - int(runs >= 11))
    return [10,3,0][distance]


def start(game=1, first=None):
    team = "AUS" if first else "IND"
    return dict(game=game, innings=2 if first else 1, team=team, first=first,
                runs=0, wickets=0, legalBalls=0, strike=0, partner=1,
                batters=[dict(name=n,runs=0,balls=0,out=False) for n in TEAMS[team]],
                extras=0, overs="0.0", runRate=0, recent=[], overRuns=0, ended=False)


def next_over(s):
    if s["ended"]:
        return (s["game"],2,1) if s["innings"]==1 else (s["game"]+1,1,1)
    over = s["legalBalls"]//6 + 1 + bool(s["recent"])
    if over <= 20:
        return s["game"],s["innings"],over
    return (s["game"],2,1) if s["innings"]==1 else (s["game"]+1,1,1)


def deliver(s, seq, outcome=None):
    if s["ended"]:
        s = start(s["game"],s) if s["innings"]==1 else start(s["game"]+1)
    over, ball = divmod(s["legalBalls"],6)
    batter = s["batters"][s["strike"]]
    fielding = "IND" if s["innings"]==2 else "AUS"
    bowler = TEAMS[fielding][BOWLERS[fielding][over%5]]
    if outcome is None:
        outcome = random.choice(OUTCOMES)
    if s.get("freeHit") and outcome=="W":
        outcome = 0
    legal = outcome not in ("Wd","Nb")
    runs = (0 if outcome=="W" else outcome) if legal else 1
    if legal:
        batter["balls"] += 1
        batter["runs"] += runs
        s["freeHit"] = False
    else:
        s["extras"] += 1
        if outcome=="Nb":
            s["freeHit"] = True
            batter["balls"] += 1
    if outcome=="W":
        batter["out"] = True
        s["wickets"] += 1
        s["strike"] = min(10,s["wickets"]+1)
    if legal and (bool(runs%2) != (ball==5)):
        s["strike"],s["partner"] = s["partner"],s["strike"]
    s["runs"] += runs
    s["overRuns"] += runs
    s["recent"].append(outcome)
    s["legalBalls"] += int(legal)
    n = s["legalBalls"]
    s["overs"] = "%d.%d" % divmod(n,6)
    s["runRate"] = round(6*s["runs"]/n,2) if n else 0
    s["ended"] = n==120 or s["wickets"]==10 or bool(s["first"] and s["runs"]>s["first"]["runs"])
    closed = (legal and ball==5) or s["ended"]
    event = dict(type="ball",seq=seq,matchId="demo",game=s["game"],innings=s["innings"],
                 over=over+1,ball=ball+1,legal=legal,runs=runs,wicket=outcome=="W",
                 outcome=outcome,batter=batter["name"],bowler=bowler,overRuns=s["overRuns"],
                 closed=closed,deliveries=s["recent"],score=s)
    if closed:
        s["recent"],s["overRuns"] = [],0
    event["next"] = dict(zip(("game","innings","over"),next_over(s)))
    return event
