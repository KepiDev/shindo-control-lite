from unittest import TestCase
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
from threading import Barrier
from sc import open_db, sync

class ConcurrentSyncTest(TestCase):
    def test_two_importers_do_not_conflict_or_duplicate(self):
        with tempfile.TemporaryDirectory() as t:
            fixture=Path(t)
            path=fixture/'source.jsonl'
            rows=[dict(v=1,source='qa',event_id=f'qa-{i}',at='2025-01-15T04:04:00Z',
                       project='fixture',task='test',kind='milestone',basis='MEASURED',
                       data={'message':f'line {i}'}) for i in range(120)]
            path.write_text('\n'.join(json.dumps(r) for r in rows),encoding='utf-8')
            database=fixture/'state.sqlite'
            with open_db(database) as init: pass
            init.close()
            go=Barrier(2)
            def run():
                c=open_db(database)
                try:
                    go.wait(timeout=4)
                    return sync(c,path)
                finally: c.close()
            with ThreadPoolExecutor(2) as pool:
                results=[pool.submit(run) for _ in range(2)]
                self.assertEqual([(0,120),(120,0)],sorted(f.result(timeout=12) for f in results))
            c=open_db(database)
            try:self.assertEqual(120,c.execute('SELECT COUNT(*) FROM events').fetchone()[0])
            finally:c.close()