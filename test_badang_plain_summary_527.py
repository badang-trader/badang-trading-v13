"""Readable first-screen guidance, unchanged candidate/gate calculations."""
import ast,copy,json,re,shutil,subprocess,unittest
from pathlib import Path
from badang_opportunity_525 import opportunity_score
from badang_candidate_context_526 import candidate_context
from test_badang_opportunity_525 import case

def item(side='LONG',levels=None,ready=False):
    x=case(side=side,score=100,ready=ready)
    if levels:
        key='resistance_levels' if side=='LONG' else 'support_levels'
        for tf,value in zip(('1H','4H'),levels):x['structure_427'][tf][key]=[value]
    x['opportunity_525']=opportunity_score(x)
    x['candidate_context_526']=candidate_context(x)
    return x

class PlainSummaryTests(unittest.TestCase):
    def test_plain_and_detailed_for_both_pages(self):
        if not shutil.which('node'):self.skipTest('node unavailable')
        cases=[item('LONG',[100.1,101]),item('SHORT',[99.9,99]),item('LONG',[101,102]),item('LONG',[103,104]),item('LONG',[103,104],True)]
        # A missing OI result must not be treated as zero or fabricated.
        missing=copy.deepcopy(cases[0]);missing['candidate_context_526']['oi_status']='UNAVAILABLE';missing['candidate_context_526']['oi_window']=None;missing['opportunity_525']['oi']['windows']=[]
        # Neutral/malformed score does not acquire a number or new permission.
        unknown=copy.deepcopy(cases[0]);unknown['opportunity_525'].update(status='UNVERIFIED',score=None)
        neutral=copy.deepcopy(cases[0]);neutral['opportunity_525'].update(status='NEUTRAL',score=None,technical_side='NEUTRAL')
        for name in ('app.py','badang_dashboard.py'):
            h=next(v.value for v in ast.walk(ast.parse(Path(name).read_text())) if isinstance(v,ast.Constant) and isinstance(v.value,str) and 'function plainPanel527' in v.value)
            scripts='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',h,re.S))
            a=scripts.index('function chaseAlert522(');b=scripts.index('\nfunction ',scripts.index('function summaryAudit521(',a))
            js='const e=String,esc=String;\n'+scripts[a:b]+'\nconst xs='+json.dumps(cases+[missing,unknown,neutral],ensure_ascii=False)+';'
            js+=r"""
const assert=(v,m)=>{if(!v)throw Error(m)};
for (const x of xs.slice(0,5)){
  const h=summaryAudit521(x),visible=h.split('<details><summary>세부 수치와 분석 근거 보기</summary>')[0];
  assert(visible.includes('지금 상황')&&visible.includes('가격 여유')&&visible.includes('다음 확인')&&visible.includes('미결제약정(OI)'),'plain blocks missing');
  assert(!visible.includes('1R')&&!visible.includes('손익비')&&!visible.includes('ATR')&&!visible.includes('EMA')&&!visible.includes('진입 준비도'),'technical jargon in first screen');
  assert(h.includes('세부 수치와 분석 근거 보기')&&h.includes('진입 준비도')&&h.includes('비용 반영'),'detail removed');
  assert(visible.includes('종합 후보점수 '+x.opportunity_525.score+'점'),'score changed');
  assert(visible.includes('점수는 승률이 아니에요'),'missing disclaimer');
}
const v=x=>plainPanel527(x,x.summary_audit_521);
assert(v(xs[0]).includes('예상 거래비용보다 작거나 같아요')&&v(xs[0]).includes('100.1 USDT 위'),'long cost case');
assert(v(xs[1]).includes('예상 거래비용보다 작거나 같아요')&&v(xs[1]).includes('99.9 USDT 아래'),'short cost case');
assert(v(xs[2]).includes('예상 손절 시 손실 폭보다 작아요'),'low room case');
assert(v(xs[3]).includes('예상 손절 시 손실 폭과 같거나 커요'),'adequate room case');
assert(v(xs[4]).includes('진입 검토 조건 통과'),'review label');
assert(v(xs[5]).includes('자료가 부족해요')&&!v(xs[5]).includes('계약 규모는 늘었어요'),'fabricated OI');
assert(!v(xs[6]).includes('점 / 100'),'fabricated score');
assert(v(xs[7]).includes('미결제약정(OI)')&&v(xs[7]).includes('계약 규모는 늘었어요')&&!v(xs[7]).includes('분석 방향과'),'neutral OI suppressed or attributed');
const x=xs[0];x.summary_audit_521.price_location_522.status='CHASE_LONG';const html=summaryAudit521(x);
assert(html.indexOf('추격 롱 주의')<html.indexOf('종합 후보점수'),'chase warning not first');
"""
            subprocess.run(['node'],input=js,check=True,capture_output=True,text=True)
if __name__=='__main__':unittest.main()
