import copy,json,tempfile,unittest
from pathlib import Path
from badang_oi_archive_536 import *
from badang_oi_direct_516 import endpoint_change
from test_badang_rebound_532 import record,BREAK,LOW,BOUNCE,INSIDE,RECLAIM
from badang_rebound_532 import rebound_context
from badang_rebound_alignment_535 import rebound_alignment

STEP=900000
BASE=1798401600000//STEP*STEP
SYM='BTCUSDT'
def payloads(begin,end,delta=0):
    # Same raw opening bucket label, coarse value equals last fine observation.
    def v(t):return 1000+(t-BASE)//300000+delta
    def mk(p):
        r=PERIOD_MS[p];return {'list':[{'symbol':SYM,'timestamp':str(t),'openInterest':str(v(t+r-300000))}
            for t in range(begin,end,r)]}
    return {p:mk(p) for p in ('5m','15m')}
def capture(begin,end,available=None,delta=0):
    return make_capture(SYM,end,available or end+1000,payloads(begin,end,delta))
def archive(*c):
    return dict(empty_archive(),captures=list(c))

class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.c=capture(BASE,BASE+8*STEP)
        self.now=BASE+12*STEP
        self.live=verified_capture(capture(BASE+5*STEP,self.now))
        self.assertTrue(self.live)
    def test_archive_augments_only_verified_overlap(self):
        old=copy.deepcopy(self.live);a=archive(self.c)
        merged,r=augment(self.live,a,SYM,self.now)
        p=r['periods']['15m'];self.assertEqual(p['status'],'ARCHIVE_EXTENDED')
        self.assertEqual(p['matching_overlap'],3)
        self.assertEqual(p['added_count'],5)
        self.assertEqual(self.live,old)
        self.assertEqual(merged['15m'][BASE+STEP],verified_capture(self.c)['15m'][BASE+STEP])
        self.assertEqual(r['used_in_score'],False)
        self.assertEqual(r['entry_gate_changed'],False)
        self.assertEqual(r['order_authorized'],False)
        assert endpoint_change(merged['15m'],BASE+STEP,self.now)
        self.assertIsNone(endpoint_change(self.live['15m'],BASE+STEP,self.now))
        d=rebound_oi_context(r,self.live,merged,{'frame':'15m','observed_low_close_ms':BASE+STEP,
              'reference_close_ms':self.now},'scalp')
        self.assertEqual(d['reason'],'ARCHIVE_SUPPLEMENTED')
    def test_no_future_capture_or_other_symbol(self):
        c=copy.deepcopy(self.c);c['available_ms']=self.now+1
        b=copy.deepcopy(self.c);b['symbol']='ETHUSDT'
        for a in (archive(c),archive(b)):
            merged,r=augment(self.live,a,SYM,self.now)
            self.assertEqual(merged,self.live)
            self.assertEqual(r['periods']['15m']['status'],'ARCHIVE_EMPTY')
    def test_conflict_and_no_direct(self):
        c=capture(BASE,BASE+8*STEP,delta=50)
        merged,r=augment(self.live,archive(c),SYM,self.now)
        self.assertEqual(merged,self.live)
        self.assertEqual(r['periods']['15m']['status'],'ARCHIVE_CONFLICT')
        m,r=augment({},archive(self.c),SYM,self.now)
        self.assertEqual(m,{})
        self.assertEqual(r['periods']['15m']['status'],'DIRECT_UNVERIFIED')
    def test_excludes_revised_archived_point(self):
        c=capture(BASE,BASE+8*STEP,delta=20)
        m,bad=archive_points(archive(self.c,c),SYM,self.now)
        self.assertTrue(bad['15m']);self.assertFalse(m['15m'])
        combined,r=augment(self.live,archive(self.c,c),SYM,self.now)
        self.assertEqual(r['periods']['15m']['status'],'ARCHIVE_CONFLICT')
        self.assertEqual(combined,self.live)
    def test_no_overlap_and_missing_endpoints(self):
        m,r=augment(self.live,archive(capture(BASE-10*STEP,BASE-2*STEP)),SYM,self.now)
        self.assertEqual(m,self.live);self.assertEqual(r['periods']['15m']['status'],'ARCHIVE_OVERLAP_INSUFFICIENT')
        def d(s,e):return rebound_oi_context(r,self.live,m,{'frame':'15m','observed_low_close_ms':s,'reference_close_ms':e},'scalp')['reason']
        self.assertEqual(d(BASE+STEP,self.now),'HISTORY_TOO_SHORT')
        self.assertEqual(d(self.now,self.now),'WAIT_NEXT_CLOSE')
        self.assertEqual(d(BASE+6*STEP,self.now),'DIRECT')
        self.assertEqual(d(BASE+STEP+1,self.now),'BOUNDARY_MISMATCH')
        early={p:{t:v for t,v in series.items() if t<self.now} for p,series in self.live.items()}
        m,r=augment(early,empty_archive(),SYM,self.now)
        self.assertEqual(rebound_oi_context(r,early,m,{'frame':'15m','observed_low_close_ms':BASE+6*STEP,
                          'reference_close_ms':self.now},'scalp')['reason'],'LATEST_BUCKET_MISSING')
    def test_corrupt_inputs_fail_closed(self):
        for key,val in [('source_exchange','okx'),('unit','unknown'),('version','1')]:
            a=archive(self.c);a[key]=val
            with self.assertRaises(ValueError):augment(self.live,a,SYM,self.now)
        c=copy.deepcopy(self.c);c['raw']['15m'][0][0]+=1
        self.assertNotIn('15m',verified_capture(c))
        c=copy.deepcopy(self.c);c['raw']['15m'][0][1]=True
        self.assertNotIn('15m',verified_capture(c))
    def test_input_and_read_only_status(self):
        a=archive(self.c);s=archive_status(a,self.now)
        self.assertFalse(s['continuous_collection']);self.assertGreater(s['completed_buckets'],0)
        self.assertEqual(s['symbol_count'],1)
        self.assertEqual(append_captures(a,[self.c],self.now)['captures'],[self.c])
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'a.json';p.write_text(json.dumps(a));raw=p.read_bytes()
            self.assertEqual(load_archive(p),a);archive_status(load_archive(p),self.now)
            self.assertEqual(p.read_bytes(),raw)
    def test_actual_two_round_audit_and_retained_archive(self):
        from audit_oi_archive_536 import compare
        a=load_archive()
        report=json.loads(ARCHIVE.with_name('oi_archive_536_audit.json').read_text())
        # The audit is frozen. Later collection rounds must not affect this replay.
        a=dict(a,captures=[c for c in a['captures'] if c['available_ms']<=report['as_of_ms']])
        live=sorted([c for c in a['captures'] if c['origin']=='LIVE_CAPTURE'],key=lambda c:c['available_ms'])
        first=archive(*[c for c in a['captures'] if c['origin']=='LEGACY_REVALIDATED'],*live[:10])
        second=archive(*live[10:])
        replay,combined=compare(first,second)
        self.assertEqual(replay['periods'],report['periods'])
        self.assertEqual(replay['after'],report['after'])
        self.assertEqual(combined,a)
        self.assertEqual(sum(r['conflicting_overlap'] for r in replay['records']),0)
    def test_read_only_route_if_flask_available(self):
        import importlib.util
        if importlib.util.find_spec('flask') is None:self.skipTest('Flask unavailable locally')
        from app import app
        from unittest.mock import patch
        with patch('badang_oi_archive_536.load_archive',return_value=archive(self.c)), patch('app.time.time',return_value=self.now/1000):
            client=app.test_client();r=client.get('/api/oi-archive-536')
            self.assertEqual(r.status_code,200);j=r.get_json()
            self.assertEqual(j['symbol_count'],1)
            self.assertFalse(j['continuous_collection'])
            self.assertFalse(j['used_in_score'])
            self.assertEqual(client.post('/api/oi-archive-536').status_code,405)
    def test_scores_not_used_and_no_rebound_stage_change(self):
        f,idx,series,mode,asof,events=record([BREAK,LOW,BOUNCE,INSIDE,RECLAIM])
        withoi=rebound_context(f,idx,series,mode,asof,events)
        missing=rebound_context(f,idx,{},mode,asof,events)
        self.assertEqual(withoi['episode'],missing['episode'])
        self.assertIsNone(missing['flow']['oi_change_pct'])
        self.assertIsNotNone(withoi['flow']['oi_change_pct'])
        for r in (withoi,missing):self.assertFalse(r['used_in_score'])

if __name__=='__main__':unittest.main()
