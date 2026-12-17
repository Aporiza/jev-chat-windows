from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import unittest
from research.reply_store import Store
from research.reply_service import Problem


def example():
    return dict(id=str(uuid4()),participant=str(uuid4()),message='明天一起吃饭吗',reply='几点见呀？',
                score=4,tags=['自然得体'],note='没有擅自答应',mode='assist',provider='openai',
                model='gpt-test',version='single-v1',case_id='',intent='clarify',reserve=None,
                called=True,action='reply',latency_ms=510,input_tokens=20,output_tokens=6,
                candidates=3,blocked=1,personalized=False,feedback_used=False)


class StoreTest(unittest.TestCase):
    def test_roundtrip(self):
        with TemporaryDirectory() as directory:
            f=Path(directory)/'ratings.sqlite3'
            s=Store(f)
            row=example()
            saved=s.save(row,True)
            self.assertEqual(saved['source'],'remote')
            self.assertEqual(Store(f).list(),[saved])
            self.assertEqual(s.save(row,True),saved)
            self.assertEqual(len(s.list()),1)
            with self.assertRaises(Problem):
                s.save(dict(row,score=1),True)
            for k in ('message','reply','score','tags','note'):
                self.assertEqual(saved[k],row[k])
            s.delete(row['id'])
            self.assertEqual(s.list(),[])

    def test_bad_data(self):
        with TemporaryDirectory() as directory:
            s=Store(Path(directory)/'test.sqlite3')
            for overrides in (dict(api_key='TEST'),dict(message=''),dict(note='sk-proj-'+'1'*32),
                              dict(score=True),dict(score=0),dict(tags=['unknown']),dict(tags=['太正式']*2)):
                with self.assertRaises(Problem):
                    s.save(dict(example(),**overrides),True)
            self.assertFalse(s.list())
