"""MongoDB Atlas persistence. Run blocking PyMongo operations via database.call."""
import json
import os
import time
import uuid
from datetime import datetime, timezone, timedelta

from pymongo import MongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

from .cricket import BUCKETS, deliver, points, start
from .intelligence import lines


class MongoStore:
    def connect(self):
        self.client = MongoClient(os.environ["MONGODB_URI"], appname="KrikbuzzLive",
                                  serverSelectionTimeoutMS=10000, connectTimeoutMS=7000,
                                  timeoutMS=15000)
        self.db = self.client[os.getenv("MONGODB_DB") or "krikbuzz_live"]
        self.db.command("ping")

    def initialize(self):
        self.connect()
        db = self.db
        db.users.create_index("email", unique=True)
        db.sessions.create_index("expires", expireAfterSeconds=0)
        db.balls.create_index([("game",1),("_id",-1)])
        db.bets.create_index([("uid",1),("game",-1),("innings",-1),("over",-1)],unique=True)
        db.bets.create_index([("game",1),("innings",1),("over",1)])
        db.events.create_index("expires", expireAfterSeconds=0)
        db.chat.create_index("created")
        db.highlights.create_index([("game",-1),("innings",-1)],unique=True)
        db.state.update_one({"_id":"demo"},{"$setOnInsert":{"seq":0,"event":0,"ball":None}},upsert=True)

    def transaction(self, fn):
        with self.client.start_session() as session:
            return session.with_transaction(fn, read_concern=ReadConcern("snapshot"),
                                            write_concern=WriteConcern("majority"))

    def latest(self):
        return self.db.state.find_one({"_id":"demo"},{"ball":1})["ball"]

    def boundary(self):
        state = self.db.state.find_one({"_id":"demo"},{"seq":1,"event":1})
        return state["seq"],state["event"]

    @staticmethod
    def event(number,message):
        return dict(_id=number, data=json.dumps(message),
                    expires=datetime.now(timezone.utc)+timedelta(hours=1))

    def next_event(self,session):
        state = self.db.state.find_one_and_update(
            {"_id":"demo"},{"$inc":{"event":1}},projection={"event":1},
            return_document=ReturnDocument.AFTER,session=session)
        return state["event"]

    def events_after(self,cursor,end=None):
        limits={"$gt":cursor}
        if end is not None:
            limits["$lte"]=end
        rows=self.db.events.find({"_id":limits}).sort("_id",1).limit(256)
        return [(r["_id"],r["data"]) for r in rows]

    def deliveries(self,cursor,end):
        rows=self.db.balls.find({"_id":{"$gt":cursor,"$lte":end}},{"_id":0}).sort("_id",1).limit(100)
        return [(b["seq"],json.dumps(b)) for b in rows]

    def board(self,session=None):
        return list(self.db.bets.aggregate([
            {"$match":{"points":{"$ne":None}}},
            {"$group":{"_id":"$uid","name":{"$first":"$name"},
                       "points":{"$sum":"$points"},"predictions":{"$sum":1}}},
            {"$sort":{"points":-1,"_id":1}},{"$limit":100},
            {"$project":{"_id":0,"id":"$_id","name":1,"points":1,"predictions":1}}
        ],session=session))

    def tick(self,force=False,*,with_events=False):
        # A conditional state update elects one simulator per delivery.
        # Retrying a transaction cannot publish an event before the commit.
        def write(session):
            last=self.db.state.find_one({"_id":"demo"},{"ball":1},session=session)["ball"]
            now=time.time()
            if last and not force and now-last["created"]<2.35:
                return None
            b=deliver(last["score"] if last else start(),last["seq"]+1 if last else 1)
            b.update(created=now,commentary=lines(b)["play"])
            previous=self.db.state.find_one_and_update(
                {"_id":"demo","seq":b["seq"]-1},
                {"$set":{"ball":b,"seq":b["seq"]},"$inc":{"event":1+int(b["closed"])}},
                projection={"event":1},session=session)
            number=previous["event"]+1
            self.db.balls.insert_one(dict(b,_id=b["seq"]),session=session)
            events=[self.event(number,b)]
            if b["closed"]:
                target={k:b[k] for k in ("game","innings","over")}
                scores=[points(bucket,b["overRuns"]) for bucket in BUCKETS]
                self.db.bets.update_many({**target,"points":None},[{"$set":{"points":{
                    "$arrayElemAt":[scores,{"$indexOfArray":[BUCKETS,"$bucket"]}]}}}],session=session)
                events.append(self.event(number+1,dict(type="leaderboard",leaderboard=self.board(session))))
            self.db.events.insert_many(events,session=session)
            if with_events:
                return b,[(e["_id"],e["data"]) for e in events]
            return b
        return self.transaction(write)

    def save_commentary(self,b):
        def write(session):
            number=self.next_event(session)
            self.db.balls.update_one({"_id":b["seq"]},{"$set":{"commentary":b["commentary"]}},session=session)
            msg=dict(type="commentary",seq=b["seq"],commentary=b["commentary"])
            self.db.events.insert_one(self.event(number,msg),session=session)
        self.transaction(write)

    def save_summary(self,recap):
        def write(session):
            number=self.next_event(session)
            self.db.highlights.replace_one({"game":recap["game"],"innings":recap["innings"]},
                                            recap,upsert=True,session=session)
            self.db.events.insert_one(self.event(number,recap),session=session)
        self.transaction(write)

    def snapshot(self):
        def read(session):
            state=self.db.state.find_one({"_id":"demo"},{"event":1,"ball.game":1},session=session)
            recent=list(self.db.balls.find({},{"_id":0},session=session).sort("_id",-1).limit(36))
            history=list(self.db.balls.find({"game":state["ball"]["game"],"_id":{"$lt":recent[-1]["seq"]}},
                         {"_id":0,"score":0,"next":0,"deliveries":0},session=session).sort("_id",-1))
            chat=list(self.db.chat.find({},{"_id":0,"uid":0},session=session).sort("_id",-1).limit(50))
            recap=self.db.highlights.find_one({},{"_id":0},sort=[("game",-1),("innings",-1)],session=session)
            return dict(balls=recent,history=history,eventId=state["event"],chat=chat[::-1],
                        leaderboard=self.board(session),summary=recap)
        return self.transaction(read)

    def find_user(self,email):
        return self.db.users.find_one({"email":email},{"_id":0,"attempts":0})

    def create_user(self,email,name,password):
        uid=uuid.uuid4().hex
        row=dict(id=uid,email=email,name=name,password=password,role="fan")
        try:
            self.db.users.insert_one(dict(row,_id=uid))
        except DuplicateKeyError:
            return None
        return row

    def set_role(self,email,role):
        return self.db.users.update_one({"email":email},{"$set":{"role":role}}).matched_count

    def create_session(self,token,uid,expires):
        self.db.sessions.insert_one(dict(_id=token,uid=uid,expires=datetime.fromtimestamp(expires,timezone.utc)))

    def delete_session(self,token):
        self.db.sessions.delete_one({"_id":token})

    def session_user(self,token):
        session=self.db.sessions.find_one({"_id":token,"expires":{"$gt":datetime.now(timezone.utc)}})
        if session:
            return self.db.users.find_one({"_id":session["uid"]},{"_id":0,"id":1,"name":1,"role":1})

    def predict(self,actor,data):
        def write(session):
            # Write the same state document as tick, preventing snapshot write skew.
            match={"_id":"demo"}
            for k in ("game","innings","over"):
                if k in data:
                    match["ball.next."+k]=data[k]
            row=self.db.state.find_one_and_update(match,{"$inc":{"predictions":1}},
                                                  projection={"ball.next":1},session=session)
            if not row:
                return None
            pick=dict(**row["ball"]["next"],bucket=data["bucket"])
            self.db.bets.insert_one(dict(pick,uid=actor["id"],name=actor["name"],points=None),session=session)
            return pick
        try:
            return self.transaction(write)
        except DuplicateKeyError:
            return None

    def picks(self,uid):
        return list(self.db.bets.find({"uid":uid},{"_id":0,"name":0})
                    .sort([("game",-1),("innings",-1),("over",-1)]).limit(5))

    def allow_chat(self,uid):
        # The last five timestamps are enough to enforce a sliding window.
        now=time.time()
        result=self.db.users.update_one(
            {"_id":uid,"$or":[{"attempts.4":{"$exists":False}},{"attempts.0":{"$lte":now-10}}]},
            {"$push":{"attempts":{"$each":[now],"$sort":1,"$slice":-5}}})
        return bool(result.matched_count)

    def add_chat(self,actor,text):
        def write(session):
            number=self.next_event(session)
            msg=dict(type="chat",id=number,name=actor["name"],text=text,created=time.time())
            self.db.chat.insert_one(dict(msg,_id=number,uid=actor["id"]),session=session)
            self.db.events.insert_one(self.event(number,msg),session=session)
            return msg
        return self.transaction(write)

    def clear_chat_before(self, cutoff):
        def write(session):
            query={"type":"chat","created":{"$lt":cutoff}}
            ids=[r["_id"] for r in self.db.chat.find(query,{"_id":1},session=session)]
            if not ids:
                return 0
            number=self.next_event(session)
            # Each chat message shares its ID with its replay event. Redact the
            # payload in place so subscribers still receive consecutive event IDs.
            reset=dict(type="chat-cleared",before=cutoff)
            self.db.events.update_many({"_id":{"$in":ids}},
                {"$set":{"data":json.dumps(reset)}},session=session)
            result=self.db.chat.delete_many({"_id":{"$in":ids}},session=session)
            self.db.events.insert_one(self.event(number,reset),session=session)
            return result.deleted_count
        return self.transaction(write)

    def subscribe(self,sub):
        self.db.subscriptions.replace_one({"_id":sub["endpoint"]},sub,upsert=True)

    def subscriptions(self):
        return list(self.db.subscriptions.find({},{"_id":0}))

    def unsubscribe(self,endpoint):
        self.db.subscriptions.delete_one({"_id":endpoint})
