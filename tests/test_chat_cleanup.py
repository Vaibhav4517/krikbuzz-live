import json
import unittest
from unittest.mock import MagicMock

from backend.mongo_store import MongoStore


class ChatCleanup(unittest.TestCase):
    def test_only_old_messages_and_their_replay_payloads_change(self):
        store=MongoStore()
        store.db=MagicMock()
        session=object()
        store.transaction=lambda fn: fn(session)
        store.next_event=MagicMock(return_value=22)
        store.db.chat.find.return_value=[{"_id":7},{"_id":19}]
        store.db.chat.delete_many.return_value.deleted_count=2
        self.assertEqual(store.clear_chat_before(1000),2)
        store.db.chat.find.assert_called_once_with(
            {"type":"chat","created":{"$lt":1000}},{"_id":1},session=session)
        selector={"_id":{"$in":[7,19]}}
        store.db.chat.delete_many.assert_called_once_with(selector,session=session)
        reset={"type":"chat-cleared","before":1000}
        store.db.events.update_many.assert_called_once_with(
            selector,{"$set":{"data":json.dumps(reset)}},session=session)
        event=store.db.events.insert_one.call_args.args[0]
        self.assertEqual(event["_id"],22)
        self.assertEqual(json.loads(event["data"]),reset)
        store.db.chat.find.return_value=[]
        self.assertEqual(store.clear_chat_before(1000),0)
        store.next_event.assert_called_once_with(session)
