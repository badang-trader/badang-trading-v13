"""Read-only smoke: render actual Bitget response through both real HTML scripts."""
import json
from app import app,database_url
from test_compact_559 import browser_check

DRIVER=r"""
const fs=require('fs'),vm=require('vm'),x=JSON.parse(fs.readFileSync(process.argv[2]));
const ctx=vm.createContext({x,console,document:{getElementById:()=>({addEventListener(){},style:{}}),addEventListener(){},querySelectorAll:()=>[]},window:{},setInterval:()=>0,setTimeout,clearTimeout,AbortController,URLSearchParams,fetch:async()=>({ok:true,json:async()=>({})})});
vm.runInContext(fs.readFileSync(process.argv[3],'utf8'),ctx);
const h=vm.runInContext(process.argv[4]+'(x)',ctx);
const d=vm.runInContext('compactSupportData559(x)',ctx);
const expected=x.level_rank_538?.groups?.paths?.SUPPORT?.zones||[];
if(h.indexOf('분할매수 관찰 지지선')<0||h.indexOf('분할매수 관찰 지지선')>h.indexOf('<details class="coin-detail-559"')||h.includes('class="coin-detail-559" open'))throw Error('compact not visible');
if(x.level_rank_538?.status==='AVAILABLE'&&expected.length&&!d)throw Error('actual valid rank not rendered');
if(d){for(const z of d.g.zones){if(!h.includes(z.ordinal+'차</span>'))throw Error('missing ordinal');}
 if(d.g.has_strong&&!h.includes('가장 강한 지지')&&!h.includes('공동 최강'))throw Error('strong not shown');}
else if(!h.includes('검증된 지지 가격대 확인 불가'))throw Error('missing honest unavailable');
console.log(JSON.stringify({symbol:x.symbol,mode:x.mode,as_of_ms:x.analysis_as_of_ms,rank_status:x.level_rank_538?.status,rendered_zones:d?.g?.zones?.map(({ordinal,low,high,grade})=>({ordinal,low,high,grade}))||[],best:d?.g?.best_ordinals||[],strong:d?.g?.has_strong||false}));
"""
def main():
    assert not database_url(),'LIVE_SMOKE_DATABASE_MUST_BE_DISABLED'
    with app.test_client() as client:
        pages={}
        for kind,url in [('root','/'),('dashboard','/dashboard')]:
            r=client.get(url)
            assert r.status_code==200,(url,r.status_code)
            pages[kind]=r.get_data(as_text=True)
            assert 'id="compact-559-css"' in pages[kind]
        for mode in ('swing','scalp'):
            r=client.get('/api/v13-scan?mode='+mode+'&symbol=BTCUSDT')
            assert r.status_code==200,r.status_code
            b=r.get_json();assert not b.get('errors') and len(b.get('results',[]))==1,str(b.get('errors'))[:400]
            x=b['results'][0]
            for kind,html in pages.items():
                evidence=browser_check(html,x,kind,DRIVER)
                assert evidence.returncode==0,(kind,mode,evidence.stderr)
                print(kind,evidence.stdout.strip())
    print('PASS both live modes, both page renderers')
if __name__=='__main__':main()
