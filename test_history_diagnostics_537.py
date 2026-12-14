"""History diagnostic must distinguish exhausted pagination from successful history."""
import unittest
from unittest.mock import patch
from bitget_market_data import fastest_candles

class HistoryDiagnosticsTests(unittest.TestCase):
    def test_empty_history_page_reports_stop_reason(self):
        step=86400000
        now=1760000000000
        offset=16*3600000
        newest=((now-offset)//step-1)*step+offset
        page=[[str(newest-i*step),"100","101","99","100","10"] for i in range(89)]
        with patch("bitget_market_data.time.time",return_value=now/1000),patch("bitget_market_data._get",side_effect=[page,[]]) as get:
            with self.assertRaisesRegex(ValueError,"history_stop=empty_history_page") as caught:
                fastest_candles("SOXLUSDT","1D")
            self.assertIn("history_pages=1",str(caught.exception))
            self.assertEqual(get.call_count,2)
            self.assertTrue(all(c.args[1]["granularity"]=="1D" for c in get.call_args_list))

    def test_history_cursor_uses_oldest_observed_timestamp(self):
        step=86400000
        now=1760000000000
        offset=16*3600000
        newest=((now-offset)//step-1)*step+offset
        page=[[str(newest-i*step),"100","101","99","100","10"] for i in range(89)]
        requests=[]
        def fake_get(path,params):
            requests.append((path,params))
            return page if len(requests)==1 else []
        with patch("bitget_market_data.time.time",return_value=now/1000),patch("bitget_market_data._get",side_effect=fake_get):
            with self.assertRaises(ValueError):
                fastest_candles("SOXLUSDT","1D")
        self.assertEqual(requests[1][1]["endTime"],str(newest-88*step))

if __name__=="__main__":unittest.main()
