"""BADANG Trading v1.7.2 read-only dashboard. No DB or order execution."""
from flask import Blueprint, Response, request
from badang_compact_559 import compact_html

badang_dashboard = Blueprint('badang_dashboard', __name__)

HTML = r'''<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>BADANG Trading | Dashboard</title>
<style>
:root{color-scheme:dark;font-family:system-ui,-apple-system,'Malgun Gothic',sans-serif;background:#0b1220;color:#eef4ff}*{box-sizing:border-box}body{margin:0}main{max-width:1200px;margin:auto;padding:24px 16px 70px}header,.toolbar,.cards,.stats,.meta{display:flex;align-items:center;gap:12px;flex-wrap:wrap}header{justify-content:space-between;margin-bottom:24px}h1{font-size:clamp(24px,4vw,34px);margin:0}h2{font-size:18px;margin:0 0 12px}.muted{color:#98a8c1}.sub{font-size:13px}.panel,.card{background:#141f32;border:1px solid #293a55;border-radius:16px;padding:18px}.stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));margin:18px 0}.stats .panel{padding:16px}.number{font-size:28px;font-weight:750;margin-top:4px}.toolbar{margin:16px 0}button,select{background:#1c2b42;color:#edf4ff;border:1px solid #38506d;border-radius:9px;padding:10px 13px;font:inherit}button{cursor:pointer}button.primary{background:#2563eb;border-color:#2563eb}button:disabled{opacity:.6;cursor:wait}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(285px,1fr));align-items:stretch}.card{min-width:0}.head{display:flex;align-items:center;justify-content:space-between;gap:8px}.coin{font-size:20px;font-weight:750}.badge{padding:5px 9px;border-radius:7px;font-size:12px;font-weight:800;background:#374151}.LONG{background:#124c3e;color:#8df1cc}.SHORT{background:#63303a;color:#ffb1bc}.WAIT{background:#364152;color:#d6deeb}.price{font-size:25px;font-weight:750;margin:13px 0 3px;overflow-wrap:anywhere}.grid{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:16px 0}.metric{background:#10192a;border-radius:9px;padding:10px}.metric .val{font-weight:650;margin-top:4px;overflow-wrap:anywhere}.warn{color:#ffd28a}.up{color:#8df1cc}.down{color:#ffacb7}.foot{border-top:1px solid #30405a;margin-top:13px;padding-top:12px}.error{color:#ffb2b2}.empty{padding:26px;text-align:center}.detail{margin-top:12px}.detail summary{cursor:pointer;color:#a9c7ff}.detail pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:11px;color:#becbe0}a{color:#9cc3ff}@media(max-width:550px){.stats{grid-template-columns:repeat(2,minmax(0,1fr))}main{padding:18px 12px 50px}.panel,.card{padding:14px}}
.cards{grid-template-columns:repeat(auto-fit,minmax(min(100%,285px),1fr))}.head{flex-wrap:wrap}.metric{min-width:0}.flow{overflow-wrap:anywhere}
.research{margin-top:16px;overflow-wrap:anywhere}.research ul{padding-inline-start:1.3em}.research li{margin:.4em 0}.research details{margin-top:12px}.research summary{cursor:pointer}
.search{display:flex;align-items:end;flex-wrap:wrap;gap:8px;margin-bottom:14px}.search input{display:block;width:min(100%,15rem);margin-top:5px;background:#1c2b42;color:#edf4ff;border:1px solid #38506d;border-radius:9px;padding:10px 13px;font:inherit}
.zone-score{margin:.2em 0 .65em}
@media(max-width:480px){
  .toolbar{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
  .toolbar label{grid-column:1/-1}.toolbar select{width:100%}
  .search{display:grid;grid-template-columns:minmax(0,1fr)}
  .search input{width:100%}
}
.position-alert{background:#4b3528;border:1px solid #a97b46;border-radius:10px;padding:10px 12px;margin:8px 0;color:#ffe0a7;overflow-wrap:anywhere}.position-alert p{margin:5px 0}.position-alert small{font-size:12px}</style></head><body><main>
<header><div><h1>🌊 BADANG <span style="color:#75b5ff">Trading</span></h1><div class="muted sub">v1.7.2 · 실시간 요청형 분석 대시보드 · 자동매매 아님</div></div><a href="/">기존 화면 ↗</a></header>
<section class="stats"><div class="panel"><div class="muted sub">조회 완료</div><div class="number" id="total">–</div></div><div class="panel"><div class="muted sub">LONG</div><div class="number up" id="long">–</div></div><div class="panel"><div class="muted sub">SHORT</div><div class="number down" id="short">–</div></div></section>
<section class="panel"><div class="toolbar"><label>분석 모드 <select id="mode"><option value="scalp">단타 (15m·30m·1H)</option><option value="swing">스윙 (1H·4H·1D)</option></select></label><button class="primary" id="load">분석 새로고침</button><button id="next" disabled>다음 종목</button></div>
<form class="search" id="search"><label>코인 이름 또는 거래쌍<input id="symbol" type="search" enterkeyhint="search" autocapitalize="characters" spellcheck="false" placeholder="예: BTC, ETHUSDT" required maxlength="29" autocomplete="off"></label><button id="search-button" type="submit">종목 조회</button></form>
<div id="status" class="muted sub" role="status">분석을 시작하려면 종목을 조회하거나 새로고침을 눌러줘.</div><div id="updated" class="muted sub" style="margin-top:5px"></div></section>
<div class="meta" style="justify-content:space-between;margin:22px 0 12px"><h2>종목별 분석</h2><div class="muted sub" id="range">한 종목씩 조회</div></div><div id="top-targets"></div><div class="cards" id="cards"><div class="panel empty muted">데이터를 불러오지 않았어.</div></div>
<div id="research"></div>
<p class="muted sub" style="margin-top:24px">OI 현재 수량(기초자산 단위)과 과거 기간 변화율은 별도로 표시합니다. 별도의 최근 체결 조회는 일부 표본을 제공하며 연속 CVD는 미검증입니다. VWAP은 봉 기반 근삿값입니다. 모든 판단은 연구용이며 투자 수익을 보장하지 않습니다.</p>
</main><script>
'use strict';
const $=id=>document.getElementById(id);let nextOffset=0,busy=false;
const esc=x=>String(x??'–').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=(n,d=4)=>n===null||n===undefined||n===''||!Number.isFinite(Number(n))?'–':Number(n).toLocaleString('en-US',{maximumFractionDigits:d});
const pct=n=>n===null||n===undefined?'–':fmt(Number(n)*100,4)+'%';
const trend=t=>t==='UP'?'<span class="up">상승 ↑</span>':t==='DOWN'?'<span class="down">하락 ↓</span>':esc(t||'–');
const metric=(label,value)=>`<div class="metric"><div class="muted sub">${esc(label)}</div><div class="val">${value}</div></div>`;
const plainSide=s=>s==='LONG'?'상승 후보':s==='SHORT'?'하락 후보':'진입 대기';
const explainDecision=(x,s)=>{const a=Number(x.long_score),b=Number(x.short_score);if(s==='WAIT')return '현재는 진입 신호가 확정되지 않았어. 점수만 보고 진입하지 말고 다음 확정봉을 기다려줘.';if(Number.isFinite(a)&&Number.isFinite(b))return (s==='LONG'?'상승':'하락')+' 쪽 근거가 우세해 보여. 다만 점수는 수익 확률이 아니며 손절 기준을 먼저 확인해야 해.';return '방향 후보는 있지만 판단 근거를 충분히 확인할 수 없어.'};
const divergenceText=x=>{const d=x.divergence_explained_46;if(!d||typeof d!=='object')return '다이버전스 분석 자료가 없어.';const parts=[];for(const [tf,signals] of Object.entries(d)){if(!Array.isArray(signals))continue;const valid=signals.filter(z=>z&&z.status==='RECENT_UNCONFIRMED_REVERSAL'&&z.pivot_confirmed===true&&z.confirmed===false);const bull=valid.filter(z=>['regular_bullish','hidden_bullish'].includes(z.type));const bear=valid.filter(z=>['regular_bearish','hidden_bearish'].includes(z.type));if(bull.length&&bear.length)parts.push(tf+': 상승·하락 단서 혼재 (진입 확정 아님)');else if(bull.length)parts.push(tf+': 상승 단서 '+bull.map(z=>z.type.startsWith('hidden')?'추세 지속형':'일반형').join('/')+' (반전 미확정)');else if(bear.length)parts.push(tf+': 하락 단서 '+bear.map(z=>z.type.startsWith('hidden')?'추세 지속형':'일반형').join('/')+' (반전 미확정)')}return parts.length?parts.join(' · '):'최근 유효한 다이버전스 후보 없음 (과거·무효 신호 제외)'};

const waveText=x=>{const data=x.wave_by_timeframe_32||{};if(!data||typeof data!=='object')return '파동 자료 없음';const parts=[];for(const [tf,rec] of Object.entries(data)){if(!rec||rec.status!=='AVAILABLE'||!Array.isArray(rec.candidates))continue;const v=rec.candidates.filter(z=>z&&z.structure_status==='TIME_ORDER_VALID'&&z.age_class==='RECENT'&&z.completion==='UNCONFIRMED');if(!v.length)continue;const z=v[0];const side=String(z.direction||'').toLowerCase()==='up'?'상승':String(z.direction||'').toLowerCase()==='down'?'하락':'방향 불명';parts.push(tf+': '+side+' 과거 전환점 파동 후보 (현재 진행·완료 미확정)')}return parts.length?parts.join(' · '):'현재 유효한 파동 후보를 확인할 수 없어.'};
const riskText=x=>{const values=[x.entry_reference,x.stop_loss,x.take_profit_1];const side=x.recommendation;if(values.some(v=>v===null||v===undefined||v===''||typeof v==='boolean'))return '진입·손절·목표 정보 부족: 손익비 검증 불가';const [entry,stop,tp]=values.map(Number);if(![entry,stop,tp].every(Number.isFinite)||entry<=0||stop<=0||tp<=0||!['LONG','SHORT'].includes(side))return '진입·손절·목표 정보 부족: 손익비 검증 불가';const risk=side==='LONG'?entry-stop:stop-entry,reward=side==='LONG'?tp-entry:entry-tp;if(risk<=0||reward<=0)return '진입·손절·목표의 방향이 맞지 않아 재검증 필요';return '표시 가격 기준 예상 손익비 1:'+fmt(reward/risk,2)+' (수수료·슬리피지 미반영)'};

function entryReason(x){
  const action=x.price_action_45||{};
  if (action.side==='WAIT' && action.reason) return action.reason;
  return x.entry_blockers?.[0] || x.decision_427?.reasons?.[0] || '진입 조건 확인 대기';
}
function entryCheckDetails(x){
  const checks=x.signal_precision_418?.checks||{};
  const details=[];
  const alignment=checks.timeframe_alignment;
  if(alignment?.passed===false && alignment.evidence){
    const names={UP:'상승',DOWN:'하락',NEUTRAL:'중립'};
    const conflicts=Object.entries(alignment.evidence.off_trend||{})
      .map(([frame,direction])=>frame+' '+(names[direction]||'미확인'));
    details.push('진입에는 '+names[alignment.evidence.expected]+' 추세가 필요 · '+conflicts.join(', '));
  }
  const risk=checks.risk_distance;
  if(risk?.passed===false && risk.evidence){
    const {observed_pct,minimum_pct,maximum_pct}=risk.evidence;
    details.push('손절 거리 '+fmt(observed_pct,4)+'% · 허용 '+fmt(minimum_pct,4)+'~'+fmt(maximum_pct,4)+'%');
  }
  return details;
}
function marketFlowText517(c){
 const pct=v=>Number.isFinite(v)?(v>0?'+':'')+fmt(v,3)+'%':'미확인';
 const dir=v=>Number.isFinite(v)?(v>0?'상승 ':v<0?'하락 ':'보합 '):'';
 const oiDir=v=>Number.isFinite(v)?(v>0?'증가 ':v<0?'감소 ':'변화 없음 '):'';
 const result='종가 '+dir(c?.price_change_pct)+pct(c?.price_change_pct)+' · OI '+oiDir(c?.oi_change_pct)+pct(c?.oi_change_pct)+' · 봉당 거래량 '+(Number.isFinite(c?.volume_ratio)?fmt(c.volume_ratio,3)+'배':'비교 불가');
 const source=c?.price_frame?' ('+c.price_frame+'봉, 구간 전 20봉 평균 대비)':'';
 return result+source;
}
function flowMissing517(reason){
 return ({NO_VERIFIED_SERIES:'검증된 OI 이력 없음',EXACT_BOUNDARY_OR_OBSERVATION_MISSING:'양 끝 관측 시각 불일치 또는 누락',OUTSIDE_SINGLE_SERIES_RANGE:'Bitget 제공 이력 범위 밖',INVALID_OR_FUTURE_INTERVAL:'확정 구간 아님'})[reason]||'OI 비교 자료 부족';
}
function rollingPanel518(x){
 const r=x.market_rolling_518||{}, c=r.windows||{};
 const date=ms=>Number.isFinite(ms)?new Date(ms).toLocaleString('ko-KR',{timeZone:'Asia/Seoul',hour12:false}):'미확인';
 if(!Number.isFinite(r.anchor_ms)){
   const reasons={COMMON_ENDPOINT_STALE:'공통 종료 시각이 오래됐습니다.',OI_OR_CONFIRMED_CANDLE_SERIES_MISSING:'검증된 OI 또는 확정봉 자료가 부족합니다.',NO_COMMON_VERIFIED_ENDPOINT:'동일한 종료 시각을 찾지 못했습니다.'};
   return '<p class="sub muted">최근 공통 구간 비교 보류 · '+esc(reasons[r.reason]||'확정 자료 부족')+'</p>';
 }
 const labels=x.mode==='swing'?['1h','4h','24h']:['15m','1h','4h'];
 const names={'15m':'최근 15분','1h':'최근 1시간','4h':'최근 4시간','24h':'최근 24시간'};
 const rows=labels.map(k=>{
   const v=c[k]||{}, status={ROLLING_OI_ENDPOINT_MISSING:'시작·종료 OI 관측값 부족',ROLLING_PRICE_INTERVAL_MISSING:'동일 구간 확정봉 부족',VOLUME_BASELINE_UNAVAILABLE:'직전 20봉 거래량 기준값 부족'};
   return '<div class="metric"><b>'+names[k]+'</b><p>'+esc(marketFlowText517(v))+'</p><p>'+esc(v.description_ko||'동일 구간 자료 부족')+'</p>'+(v.reason?'<small>'+esc(status[v.reason]||'비교 보류')+'</small>':'')+'</div>';
 }).join('');
 return '<p><b>공통 종료 시각: '+esc(date(r.anchor_ms))+'</b> · '+esc(r.price_frame||'')+'봉 기준 · 분석 시점 '+fmt(r.anchor_age_minutes,1)+'분 전</p>'+rows+'<p class="sub muted">모든 구간의 종료 시각이 같습니다. OI는 완료 구간 내 마지막 관측값이며 롱·숏 신규 진입이나 청산 방향을 구분할 수 없습니다. 점수 미반영.</p>';
}
function breakoutHorizons520(ev){
 const r=ev?.breakout_horizons_520;
 if(!r||r.status==='NOT_BREAKOUT')return '';
 if(r.status!=='OBSERVED_BREAKOUT_CLOSE')return '<p class="muted">돌파 추적 보류 · 한 봉 양쪽 접촉 또는 기준 불일치</p>';
 const pos={BEYOND_BREAKOUT_BOUNDARY:'돌파 방향 바깥',INSIDE:'가격대 내부',OPPOSITE_SIDE:'반대편 이탈'};
 const pct=v=>Number.isFinite(v)?(v>0?'+':'')+v.toFixed(3)+'%':'미확인';
 const rows=[1,3,6].map(k=>{
   const v=r.horizons?.[String(k)];
   if(!v||v.status!=='AVAILABLE')return '<p><b>+'+k+'봉:</b> 확정 대기 ('+Number(v?.available_bars||0)+'/'+k+'봉)</p>';
   const track=v.first_opposite_close_bar!=null?' · '+Number(v.first_opposite_close_bar)+'번째 봉에서 반대편 마감 관측':v.all_closes_beyond_breakout?' · 모든 후속 종가 유지':' · 중간에 가격대 내부 마감 포함';
   return '<p><b>+'+k+'봉:</b> '+esc(pos[v.close_position]||'미확인')+esc(track)+' · 방향 기준 종가 변화 '+esc(pct(v.directional_close_pct))+'</p>'
    +'<small>최대 유리 '+esc(pct(v.max_favorable_pct))+' / 최대 불리 '+esc(pct(-v.max_adverse_pct))+'</small>';
 }).join('');
 return '<div class="section"><b>돌파 이후 1·3·6 확정봉 추적</b>'+rows+'<p class="muted">당시 고정 가격대 기준. 최대 유리·불리 움직임은 고저 범위 관측이며 체결·수익률 또는 발생 순서가 아닙니다.</p></div>';
}
function reactionPanel519(x){
 const r=x.level_reaction_519||{}, labels={SUPPORT:'지지',RESISTANCE:'저항'};
 const dt=ms=>Number.isFinite(ms)?new Date(ms).toLocaleString('ko-KR',{timeZone:'Asia/Seoul',hour12:false}):'미확인';
 const price=v=>Number.isFinite(v)?v.toLocaleString('en-US',{maximumSignificantDigits:9}):'미확인';
 const pos={ABOVE:'상단 위',BELOW:'하단 아래',INSIDE:'가격대 내부'};
 const states={NO_CONTACT:'접촉 없음',INSIDE_CLOSE:'가격대 내부 마감',SUPPORT_REACTION_CLOSE:'상단 위 마감',SUPPORT_BREAK_CLOSE:'하단 이탈 마감',RESISTANCE_REACTION_CLOSE:'하단 아래 마감',RESISTANCE_BREAK_CLOSE:'상단 돌파 마감',GAP_ACROSS_WITHOUT_TOUCH:'접촉 없는 가격 건너뜀'};
 if(r.status!=='AVAILABLE'&&r.status!=='PARTIAL')return '<div class="section"><h3>확정봉 지지·저항 반응</h3><p>검증된 Bitget 확정봉 부족으로 관측 보류</p></div>';
 const band=l=>price(l.lower)+' ~ '+price(l.upper);
 const rows=['SUPPORT','RESISTANCE'].map(side=>{
   const ev=r.latest_events?.[side], l=r.latest_levels?.[side], f=ev?.follow_up, earlier=r.latest_breakouts?.[side];
   const previousBreak=earlier&&earlier.close_ms!==ev?.close_ms?'<div class="section"><b>별도 최근 '+labels[side]+' 돌파 · '+esc(dt(earlier.close_ms))+'</b><p>당시 가격대 '+esc(band(earlier.level))+' · 종가 '+esc(price(earlier.ohlcv?.close))+'</p><p>'+esc(marketFlowText517(earlier.market_context||{}))+'</p>'+breakoutHorizons520(earlier)+'</div>':'';
   const latest=l?'<p>마지막 '+labels[side]+' 관측대 '+esc(band(l))+' · '+esc(states[r.latest_states?.[side]]||'판단 보류')+'</p>':'<p>마지막 봉 기준 '+labels[side]+' 관측대 없음</p>';
   if(!ev)return latest+'<p>최근 '+Number(r.evaluated_bars||0)+'봉 중 관측대 산출 '+Number(r.eligible_bars_by_side?.[side]||0)+'봉 · '+(r.eligible_bars_by_side?.[side]?'접촉·이탈 관측 없음':'판정 가능한 피벗 부족')+'</p>';
   let later='이후 별도 확정봉 없음';
   if(f?.status==='LATER_CLOSED_BARS_AVAILABLE'){
     later='이후 '+Number(f.closed_bars)+'봉 · 최근 종가 '+price(f.latest_close)+' ('+(pos[f.latest_close_position]||'미확인')+')';
     if(f.first_later_touch)later+=' · 첫 후속 접촉 '+dt(f.first_later_touch.close_ms)+' ('+(pos[f.first_later_touch.close_position]||'미확인')+' 마감)';
     else later+=' · 별도 접촉 없음';
   }
   return latest+'<div class="section"><b>최근 '+labels[side]+' 사건 · '+esc(dt(ev.close_ms))+'</b><p>'+esc(ev.label_ko||'판단 보류')+' · 당시 관측대 '+esc(band(ev.level))+' · 종가 '+esc(price(ev.ohlcv?.close))+'</p>'
      +(ev.both_zones_touched?'<p>한 봉에서 양쪽 접촉 · 선후 순서 판별 불가</p>':'')
      +'<p>'+esc(marketFlowText517(ev.market_context||{}))+'</p><p>'+esc(ev.market_context?.description_ko||'동일 구간 자료 부족')+'</p><p>'+esc(later)+'</p>'+breakoutHorizons520(ev)+'</div>'+previousBreak;
 }).join('');
 return '<div class="section"><h3>확정봉 지지·저항 반응</h3><p>'+esc(r.timeframe||'')+'봉 · 마지막 마감 '+esc(dt(r.last_closed_ms))+'</p>'+rows+'<p class="muted">사건 전 64봉의 확인된 피벗과 14봉 평균 실제 변동폭(TR) ±15% 관측대. 현재 전략의 지지·저항과 별도이며 단일 봉의 움직임 순서, 미래 반등/돌파 지속 여부를 보장하지 않습니다. 점수 미반영.</p></div>';
}
function directOi(x){
  const v=x.derivatives_same_exchange&&x.bitget_derivatives_snapshot?.source_exchange==='bitget'?x.bitget_derivatives_snapshot:{};
  const date=ms=>Number.isFinite(ms)?new Date(ms).toLocaleString('ko-KR',{timeZone:'Asia/Seoul',hour12:false}):'미확인';
  const quantity=Number.isFinite(v.oi_quantity_base)?fmt(v.oi_quantity_base,3)+' '+String(x.symbol||'').replace(/USDT$/,'')+' · '+date(v.oi_observed_at_ms)+' 조회':'조회 실패 또는 자료 없음';
  const rows=(x.mode==='scalp'?['5m','15m','1h','4h','24h']:['15m','1h','4h','24h']).map(k=>{
    const h=v.oi_history?.[k];
    const c=x.market_context_517?.[k];
    return '<p class="sub"><b>'+k+'</b> · '+esc(Number.isFinite(h?.oi_change_pct)?(h.oi_change_pct>0?'+':'')+fmt(h.oi_change_pct,3)+'% · '+date(h.end_ms)+' 종료':'자료 부족 또는 조회 실패')+'</p>'
      +(c&&Number.isFinite(h?.oi_change_pct)?'<p class="sub muted">'+esc(marketFlowText517(c))+'<br>'+esc(date(c.start_ms))+' → '+esc(date(c.end_ms))+'</p>':'');
  }).join('');
  return '<div class="metric"><b>미결제약정(OI) · Bitget 직접 조회</b><p class="sub">현재 수량: '+esc(quantity)+'</p>'+reactionPanel519(x)+rollingPanel518(x)+'<details><summary>거래소 고정 완료 구간 비교</summary>'+rows+'</details></div>';
}
function flowStatus(x){
  const legs=Object.values(x.structure_427||{}).flatMap(f=>(f.wave?.alternatives||[])
    .flatMap(w=>w.flow_validation?.oi_legs||[]));
  const verified=legs.filter(leg=>leg.status==='ENDPOINTS_AVAILABLE').length;
  const oi=verified ? '파동 OI 관측 '+verified+'/'+legs.length+'구간 (완료 구간 관측값)'
    : legs.length?'파동 OI 구간 대조 불가':'확정된 파동 후보 없음';
  const store=x.reversal_tracking_514?.status;
  const reversal=store==='SAVED' ? '반전 이력 저장됨'
    : store==='DATABASE_NOT_CONFIGURED' ? '반전 구간은 현재 조회만 계산'
    : store==='STORAGE_ERROR' ? '반전 이력 저장 오류' : '반전 이력 확인 대기';
  return oi+' · 연속 체결 CVD 미검증 · '+reversal;
}
function waveLines(frame){
  const directions={UP:'상승',DOWN:'하락'};
  return (frame.wave?.alternatives||[]).flatMap(wave=>{
    if(!directions[wave.direction] || !Number.isInteger(wave.wave))return [];
    const targets=(wave.future_targets||[]).map(target=>
      fmt(target.price,8)+' ('+fmt(target.ratio,3)+'배)');
    const level=wave.active_leg_invalidation??wave.invalidation;
    return [directions[wave.direction]+' '+wave.wave+'파 후보 · 현재 파동 무효화 '+fmt(level,8)
      +' · 구조 무효화 '+fmt(wave.structural_invalidation,8)
      +' · 미도달 피보나치 목표 '+(targets.join(', ')||'자료 없음'),
      ...(wave.flow_validation?.oi_legs||[]).map((leg,i)=>
        (i+1)+'파 · 파동 고저 변화 '+fmt(leg.price_change_pct,2)+'% · '+marketFlowText517(leg.market_context_517)
        +(leg.market_context_517?.description_ko?' · '+leg.market_context_517.description_ko:'')
        +(leg.oi_change_pct==null?' · '+flowMissing517(leg.missing_reason):''))];
  });
}
const waveShapeLabels={
  ABC_ZIGZAG_GEOMETRY:'ABC 지그재그',ABC_FLAT_GEOMETRY:'ABC 플랫',
  WXY_DOUBLE_ZIGZAG_GEOMETRY:'W-X-Y 복합 조정',WXYXZ_TRIPLE_ZIGZAG_GEOMETRY:'W-X-Y-X-Z 복합 조정',
  CONTRACTING_DIAGONAL_GEOMETRY:'수렴 대각삼각형',EXPANDING_DIAGONAL_GEOMETRY:'확장 대각삼각형',
  TRUNCATED_FIFTH_GEOMETRY:'절단 5파',EXTENDED_1_GEOMETRY:'1파 연장',EXTENDED_3_GEOMETRY:'3파 연장',EXTENDED_5_GEOMETRY:'5파 연장'
};
function historicalShapeText(shape){
  const label=waveShapeLabels[shape.pattern];
  if(!label)return null;
  const evidence=shape.geometry_evidence;
  const lower=shape.lower_pivot_evidence;
  const segmentLabels=shape.pattern.includes('DIAGONAL')?['1파','2파','3파','4파','5파']
    : shape.pattern.startsWith('WXY')?['W의 A','W의 B','W의 C','첫 X','Y의 A','Y의 B','Y의 C',
      '둘째 X','Z의 A','Z의 B','Z의 C']:[];
  const lowerText=lower?.status==='PIVOT_COUNTS_ONLY'
    ? ' · '+lower.timeframe+' 구간별 스윙 '+lower.leg_turn_counts.map((n,i)=>
      (segmentLabels[i]?segmentLabels[i]+' ':'')+(n??'미확인')).join(' / ')
    : lower ? ' · 하위봉 전환점 대조 불가' : '';
  if(!evidence)return label+lowerText;
  const variants={RUNNING:'러닝형',EXPANDED:'확장형',NEAR_REGULAR:'일반형에 가까움'};
  const variant=variants[evidence.variant];
  const countLabels={MATCH:'스윙 수 일치',MISMATCH:'스윙 수 다름',INCOMPLETE:'일부 스윙 수 미확인'};
  const countLabel=countLabels[lower?.expected_count_comparison];
  return label+(variant?' '+variant:'')
    +' · B 되돌림 '+fmt(evidence.b_retrace*100,1)+'% · C/A '+fmt(evidence.c_extension,2)+'배'
    +' · 판별에 필요한 내부 구성 '+evidence.expected_subdivision.join('-')+lowerText
    +(countLabel?' · '+countLabel:'');
}
function zoneScoreText(zone){
  const labels={structure:'지지·저항 구조',wave:'파동 목표',fibonacci:'피보나치',ema:'EMA',
    volume:'거래량 반응',divergence:'다이버전스',candle:'캔들 반응'};
  const components=Object.entries(zone.components||{})
    .filter(([key,value])=>labels[key]&&Number.isFinite(value)&&value>0)
    .map(([key,value])=>labels[key]+' '+fmt(value,0)+'점');
  const details=components.length?['점수 구성: '+components.join(' · ')]:[];
  const evidence=zone.divergence_evidence;
  const sourceText=rows=>[...new Set(rows.map(row=>row.timeframe+' '+row.indicator))].join(', ');
  if(evidence?.status==='APPLIED'){
    details.push('다이버전스 '+fmt(evidence.points,0)+'점 가산 · '+sourceText(evidence.matches));
  }else if(evidence?.status==='HELD_CONFLICT'){
    details.push('다이버전스 점수 보류 · 구간 근거 '+sourceText(evidence.matches)
      +' · 같은 시간봉의 반대 단서 '+sourceText(evidence.conflicts));
  }else{
    for(const reason of zone.reasons||[]){
      if(typeof reason==='string'&&reason.includes('점수 보류'))details.push(reason);
    }
  }
  return details;
}
function waveFrame542(x,tf){
 const r=x.wave_timeline_542||{},f=r.frames?.[tf],s=x.structure_427?.[tf],step={'5m':300000,'15m':900000,'30m':1800000,'1H':3600000,'4H':14400000,'1D':86400000}[tf];
 const positive=q=>Number.isFinite(q)&&q>0,integer=q=>Number.isSafeInteger(q)&&q>=0,bs=f?.bars,end=f?.reference_close_ms,ref=f?.reference_price;
 if(!step||r.version!=='5.42'||r.status!=='AVAILABLE'||r.symbol!==x.symbol||r.source_exchange!=='bitget'||r.as_of_ms!==x.analysis_as_of_ms||!integer(r.as_of_ms)||r.used_in_score!==false||r.entry_gate_changed!==false||r.order_authorized!==false||r.is_probability!==false||r.lookback!==64||r.pivot_confirmation_bars!==3||!f||f.status!=='AVAILABLE'||f.timeframe!==tf||s?.status!=='OK'||s.timeframe!==tf||!integer(end)||!integer(f.reference_open_ms)||end!==f.reference_open_ms+step||end>r.as_of_ms||r.as_of_ms-end>=step||s.last_closed_time!==f.reference_open_ms||s.last_closed_price!==ref||!positive(ref)||!Array.isArray(bs)||bs.length!==64||!bs.every((b,i)=>b&&b.open_ms===end-(bs.length-i)*step&&positive(b.high)&&positive(b.low)&&positive(b.close)&&b.low<=b.close&&b.close<=b.high)||bs.at(-1).close!==ref)return null;
 // Reconstruct the exact three-right-closed-bar confirmed turning points.
 const expected=[];
 for(let i=3;i<bs.length-3;i++){
  const b=bs[i],left=bs.slice(i-3,i),right=bs.slice(i+1,i+4);
  const hi=left.every(t=>b.high>t.high)&&right.every(t=>b.high>=t.high),lo=left.every(t=>b.low<t.low)&&right.every(t=>b.low<=t.low);
  if(hi===lo)continue;
  const v={open_ms:b.open_ms,close_ms:b.open_ms+step,price:hi?b.high:b.low,kind:hi?'H':'L',confirmed_close_ms:bs[i+3].open_ms+step,bars_since_pivot:(end-b.open_ms-step)/step};
  const last=expected.at(-1);
  if(last?.kind===v.kind){if(v.kind==='H'?v.price>last.price:v.price<last.price)expected[expected.length-1]=v}
  else expected.push(v);
 }
 const samePoints=(a,b)=>Array.isArray(a)&&a.length===b.length&&a.every((p,i)=>p&&['open_ms','close_ms','price','kind','confirmed_close_ms','bars_since_pivot'].every(k=>p[k]===b[i][k]));
 if(!samePoints(f.confirmed_points,expected)||!Array.isArray(f.candidates)||!integer(f.candidate_rejections))return null;
 const range=p=>{
  const a=bs.filter(b=>b.open_ms>p.open_ms);
  if(!a.length)return null;
  const hi=a.reduce((best,b)=>b.high>=best.high?b:best),lo=a.reduce((best,b)=>b.low<=best.low?b:best);
  return {from_close_ms:p.close_ms,to_close_ms:end,bar_count:a.length,high:hi.high,high_close_ms:hi.open_ms+step,low:lo.low,low_close_ms:lo.open_ms+step};
 };
 const actual=expected.length?range(expected.at(-1)):null,rr=f.current_range;
 if(actual?(!rr||!Object.keys(actual).every(k=>rr[k]===actual[k])):rr!==null)return null;
 const alts=s.wave?.alternatives||[],seen=new Set();
 for(const c of f.candidates){
  if(!c||![3,5].includes(c.wave)||!['UP','DOWN'].includes(c.direction)||seen.has(c.wave+'/'+c.direction))return null;
  seen.add(c.wave+'/'+c.direction);
  const a=alts.find(a=>a.wave===c.wave&&a.direction===c.direction),p=expected.slice(-c.wave),up=c.direction==='UP';
  if(!a||a.reference_price!==ref||a.stage!==c.stage||!samePoints(c.points,p)||p.length!==c.wave||!Array.isArray(a.pivot_times)||a.pivot_times.length!==p.length||!Array.isArray(a.pivot_prices)||a.pivot_prices.length!==p.length||p.some((v,i)=>a.pivot_times[i]!==v.open_ms||!positive(a.pivot_prices[i])||Math.abs(a.pivot_prices[i]-v.price)>5.00001e-9)||a.last_pivot_confirmed_close_ms!==p.at(-1).confirmed_close_ms||!actual||c.extreme_is_confirmed_pivot!==false||c.observed_extreme!==(up?actual.high:actual.low)||c.observed_extreme_close_ms!==(up?actual.high_close_ms:actual.low_close_ms)||c.observed_extreme_age_bars!==(end-c.observed_extreme_close_ms)/step||!Number.isFinite(c.latest_to_extreme_pct)||Math.abs(c.latest_to_extreme_pct-(ref/c.observed_extreme-1)*100)>1e-8||c.active_leg_invalidation!==p.at(-1).price||c.structural_invalidation!==p[c.wave===3?0:1].price||c.bars_since_last_confirmed_pivot!==p.at(-1).bars_since_pivot||c.bars_since_pivot_confirmation!==(end-p.at(-1).confirmed_close_ms)/step)return null;
 }
 if(f.candidates.length+f.candidate_rejections!==alts.length)return null;
 return f;
}
function waveTime542(ms,tf){
 if(!Number.isSafeInteger(ms)||ms<=0)return '미확인';
 return new Date(ms).toLocaleString('ko-KR',{timeZone:'Asia/Seoul',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false});
}
function waveGraph542(f,c){
 const bs=f.bars,step=f.reference_close_ms-f.reference_open_ms,ref=f.reference_price,end=f.reference_close_ms;
 const pts=c?c.points:f.confirmed_points.slice(-5),lo=Math.min(...bs.map(b=>b.low)),hi=Math.max(...bs.map(b=>b.high)),span=hi-lo||hi*.001;
 const first=bs[0].open_ms+step,X=t=>18+(t-first)/(end-first)*302,Y=p=>34+(hi-p)/span*98;
 const priceLine=bs.map(b=>X(b.open_ms+step).toFixed(2)+','+Y(b.close).toFixed(2)).join(' ');
 const guides=bs.map(b=>'<line x1="'+X(b.open_ms+step)+'" x2="'+X(b.open_ms+step)+'" y1="'+Y(b.high)+'" y2="'+Y(b.low)+'" stroke="#6c8199" opacity=".35" stroke-width="1"/>').join('');
 const col=c?.direction==='DOWN'?'#ff9696':'#ffcc80';
 const pivotLine=pts.map(p=>X(p.close_ms).toFixed(2)+','+Y(p.price).toFixed(2)).join(' ');
 const markers=pts.map((p,i)=>{const px=X(p.close_ms),py=Y(p.price),label=c?(i===0?'시작':i+'파'):(p.kind==='H'?'고점':'저점');
  return '<circle cx="'+px+'" cy="'+py+'" r="3.2" fill="'+col+'"/><text x="'+Math.max(20,Math.min(310,px))+'" y="'+Math.max(13,Math.min(153,py+(p.kind==='H'?-9:15)))+'" text-anchor="middle" font-size="9" fill="'+col+'">'+label+'</text>';
 }).join('');
 const active=c?'<circle cx="'+X(c.observed_extreme_close_ms)+'" cy="'+Y(c.observed_extreme)+'" r="4.2" fill="none" stroke="#fbbf24" stroke-width="2"/>':'';
 const latestLabel='현재 '+levelPrice533(ref);
 return '<svg viewBox="0 0 340 182" width="100%" role="img" aria-label="실제 확정봉 종가와 과거 전환점, 최신 종가" style="max-width:560px;background:#101f32;border-radius:10px"><line x1="18" x2="320" y1="'+Y(ref)+'" y2="'+Y(ref)+'" stroke="#60a5fa" opacity=".36" stroke-dasharray="2 3"/>'+guides+'<polyline points="'+priceLine+'" fill="none" stroke="#60a5fa" stroke-width="1.8"/>'+(pts.length>1?'<polyline points="'+pivotLine+'" fill="none" stroke="'+col+'" stroke-width="1.4" stroke-dasharray="3 3"/>':'')+markers+active+'<circle data-current-close="'+ref+'" cx="320" cy="'+Y(ref)+'" r="4.4" fill="#60a5fa" stroke="white" stroke-width="1.1"/><text x="315" y="14" text-anchor="end" font-size="11" font-weight="bold" fill="#b7dbff">'+esc(latestLabel)+'</text><text x="18" y="171" font-size="9" fill="#bdcfe0">'+esc(waveTime542(first,f.timeframe))+'</text><text x="320" y="171" font-size="9" fill="#bdcfe0" text-anchor="end">'+esc(waveTime542(end,f.timeframe))+'</text></svg>';
}
function alignedFrame543(x,tf){
 const root=x.technical_alignment_543||{},a=root.frames?.[tf],w=waveFrame542(x,tf),step={'5m':300000,'15m':900000,'30m':1800000,'1H':3600000,'4H':14400000,'1D':86400000}[tf];
 if(!w||root.version!=='5.43'||root.status!=='AVAILABLE'||root.symbol!==x.symbol||root.source_exchange!=='bitget'||root.as_of_ms!==x.analysis_as_of_ms||root.used_in_score!==false||root.entry_gate_changed!==false||root.order_authorized!==false||root.is_probability!==false||a?.status!=='AVAILABLE'||a.timeframe!==tf||a.reference_close_ms!==w.reference_close_ms||a.reference_price!==w.reference_price)return null;
 const same=(a,b)=>a&&b&&['open_ms','close_ms','price','kind','confirmed_close_ms','bars_since_pivot'].every(k=>a[k]===b[k]);
 const p=w.confirmed_points,z=a.fibonacci,last=p.at(-1),prev=p.at(-2),near=(n,v)=>Number.isFinite(n)&&Math.abs(n-v)<=Math.max(1e-12,Math.abs(v)*1e-10);
 if(last?!same(a.latest_turn,last):a.latest_turn!==null)return null;
 if(z?.status==='AVAILABLE'){
  if(!same(z.origin,prev)||!same(z.end,last))return null;
  const up=prev.kind==='L',sign=up?1:-1,range=w.current_range,r=(last.price-w.reference_price)/(last.price-prev.price),origin=up?range.low:range.high,ex=up?range.high:range.low,ratios=[.236,.382,.5,.618,.786];
  const pos=r<0?'BEYOND_END':r===0?'AT_END':r<1?'INSIDE_RANGE':r===1?'AT_ORIGIN':'BEYOND_ORIGIN';
  if(z.direction!==(up?'UP':'DOWN')||!near(z.current_retracement,r)||z.current_position!==pos||z.origin_status!==((origin-prev.price)*sign<0?'BROKEN':origin===prev.price?'TOUCHED':'UNBROKEN')||z.end_extended!==((ex-last.price)*sign>0)||z.origin_extreme!==origin||z.post_end_extreme!==ex||!Array.isArray(z.levels)||z.levels.length!==5||!z.levels.every((l,i)=>l.ratio===ratios[i]&&near(l.price,last.price-(last.price-prev.price)*l.ratio)))return null;
 }else if(z?.status!=='UNAVAILABLE'||(prev&&(last.price-prev.price)*(prev.kind==='L'?1:-1)>0))return null;
 if(!Array.isArray(a.divergences)||a.divergences.length!==2)return null;
 const dirs=[];
 for(const [i,kind] of ['L','H'].entries()){
  const d=a.divergences[i],ps=p.filter(p=>p.kind===kind),b=ps.at(-1),c=ps.at(-2),sign=kind==='L'?1:-1,dir=sign===1?'UP':'DOWN';
  if(d.direction!==dir||!Array.isArray(d.indicators))return null;
  if(!c){if(d.status!=='UNAVAILABLE'||d.indicators.length)return null;continue}
  const after=w.bars.filter(t=>t.open_ms>b.open_ms),ext=sign===1?Math.min(...after.map(t=>t.low)):Math.max(...after.map(t=>t.high)),breach=(ext-b.price)*sign<0,age=(w.reference_close_ms-b.confirmed_close_ms)/step,dist=(b.open_ms-c.open_ms)/step;
  if(d.status!=='AVAILABLE'||!same(d.prior,c)||!same(d.latest,b)||d.is_latest_turn!==same(b,last)||d.post_pivot_extreme!==ext||d.boundary_status!==(breach?'BROKEN':ext===b.price?'TOUCHED':'UNBROKEN')||d.bars_since_confirmation!==age||d.distance_bars!==dist||d.indicators.length!==2)return null;
  for(const [j,name] of ['RSI','MACD'].entries()){
   const k=d.indicators[j];if(k.indicator!==name)return null;
   if(!Number.isFinite(k.prior_value)||!Number.isFinite(k.latest_value)){if(k.status!=='UNAVAILABLE')return null;continue}
   const dp=(b.price-c.price)*sign,di=(k.latest_value-k.prior_value)*sign,typ=dp<0&&di>0?'REGULAR':dp>0&&di<0?'HIDDEN':null,strong=!!(typ&&Math.abs(dp)/c.price>=.0012&&Math.abs(di)>=(j===0?3:b.price*.0002)&&dist>=5&&dist<=65),status=!typ?'NOT_OBSERVED':!strong?'BELOW_EXISTING_FILTER':breach?'BROKEN':age>17?'OLDER_THAN_FILTER':'UNBROKEN';
   if(k.type!==typ||k.status!==status||k.passes_existing_geometry_filter!==strong)return null;
  }
  if(d.indicators.some(k=>k.status==='UNBROKEN'))dirs.push(dir);
 }
 if(JSON.stringify(a.divergence_directions)!==JSON.stringify(dirs)||a.opposing_evidence!==(dirs.length>1))return null;
 return a;
}
function balanceFrame544(x,tf){
 const root=x.market_balance_544||{},f=root.frames?.[tf],w=waveFrame542(x,tf),step={'5m':300000,'15m':900000,'30m':1800000,'1H':3600000,'4H':14400000,'1D':86400000}[tf];
 if(!w||!step||root.version!=='5.44'||root.status!=='AVAILABLE'||root.symbol!==x.symbol||root.source_exchange!=='bitget'||root.as_of_ms!==x.analysis_as_of_ms||root.used_in_score!==false||root.entry_gate_changed!==false||root.order_authorized!==false||root.is_probability!==false||f?.status!=='AVAILABLE'||f.timeframe!==tf||f.reference_close_ms!==w.reference_close_ms||f.reference_price!==w.reference_price||!Array.isArray(f.windows)||f.windows.length!==2)return null;
 const end=f.reference_close_ms,ref=f.reference_price,dir=v=>v>0?'UP':v<0?'DOWN':'FLAT',near=(a,b,tol=1e-9)=>Number.isFinite(a)&&Number.isFinite(b)&&Math.abs(a-b)<=tol*Math.max(1,Math.abs(b)),round5=n=>Math.round(n*1e5)/1e5,posit=v=>Number.isFinite(v)&&v>0;
 const periods={'5m':300000,'15m':900000,'1h':3600000,'4h':14400000,'1d':86400000};
 let oiCount=0;
 for(const [i,n] of [1,4].entries()){
  const c=f.windows[i],a=end-n*step,p=w.bars.find(b=>b.open_ms===a-step)?.close;
  if(!posit(p)||c.start_ms!==a||c.end_ms!==end||c.price_frame!==tf||c.bar_count!==n||c.end_close!==ref||c.start_close!==p||c.source_exchange!=='bitget'||c.used_in_score!==false||c.baseline_bars!==20||!near(c.price_change_pct,round5((ref/p-1)*100))||c.price_direction!==dir(c.price_change_pct)||!['PRICE_VOLUME_AVAILABLE','ALIGNED_CONTEXT_AVAILABLE'].includes(c.status))return null;
  if(c.volume_ratio!==null){
   if(!posit(c.baseline_volume_mean)||!Number.isFinite(c.interval_volume_mean)||c.interval_volume_mean<0||!near(c.volume_ratio,round5(c.interval_volume_mean/c.baseline_volume_mean))||c.volume_context!==(c.volume_ratio>1?'ABOVE':c.volume_ratio<1?'BELOW':'EQUAL')&&Math.abs(c.interval_volume_mean/c.baseline_volume_mean-1)>1e-5)return null;
  }else if(c.volume_context!=='UNKNOWN')return null;
  const o=c.oi;
  if(!o||!['AVAILABLE','UNAVAILABLE'].includes(o.status)||o.latest_compatible_end_ms!==null&&(!Number.isSafeInteger(o.latest_compatible_end_ms)||o.latest_compatible_end_ms>end))return null;
  if(o.status==='AVAILABLE'){
   const e=o.evidence,k=periods[e?.source_period];
   if(!k||a%k||end%k||e.start_ms!==a||e.end_ms!==end||e.timestamp_kind!=='COMPLETED_BUCKET_END'||e.value_kind!=='LAST_OBSERVATION_WITHIN_BUCKET'||e.unit!=='base_coin'||!posit(e.start_oi)||!Number.isFinite(e.end_oi)||e.end_oi<0||!['DIRECT','ARCHIVE_SUPPLEMENTED'].includes(e.source)||!near(e.oi_change_pct,round5((e.end_oi/e.start_oi-1)*100))||c.oi_change_pct!==e.oi_change_pct||c.oi_direction!==dir(e.oi_change_pct)||c.status!=='ALIGNED_CONTEXT_AVAILABLE'||o.latest_compatible_end_ms!==end)return null;
   oiCount++;
  }else if(o.evidence!==null||c.oi_change_pct!==null||c.oi_direction!=='UNKNOWN'||c.status!=='PRICE_VOLUME_AVAILABLE'||!['NO_VERIFIED_SERIES','LATEST_BUCKET_MISSING','EXACT_START_MISSING','BOUNDARY_MISMATCH','ARCHIVE_CONFLICT','CONFLICTING_VERIFIED_SERIES'].includes(o.reason))return null;
 }
 if(oiCount!==f.oi_available_windows)return null;
 const E=f.ema,M=f.momentum,base=emaFrame539(x,tf),values=E?.values;
 if(!values||!M||!['AVAILABLE','UNAVAILABLE'].includes(E.status))return null;
 for(const [k,v] of Object.entries(values)){
  const b=base?.values?.[k];
  if(!['20','50','200'].includes(k)||!b||base.reference_close_ms!==end||base.reference_price!==ref||v.price!==b.price||v.previous_5bar_price!==b.previous_5bar_price||!posit(v.price)||v.position!==dir(ref-v.price)||!(v.slope_5bar_pct===null&&b.slope_5bar_pct===null)&&!near(v.slope_5bar_pct,b.slope_5bar_pct))return null;
 }
 const a=values['20'],b=values['50'],ed=a&&b&&a.previous_5bar_price!==null?(ref>a.price&&a.price>b.price&&a.price>a.previous_5bar_price?'UP':ref<a.price&&a.price<b.price&&a.price<a.previous_5bar_price?'DOWN':'MIXED'):'UNKNOWN';
 if(E.direction!==ed||(E.status==='AVAILABLE')!==!!Object.keys(values).length)return null;
 const trend=(v,p,m)=>v>m&&v>p?'UP':v<m&&v<p?'DOWN':'MIXED';
 const last=w.bars.at(-1),prev=w.bars.at(-2),tr=Math.max(last.high-last.low,Math.abs(last.high-prev.close),Math.abs(last.low-prev.close));
 if(![M.rsi14,M.rsi14_prior4].every(v=>Number.isFinite(v)&&v>=0&&v<=100)||![M.macd_histogram,M.macd_histogram_prior4,M.atr14,M.previous_atr14,M.true_range].every(Number.isFinite)||M.atr14<0||M.previous_atr14<0||!near(M.true_range,tr)||!near(M.atr14,(13*M.previous_atr14+tr)/14)||Math.abs(M.atr14-x.structure_427[tf].atr14)>5.01e-9||M.rsi_direction!==trend(M.rsi14,M.rsi14_prior4,50)||M.macd_direction!==trend(M.macd_histogram,M.macd_histogram_prior4,0)||!(M.previous_atr14>0?near(M.range_vs_prior_atr,tr/M.previous_atr14):M.range_vs_prior_atr===null))return null;
 const D={PRICE_4_BARS:f.windows[1].price_direction,EMA_20_50:ed,RSI_14:M.rsi_direction,MACD_HISTOGRAM:M.macd_direction,PRICE_VS_EMA_200:values['200']?.position||'UNKNOWN'},ta=alignedFrame543(x,tf);
 if(ta)for(const d of ta.divergences)if(d.is_latest_turn===true&&d.indicators.some(k=>k.status==='UNBROKEN'))D['LATEST_PIVOT_DIVERGENCE_'+d.direction]=d.direction;
 if(Object.keys(D).length!==Object.keys(f.directions||{}).length||!Object.entries(D).every(([k,v])=>f.directions[k]===v)||f.opposing_evidence!==(Object.values(D).includes('UP')&&Object.values(D).includes('DOWN')))return null;
 return f;
}
function marketBalance544(x){
 const tfs=x.mode==='swing'?['1H','4H','1D']:['5m','15m','30m','1H'],primary=x.mode==='swing'?'1H':'15m',label={PRICE_4_BARS:'최근 4봉 가격',EMA_20_50:'단기 EMA',RSI_14:'RSI 흐름',MACD_HISTOGRAM:'MACD 힘',PRICE_VS_EMA_200:'EMA200 위·아래',LATEST_PIVOT_DIVERGENCE_UP:'최신 저점 다이버전스',LATEST_PIVOT_DIVERGENCE_DOWN:'최신 고점 다이버전스'},pct=v=>Number.isFinite(v)?(v>0?'+':'')+v.toFixed(3)+'%':'미확인';
 const cards=tfs.map(tf=>{
  const f=balanceFrame544(x,tf),name=emaFrameName539(tf);
  if(!f)return '<p><b>'+name+'</b> · 동일 최신 확정봉 분석 자료 미확인</p>';
  const ups=Object.keys(f.directions).filter(k=>f.directions[k]==='UP').map(k=>label[k]),downs=Object.keys(f.directions).filter(k=>f.directions[k]==='DOWN').map(k=>label[k]);
  const brief=f.opposing_evidence?'상승·하락 근거가 함께 있어요':ups.length?'상승 쪽 기술적 단서가 있어요':downs.length?'하락 쪽 기술적 단서가 있어요':'뚜렷한 방향 근거가 부족해요';
  const rows=f.windows.map((c,i)=>{
   const o=c.oi,ev=o.evidence,vol=c.volume_ratio===null?'직전 20봉 비교 자료 부족':c.volume_ratio.toFixed(2)+'배 ('+(c.volume_context==='ABOVE'?'많음':c.volume_context==='BELOW'?'적음':'비슷함')+')';
   const reason={NO_VERIFIED_SERIES:'검증된 OI 자료 없음',LATEST_BUCKET_MISSING:'최신 봉에 맞는 OI가 아직 없음',EXACT_START_MISSING:'비교 시작 시각의 OI 없음',BOUNDARY_MISMATCH:'시간 기준이 다름',ARCHIVE_CONFLICT:'직접·보관 OI가 달라 보완하지 않음',CONFLICTING_VERIFIED_SERIES:'시간대별 OI가 달라 판단 보류'}[o.reason];
   const oi=o.status==='AVAILABLE'?pct(ev.oi_change_pct)+' ('+(ev.source==='DIRECT'?'직접 조회':'보관 자료 보완')+' · '+ev.source_period+')':reason+(o.latest_compatible_end_ms!==null?' · 마지막 확인 '+esc(waveTime542(o.latest_compatible_end_ms,tf)):'');
   const interpretation=ev?(c.price_change_pct>0&&ev.oi_change_pct>0?'가격 상승과 미결제 규모 증가가 함께 나타났어요.':c.price_change_pct>0&&ev.oi_change_pct<0?'가격은 올랐지만 미결제 규모는 줄었어요.':c.price_change_pct<0&&ev.oi_change_pct>0?'가격은 내려가고 미결제 규모는 늘었어요.':c.price_change_pct<0&&ev.oi_change_pct<0?'가격과 미결제 규모가 함께 감소했어요.':'가격 또는 OI 변화가 크지 않아요.'):'현재 가격과 정확히 같은 구간의 OI를 비교할 수 없어요.';
   return '<p><b>최근 '+(i===0?'1':'4')+'봉</b> · 가격 '+pct(c.price_change_pct)+' · 거래량 '+vol+'<br>OI '+oi+'<br><small>'+interpretation+'</small></p>';
  }).join('');
  const ema=f.ema.values,m=f.momentum,emaText=Object.entries(ema).map(([k,v])=>'EMA'+k+' '+(v.position==='UP'?'위':v.position==='DOWN'?'아래':'같음')+' ('+levelPrice533(v.price)+')').join(' · ')||'EMA 자료 미확인';
  const atr=m.range_vs_prior_atr===null?'변동폭 비교 자료 부족':'최근 봉 실제 변동폭은 직전 평균 변동폭(ATR14)의 '+m.range_vs_prior_atr.toFixed(2)+'배예요.';
  const details='<p data-balance-close="'+f.reference_price+'">최신 확정봉 '+levelPrice533(f.reference_price)+' USDT · '+esc(waveTime542(f.reference_close_ms,tf))+'</p><p><b>상승 근거:</b> '+(ups.join(' · ')||'뚜렷한 상승 단서 없음')+'</p><p><b>하락 근거:</b> '+(downs.join(' · ')||'뚜렷한 하락 단서 없음')+'</p>'+rows+'<p>'+emaText+'</p><p>RSI '+m.rsi14.toFixed(1)+' (4봉 전 '+m.rsi14_prior4.toFixed(1)+') · MACD 막대 '+(m.macd_histogram>0?'양수':m.macd_histogram<0?'음수':'0')+' · '+(m.macd_histogram>m.macd_histogram_prior4?'4봉 전보다 증가':m.macd_histogram<m.macd_histogram_prior4?'4봉 전보다 감소':'변화 없음')+'</p><p>'+atr+'</p>';
  return '<details '+(tf===primary?'open':'')+'><summary><b>'+name+' · '+brief+'</b></summary>'+details+'</details>';
 }).join('');
 return '<section class="section"><h3>상승·하락 근거 함께 보기</h3>'+cards+'<small>시간봉마다 최신 마감 시각을 별도로 확인해요. OI의 증감은 롱·숏의 어느 쪽이 늘었는지 말해주지 않으며 거래량·ATR은 방향 자체가 아니에요. 점수·진입 조건은 변경하지 않아요.</small></section>';
}

function technicalAlignment543(x){
 const tfs=x.mode==='swing'?['1H','4H','1D']:['5m','15m','30m','1H'],price=p=>levelPrice533(p)+' USDT',time=(p,t)=>esc(waveTime542(p,t));
 const cards=tfs.map(tf=>{
  const a=alignedFrame543(x,tf),name=emaFrameName539(tf);
  if(!a)return '<p><b>'+name+'</b> · 동일 확정봉 기준 자료 확인 불가</p>';
  const z=a.fibonacci,summary=z.status==='AVAILABLE'?(z.direction==='UP'?'최근 확정 상승 구간':'최근 확정 하락 구간'):'되돌림 기준 미확정';
  let fib='<p>피보나치 · 확정된 전환점 두 개가 필요해요.</p>';
  if(z.status==='AVAILABLE'){
   const ratio=z.current_retracement,desc=ratio<0?'기존 끝점을 넘어선 종가':ratio>1?'기존 시작점을 넘어선 종가':'기존 구간의 '+(ratio*100).toFixed(1)+'% 되돌림';
   const notice=z.origin_status==='BROKEN'?'기존 시작점 이탈 · 기존 구간을 현재 지지·저항으로 해석하지 마세요.':z.origin_status==='TOUCHED'?'기존 시작점 재접촉 · 추가 확인 필요.':'시작점 이탈은 관측되지 않았어요.';
   const extension=z.end_extended?' 새 극값 '+price(z.post_end_extreme)+' 관측 · 새 전환점 미확정.':'';
   fib='<p><b>피보나치 · '+summary+'</b> '+price(z.origin.price)+' → '+price(z.end.price)+'</p><small>기준 봉 마감 '+time(z.origin.close_ms,tf)+' → '+time(z.end.close_ms,tf)+'</small><p>'+desc+' · '+notice+extension+'</p><p>'+z.levels.map(l=>((l.ratio*100).toFixed(1)+'% '+price(l.price))).join(' · ')+'</p><small>과거 확정 구간의 되돌림 참고 가격이며 매수·매도 목표나 강한 지지선 확정값이 아니에요.</small>';
  }
  const div=a.divergences.map(d=>{
   const side=d.direction==='UP'?'상승':'하락',label=d.direction==='UP'?'저점':'고점';
   if(d.status!=='AVAILABLE')return '<p>'+side+' 다이버전스 · 비교할 확정 '+label+' 두 개 부족</p>';
   const evidence=d.indicators.map(k=>{
    const state={UNBROKEN:'기존 기준 충족 · 기준점 미이탈',BROKEN:'기준점 이탈 · 무효',OLDER_THAN_FILTER:'오래된 신호 · 현재 기준 밖',BELOW_EXISTING_FILTER:'움직임 약함 또는 간격 기준 밖',NOT_OBSERVED:'다이버전스 없음',UNAVAILABLE:'지표 자료 부족'}[k.status];
    const kind=k.type==='REGULAR'?'일반 '+side+' 반전 단서':k.type==='HIDDEN'?'숨은 '+side+' 추세 지속 단서':'';
    const scale=k.indicator==='RSI'?v=>v.toFixed(2):v=>Number(v.toPrecision(5)).toString();
    const vals=Number.isFinite(k.prior_value)&&Number.isFinite(k.latest_value)?' ('+scale(k.prior_value)+' → '+scale(k.latest_value)+')':'';
    return '<li><b>'+k.indicator+(k.indicator==='MACD'?'선':'')+'</b>'+vals+' · '+(kind?kind+' · ':'')+state+'</li>';
   }).join('');
   return '<p><b>'+side+' 단서 · '+label+' '+price(d.prior.price)+' → '+price(d.latest.price)+'</b></p><small>'+time(d.prior.close_ms,tf)+' → '+time(d.latest.close_ms,tf)+' · 확인 후 '+d.bars_since_confirmation+'봉 · '+(d.is_latest_turn?'최신 전환점':'이전 전환점')+'</small><ul>'+evidence+'</ul>';
  }).join('');
  const conflict=a.opposing_evidence?'상승과 하락 단서가 함께 있어요. 한 방향으로 결론 내리지 않아요.':a.divergence_directions.length?'기존 필터를 통과한 '+(a.divergence_directions[0]==='UP'?'상승':'하락')+' 단서가 있어요. 반전 확정은 아니에요.':'현재 기존 필터를 통과한 미이탈 다이버전스는 확인되지 않았어요.';
  return '<details '+(tf===(x.mode==='swing'?'1H':'15m')?'open':'')+'><summary><b>'+name+' · '+summary+'</b></summary><p data-aligned-close="'+a.reference_price+'">최신 확정봉 '+price(a.reference_price)+' · '+time(a.reference_close_ms,tf)+'</p>'+fib+'<p><b>RSI·MACD · '+conflict+'</b></p>'+div+'</details>';
 }).join('');
 return '<section class="section"><h3>기술적 분석 · 같은 전환점으로 비교</h3>'+cards+'<small>각 시간봉별 확정봉 기준. 과거 전환점과 새로 관측된 극값을 구분하며, 기존 RSI·MACD 필터를 사용해요. 종합점수·진입 조건에는 반영하지 않아요.</small></section>';
}

function swingContextData555(x){
 const r=x.swing_context_555||{},ts=['1H','4H','1D'],hour=3600000,steps={'1H':hour,'4H':4*hour,'1D':24*hour},known=['UP','DOWN'],pos=v=>Number.isFinite(v)&&v>0,dir=(a,b)=>a>b?'UP':a<b?'DOWN':'FLAT';
 if(x.mode!=='swing'||r.mode!=='swing'||r.version!=='5.55'||!['AVAILABLE','PARTIAL'].includes(r.status)||r.symbol!==x.symbol||r.source_exchange!=='bitget'||r.as_of_ms!==x.analysis_as_of_ms||!Number.isSafeInteger(r.as_of_ms)||r.lookback!==260||r.used_in_score!==false||r.entry_gate_changed!==false||r.order_authorized!==false||r.performance_validated!==false||r.is_probability!==false)return null;
 const rel=(a,b)=>!known.includes(a)||!known.includes(b)?([a,b].includes('UNAVAILABLE')?'UNAVAILABLE':'NEUTRAL'):(a===b?'ALIGNED':'OPPOSED');
 const ds=[];
 for(const tf of ts){
  const f=r.frames?.[tf],step=steps[tf],off=tf==='1D'?16*hour:0,end=Math.floor((r.as_of_ms-off)/step)*step+off;
  if(!f||f.timeframe!==tf||f.reference_close_ms!==end||!Number.isSafeInteger(f.closed_count)||f.closed_count<0)return null;
  if(f.status==='AVAILABLE'){
   const s=x.structure_427?.[tf];
   if(f.reason!==null||f.closed_count<260||f.first_open_ms!==end-260*step||!pos(f.ema20)||!pos(f.ema50)||!pos(f.reference_price)||f.ema_direction!==dir(f.ema20,f.ema50)||s?.status!=='OK'||s.last_closed_time+step!==end||s.last_closed_price!==f.reference_price)return null;
  }else if(f.status!=='UNAVAILABLE'||!['CANDLE_UNVERIFIED','PARENT_CHILD_UNVERIFIED','INSUFFICIENT_260_CLOSED_BARS'].includes(f.reason)||f.ema_direction!=='UNAVAILABLE'||f.ema20!==null||f.ema50!==null||f.reference_price!==null||f.first_open_ms!==null)return null;
  ds.push(f.ema_direction);
 }
 const p=r.prior4_price,end=Math.floor(r.as_of_ms/hour)*hour,ref=x.analysis_reference_price;
 if(!p||p.status!=='AVAILABLE'||p.bar_count!==4||p.first_open_ms!==end-4*hour||p.end_close_ms!==end||!pos(p.first_open_price)||!pos(p.last_close_price)||p.last_close_price!==ref||p.direction!==dir(p.last_close_price,p.first_open_price)||!Number.isFinite(p.change_pct)||Math.abs(p.change_pct-(p.last_close_price/p.first_open_price-1)*100)>1e-8)return null;
 const state=ds.includes('UNAVAILABLE')?'UNAVAILABLE':ds.every(d=>d===ds[0])&&known.includes(ds[0])?'ALIGNED':known.every(d=>ds.includes(d))?'OPPOSED':'NEUTRAL';
 const cand={LONG:'UP',SHORT:'DOWN'}[x.technical_side]||'UNAVAILABLE',conf=ts.filter((t,i)=>rel(cand,ds[i])==='OPPOSED');
 if(rel(cand,p.direction)==='OPPOSED')conf.push('PRIOR4_PRICE');
 if(r.status!==(ds.includes('UNAVAILABLE')?'PARTIAL':'AVAILABLE')||r.ema_alignment!==state||r.price_vs_1h_ema!==rel(ds[0],p.direction)||r.candidate_direction!==cand||!Array.isArray(r.candidate_conflicts)||r.candidate_conflicts.join('|')!==conf.join('|'))return null;
 return r;
}
function swingContext555(x){
 if(x.mode!=='swing')return '';
 const r=swingContextData555(x),header='<div class="section" style="margin:8px 0;padding:10px;border:1px solid #38506d;border-radius:10px"><b>스윙 방향 교차 점검</b>';
 if(!r)return header+'<p>확정봉 근거 확인 불가 · 방향 일치 여부를 단정하지 않아요.</p></div>';
 const ts=['1H','4H','1D'],name={'1H':'1시간','4H':'4시간','1D':'일봉',PRIOR4_PRICE:'최근 4시간 가격'},label={UP:'상승',DOWN:'하락',FLAT:'보합',UNAVAILABLE:'자료 부족'},p=r.prior4_price;
 const direction=ts.map(tf=>name[tf]+' EMA '+label[r.frames[tf].ema_direction]).join(' · ');
 const pct=(p.change_pct>0?'+':'')+p.change_pct.toFixed(Math.abs(p.change_pct)<.01?4:2)+'%';
 const notes=[];
 if(r.ema_alignment==='OPPOSED')notes.push('시간봉 EMA 방향이 서로 달라요.');
 else if(r.ema_alignment==='ALIGNED')notes.push('세 시간봉 EMA 방향 일치 (상승·하락 보장 아님).');
 else if(r.ema_alignment==='UNAVAILABLE')notes.push('일부 시간봉 자료가 부족하거나 일치하지 않아 전체 방향을 확인할 수 없어요.');
 else notes.push('EMA 방향이 중립 또는 혼조예요.');
 if(r.price_vs_1h_ema==='OPPOSED')notes.push('최근 실제 가격 움직임과 1시간 EMA 방향이 반대예요.');
 if(r.candidate_conflicts.length)notes.push('현재 기술적 후보와 반대인 근거: '+r.candidate_conflicts.map(t=>name[t]).join(', ')+'.');
 const warning=r.ema_alignment==='OPPOSED'||r.price_vs_1h_ema==='OPPOSED'||r.candidate_conflicts.length;
 const times=ts.map(t=>name[t]+' '+waveTime542(r.frames[t].reference_close_ms,t)+' 마감').join(' · ');
 return header+'<p>'+direction+'</p><p>직전 4시간 실제 가격 <b>'+label[p.direction]+' ('+pct+')</b></p><p style="'+(warning?'color:#ffd28a':'')+'">'+notes.join(' ')+'</p><small>'+times+' (한국시간). EMA20/50은 정확히 260개 확정봉 기준이며, 최근 가격 방향은 과거 움직임이에요. 점수·진입 조건·승률 추정에 반영하지 않아요.</small></div>';
}

function waveValidityFrame553(x,tf){
 const r=x.wave_validity_553||{},f=r.frames?.[tf],s=x.structure_427?.[tf],hour=3600000,step={'4H':4*hour,'1D':24*hour}[tf],off=tf==='1D'?16*hour:0;
 if(!step||x.mode!=='swing'||r.version!=='5.53'||r.status!=='AVAILABLE'||r.symbol!==x.symbol||r.source_exchange!=='bitget'||r.mode!=='swing'||r.as_of_ms!==x.analysis_as_of_ms||!Number.isSafeInteger(r.as_of_ms)||r.used_in_score!==false||r.entry_gate_changed!==false||r.order_authorized!==false||r.performance_validated!==false||!f||f.status!=='AVAILABLE'||f.timeframe!==tf||f.reason!==null||s?.status!=='OK'||s.timeframe!==tf)return null;
 const end=Math.floor((r.as_of_ms-off)/step)*step+off,latest=Math.floor(r.as_of_ms/hour)*hour,n=(latest-end)/hour;
 if(f.reference_close_ms!==end||s.last_closed_time+step!==end||f.child_reference_close_ms!==latest||f.expected_child_bars!==n||f.checked_child_bars!==n||!Array.isArray(f.candidates))return null;
 const candidates=[...(s.wave?.alternatives||[]).map(c=>({kind:'IMPULSE',c})),...(s.pullback_wave_candidates||[]).map(c=>({kind:'PULLBACK',c}))];
 if(candidates.length!==f.candidates.length)return null;
 const pos=p=>Number.isFinite(p)&&p>0;
 for(let i=0;i<candidates.length;i++){
  const {kind,c}=candidates[i],v=f.candidates[i],pull=kind==='PULLBACK',up=c.direction==='UP',origin=c.structural_invalidation,trigger=pull?origin:c.active_leg_invalidation,ext=pull?c.pivot_prices?.at(-1):null,known=pull?c.known_at_ms:c.last_pivot_confirmed_close_ms;
  if(!v||v.kind!==kind||v.wave!==c.wave||v.direction!==c.direction||!['UP','DOWN'].includes(v.direction)||v.known_at_ms!==known||!Number.isSafeInteger(known)||known>end||!pos(trigger)||!pos(origin)||v.trigger_level!==trigger||v.structural_level!==origin||v.wave_end!==ext||(pull&&!pos(ext)))return null;
  const good=(hit,level,extend=false)=>hit===null||(level!==null&&hit&&hit.level===level&&pos(hit.observed_price)&&Number.isSafeInteger(hit.close_ms)&&hit.close_ms>end&&hit.close_ms<=latest&&hit.close_ms%hour===0&&(extend?(up?hit.observed_price>level:hit.observed_price<level):(up?hit.observed_price<=level:hit.observed_price>=level)));
  if(!good(v.first_trigger_touch,trigger)||!good(v.first_structural_touch,origin)||!good(v.first_end_extension,ext,true))return null;
  const state=v.first_trigger_touch?'BROKEN_ORIGIN':v.first_end_extension?'EXTENDED_PAST_END':n?'ACTIVE_HYPOTHESIS':'NO_NEWER_CLOSED_1H';
  if(v.state!==state||v.same_candle_both!==Boolean(v.first_trigger_touch&&v.first_end_extension&&v.first_trigger_touch.close_ms===v.first_end_extension.close_ms))return null;
 }
 return f;
}
function waveValidity553(x,tf){
 if(x.mode!=='swing'||!['4H','1D'].includes(tf))return '';
 const f=waveValidityFrame553(x,tf),name=tf==='4H'?'4시간봉':'일봉',prefix='<div class="section"><b>'+name+' 파동 · 최신 1시간봉 재확인</b>';
 if(!f)return prefix+'<p>자료 확인 불가 · 현재 파동의 유효성을 단정하지 않아요.</p></div>';
 const price=p=>levelPrice533(p)+' USDT',time=t=>waveTime542(t,'1H');
 const rows=f.candidates.map(v=>{
  const pull=v.kind==='PULLBACK',tag=(v.direction==='UP'?'상승':'하락')+' '+v.wave+'파 '+(pull?'눌림목':'진행')+' 후보',hit=v.first_trigger_touch,ext=v.first_end_extension;
  let msg='';
  if(v.state==='BROKEN_ORIGIN')msg='무효화 기준 도달 · '+price(v.trigger_level)+' / 실제 '+price(hit.observed_price)+' ('+time(hit.close_ms)+')';
  else if(v.state==='EXTENDED_PAST_END')msg='기존 눌림목 범위 벗어남 · 파동 끝 '+price(v.wave_end)+' / 실제 '+price(ext.observed_price)+' ('+time(ext.close_ms)+')';
  else if(v.state==='NO_NEWER_CLOSED_1H')msg='상위봉 마감 이후 추가 확정 1시간봉 없음';
  else msg='아직 무효화 기준에 닿지 않음 · 가설 유지(확정 아님)';
  if(!pull&&v.first_structural_touch)msg+=' · 전체 구조 기준도 도달';
  if(hit&&ext)msg+=v.same_candle_both?' · 같은 봉에서 두 기준 모두 도달(순서 미확인)':' · 파동 끝도 돌파';
  return '<p style="'+(['BROKEN_ORIGIN','EXTENDED_PAST_END'].includes(v.state)?'color:#ffd28a':'')+'"><b>'+tag+'</b> · '+msg+'</p>';
 }).join('');
 return prefix+'<p><small>상위봉 마감 이후 1시간 확정봉 '+f.checked_child_bars+'개 · 한국시간 '+time(f.child_reference_close_ms)+'까지</small></p>'+(rows||'<p>현재 2·3·4·5파 후보 없음</p>')+'<small>진행 중인 봉 제외. 무효화 미발생은 방향 예측이나 매수·매도 근거가 아니에요.</small></div>';
}

function waveTimeline542(x){
 const tfs=x.mode==='swing'?['1H','4H','1D']:['5m','15m','30m','1H'],trends=x.timeframe_trends||{};
 const price=p=>levelPrice533(p)+' USDT',time=(p,tf)=>esc(waveTime542(p,tf));
 const cards=tfs.map(tf=>{
  const f=waveFrame542(x,tf),name=emaFrameName539(tf);
  const validity=waveValidity553(x,tf);
  if(!f)return validity+'<p><b>'+name+'</b> · 최신 확정봉과 연결되는 파동 그래프 미확인</p>';
  const last=f.confirmed_points.at(-1),r=f.current_range;
  const head=validity+'<p><b>'+name+' · 최신 확정봉 '+price(f.reference_price)+'</b><br><small>한국시간 '+time(f.reference_close_ms,tf)+' 마감 · 실시간 호가와 다를 수 있어요.</small></p>';
  const history=last?'<p>마지막 확정 '+(last.kind==='H'?'고점':'저점')+': '+price(last.price)+' ('+time(last.close_ms,tf)+') · '+last.bars_since_pivot+'봉 전</p>':'<p>확정 전환점 미확인</p>';
  const rangeText=r?'<p>그 이후 실제 확정봉 최고가 '+price(r.high)+' · 최저가 '+price(r.low)+'</p>':'';
  if(!f.candidates.length)return '<div class="section">'+head+'<p><b>현재 파동 번호 미확정</b> · 추세 '+({UP:'상승',DOWN:'하락'}[trends[tf]]||'혼조·미확인')+'</p>'+waveGraph542(f,null)+history+rangeText+'<small>최근 64개 확정봉 종가(파란선)와 확인된 고점·저점(점선). 억지로 파동 번호를 붙이지 않아요.</small></div>';
  const rows=f.candidates.map(c=>{
   const a=x.structure_427[tf].wave.alternatives.find(a=>a.wave===c.wave&&a.direction===c.direction),up=c.direction==='UP',cross=waveValidityFrame553(x,tf),upper=x.mode==='swing'&&['4H','1D'].includes(tf),cv=cross?.candidates.find(v=>v.kind==='IMPULSE'&&v.wave===c.wave&&v.direction===c.direction),goal=upper&&(!cv||cv.state==='BROKEN_ORIGIN')?null:(a.future_targets||[]).find(t=>Number.isFinite(t.price)&&t.price>0&&(t.price-f.reference_price)*(up?1:-1)>0);
   const labels=c.points.map((p,i)=>'<tr><td>'+(i===0?'시작 후보':i+'파 종료 후보')+'</td><td>'+price(p.price)+'</td><td>'+time(p.close_ms,tf)+'<br><small>확인 '+time(p.confirmed_close_ms,tf)+'</small></td></tr>').join('');
   const extremeText=c.observed_extreme_age_bars<3?'극값 이후 확정봉 3개가 아직 지나지 않았어요.':'현재 마지막 확정 전환점 이후 관측된 극값이며, 새 파동 종료점은 확인되지 않았어요.';
   const pct=c.latest_to_extreme_pct,move=Math.abs(pct)<1e-9?'극값과 현재 종가가 같아요.':'극값 대비 최신 종가 '+(pct>0?'+':'')+pct.toFixed(2)+'% · '+(up?'고가에서 밀림':'저가에서 반등')+'.';
   const legs=(a.flow_validation?.oi_legs||[]).map((leg,i)=>'<li>'+(i+1)+'파 후보 구간 · '+esc(marketFlowText517(leg.market_context_517))+'</li>').join('');
   const conflict=['UP','DOWN'].includes(trends[tf])&&trends[tf]!==c.direction?'<p class="warning">같은 시간봉 추세와 파동 후보 방향이 달라요. 조정인지 추세 전환인지는 미확정이에요.</p>':'';
   return '<div style="margin:12px 0"><p><b>'+(up?'상승':'하락')+' '+c.wave+'파 진행 후보</b> · 종료 미확정</p>'+conflict+waveGraph542(f,c)+'<small>파란 실선: 실제 종가 · 점선: 과거 전환점 연결 · 동그라미: 진행 후보 구간 관측 극값 (종료점 아님)</small><p><b>현재 '+c.wave+'파 후보 구간 관측 '+(up?'최고가':'최저가')+': '+price(c.observed_extreme)+'</b> ('+time(c.observed_extreme_close_ms,tf)+')</p><p>'+esc(move)+' '+esc(extremeText)+'</p><table class="prices"><tr><th>파동 후보</th><th>실제 가격</th><th>봉 마감·확인 시각</th></tr>'+labels+'<tr><td><b>진행 중 · 최신 종가</b></td><td><b>'+price(f.reference_price)+'</b></td><td>'+time(f.reference_close_ms,tf)+'</td></tr></table><p>현재 파동 해석 재검토 가격: '+price(c.active_leg_invalidation)+' · 전체 구조 무효화 '+price(c.structural_invalidation)+'</p><p>조건부 피보나치 참고 목표: '+(goal?price(goal.price):upper&&(!cv||cv.state==='BROKEN_ORIGIN')?'상위봉 파동 재확인 필요':'미확인')+' (그래프의 실제 가격과 별도)</p>'+(legs?'<details><summary>과거 완료 후보 구간의 가격·OI·거래량</summary><ul>'+legs+'</ul></details>':'')+'</div>';
  }).join('');
  return '<div class="section">'+head+rows+(f.candidates.length>1?'<p>여러 해석이 가능해요. 단일 파동 번호로 확정하지 않아요.</p>':'')+'</div>';
 }).join('');
 return '<section class="section"><h3>엘리엇 파동 · 최신 확정봉 기준</h3>'+cards+'<small>파동 번호는 확정 전환점에 대한 가설이에요. 과거 후보 가격을 현재 종가로 바꾸지 않고 최신 움직임을 별도 표시해요. 확정봉 기준이며 점수·진입 조건은 변경하지 않아요.</small></section>';
}

function renderResearch(item){
  const structures=item.structure_427||{};
  const frames=(item.research_timeframes_47||Object.keys(structures)).map(tf=>{
    const frame=structures[tf]||{};
    const waves=waveLines(frame);
    const shapes=(frame.historical_wave_shapes||[]).map(historicalShapeText).filter(Boolean);
    const lines=waves.length?waves:['현재 파동 미확정'];
    for(const shape of shapes)lines.push('과거 형태 후보: '+shape+' · 내부 파동 미검증');
    return '<div><strong>'+esc(tf)+'</strong><ul>'+lines.map(line=>'<li>'+esc(line)+'</li>').join('')+'</ul></div>';
  });
  const path=item.reversal_path_514||{};
  const labels={DOWN:'지지',UP:'저항'};
  const zones=(path.paths||[]).flatMap(({direction,zones})=>(zones||[]).map(zone=>{
    const summary=labels[direction]+' '+fmt(zone.low,8)+'~'+fmt(zone.high,8)
      +' · 반전 근거 '+fmt(zone.strength_score_100 ?? zone.expected_score*100/60,0)+'/100점'
      +' · 이탈 기준 '+fmt(zone.invalidation,8)
      +' · 반전 참고 목표 '+fmt(zone.near_reversal_target,8);
    const details=zoneScoreText(zone).map(line=>'<p class="sub muted zone-score">'+esc(line)+'</p>');
    return '<li>'+esc(summary)+details.join('')+'</li>';
  }));
  return `<section class="panel research"><h2>${esc(item.symbol)} · 파동과 반전 구간</h2>
    ${marketBalance544(item)}
    <details open><summary>엘리엇 파동 · 최신 확정봉 그래프</summary>${waveTimeline542(item)}</details>
    ${technicalAlignment543(item)}
    <details><summary>시간별 파동 가설·과거 형태 참고</summary>
    <p class="sub muted">확정봉에서 가능한 파동 해석을 보여줘요.</p>${frames.join('')||'<p>파동 자료 없음</p>'}</details>
    <details><summary>지지·저항과 반전 근거</summary><p class="sub muted">반전 근거 점수는 100점 기준 기술적 강도예요. 구간 도달 후 반전 확인은 별도예요.</p>
    ${zones.length?'<ul>'+zones.join('')+'</ul>':'<p>반전 구간 자료 없음</p>'}</details></section>`;
}
function nearbyEvidence(z){
  const labels={structure_frames:'확정 구조',ema_frames:'EMA',fibonacci_frames:'피보나치',volume_reaction_frames:'과거 거래량 반응',wave_target_frames:'파동 가설 목표'};
  return Object.entries(labels).filter(([k])=>Array.isArray(z.evidence?.[k])&&z.evidence[k].length).map(([k,label])=>label+' '+z.evidence[k].join('·')).join(' / ')||'추가 중첩 근거 미확인';
}
function nearbyDivergence(z){
  const d=z.divergence_reference||{};
  const sources=rows=>[...new Set((rows||[]).map(v=>v.timeframe+' '+v.indicator))].join(' / ');
  if(d.status==='CONFLICT')return '반전 단서 충돌: '+sources(d.matches)+' · 반대 '+sources(d.conflicts)+' (점수 미반영)';
  if(d.status==='MATCH')return '일반 다이버전스 참고: '+sources(d.matches)+' (반전 미확정)';
  return '구간 내 일반 다이버전스 근거 미확인';
}
function nearbyLevels(item){
  const paths=item.reversal_path_514?.nearby_paths||[];
  if(item.mode!=='swing')return '';
  const digits=item.analysis_reference_price>=1000?1:4;
  return '<section class="panel research"><h2>'+esc(item.symbol)+' · 가까운 1시간봉 대응 구간</h2><p class="sub muted">확정봉의 과거 가격 움직임 기준 · 기술적 근거 100점 기준 · 롱·숏 점수에는 미반영</p>'+['UP','DOWN'].map(side=>{
    const zones=paths.find(p=>p.direction===side)?.zones||[];
    return '<h3>'+(side==='UP'?'가까운 저항':'가까운 지지')+'</h3>'+(zones.length?zones.map((z,i)=>'<p class="metric">'+(i+1)+'차 · '+fmt(z.low,digits)+' ~ '+fmt(z.high,digits)+' · <strong>'+(Number.isFinite(z.strength_score_100)?fmt(z.strength_score_100,0)+'/100점':'미평가')+'</strong>'+levelTag533(item,side,z,'nearby_paths')+'<br><span class="sub muted">확정봉 이탈 시 재검토 '+fmt(z.invalidation,digits)+'</span><br><span class="sub">'+esc(nearbyEvidence(z))+'</span><br><span class="sub">'+esc(nearbyDivergence(z))+'</span></p>').join(''):'<p class="muted">확인된 구간 부족</p>');
  }).join('')+'</section>';
}
function topTargets(item){
  const bias=Number(item.long_score)>Number(item.short_score)?'UP':Number(item.short_score)>Number(item.long_score)?'DOWN':null;
  const paths=[...(item.reversal_path_514?.paths||[])].sort((a,b)=>Number(b.direction===bias)-Number(a.direction===bias));
  const obv=item.reversal_path_514?.obv_divergence_reference||[];
  const obvText=obv.map(d=>esc(d.timeframe)+' · '+(d.side==='DOWN'?'상승':'하락')+' '+(d.type==='HIDDEN'?'추세 지속 단서':'반전 단서')+' · '+fmt(d.price,8)).join(' / ');
  const groups=paths.map(({direction,zones})=>{
    const label=(direction===bias?'우선 관찰 · ':'보조 대응 · ')+(direction==='DOWN'?'지지 구간 및 반등 목표':'저항 구간 및 하락 목표');
    return '<h3>'+label+'</h3>'+(!(zones||[]).length?'<p>확정 구간 근거 부족</p>':'')+(zones||[]).map((z,i)=>{
      const score=Number.isFinite(z.expected_score)?(z.strength_score_100 ?? Math.round(z.expected_score*100/60))+'/100점':'미평가';
      const targets=(z.target_ladder||[]).map(t=>'<div class="metric"><strong>'+esc(t.rank)+'차 목표 '+fmt(t.price,8)+'</strong><div class="sub">도달 참고 강도 '+fmt(t.strength_score,0)+'/100점</div><div class="sub">'+esc((t.source_frames||[]).join(' · ')||'확정 피벗')+' 고점·저점 근거</div>'+((t.target_evidence?.wave_frames||[]).length?'<div class="sub">파동 목표 중첩: '+esc(t.target_evidence.wave_frames.join(' · '))+'</div>':'')+((t.target_evidence?.fibonacci_frames||[]).length?'<div class="sub">피보나치 중첩: '+esc(t.target_evidence.fibonacci_frames.join(' · '))+'</div>':'')+'</div>').join('');
      return '<div class="metric" style="margin:8px 0"><strong>'+(i+1)+'차 '+(direction==='DOWN'?'지지':'저항')+' '+fmt(z.low,8)+'~'+fmt(z.high,8)+'</strong>'+levelTag533(item,direction,z)+'<p>예상 반전 근거 '+score+'</p><div class="grid">'+(targets||'목표 근거 부족')+'</div><p class="sub">이탈 기준 '+fmt(z.invalidation,8)+'</p></div>';
    }).join('');
  }).join('');
  return '<section class="panel research"><h2>'+esc(item.symbol)+' · 주요 목표가와 반전 강도</h2><p class="sub muted">100점 기준 기술적 강도 · 목표 점수는 평소 가격 변동폭과 목표까지의 거리를 이용한 참고값이며 실제 확률이 아닙니다.</p>'+'<p class="sub">가격과 거래량 흐름이 엇갈리는 단서(OBV, 점수 미반영): '+(obvText||'확정 근거 없음')+'</p>'+(groups||'반전 구간 자료 없음')+'</section>';
}
function chaseAlert522(a){
 const v=a?.price_location_522||{}, status=v.status;
 const pct=Number.isFinite(v.position_pct)?v.position_pct.toFixed(1)+'%':'미확인';
 const where=(v.timeframe||'')+'봉 · 최근 '+Number(v.lookback_used||0)+'개 관찰 범위 위치 '+pct;
 if(status==='CHASE_LONG'||status==='CHASE_SHORT'){
   const isLong=status==='CHASE_LONG';
   const label=isLong?'추격 롱 주의':'추격 숏 주의';
   const why=isLong?'최근 가격 범위의 높은 쪽(상단 20%)에 있어요. 이미 오른 가격을 따라가는 상황일 수 있어요.':'최근 가격 범위의 낮은 쪽(하단 20%)에 있어요. 이미 내린 가격을 따라가는 상황일 수 있어요.';
   return '<div class="position-alert"><b>⚠ '+label+'</b><p>'+esc(why)+' '+esc(where)+'</p><small>기술적 우세 방향 기준 · 점수·진입 판단과 별도인 위치 경고</small></div>';
 }
 if(status==='RANGE_OUTSIDE')return '<div class="position-alert"><b>⚠ 범위 이탈 · 돌파 확인 필요</b><p>'+esc(where)+' · 돌파 지속 여부 미확정</p></div>';
 if(status==='NO_EDGE_WARNING')return '';
 if(status==='DIRECTION_UNKNOWN')return '<p class="muted">방향 미확정 · 추격 주의 판정 보류</p>';
 return '<p class="muted">가격 위치 판단 보류 · 검증된 범위 자료 부족</p>';
}
function watch523(x){
 const w=x.pullback_watch_523||{};
 return w.status==='PULLBACK_WATCH'||w.status==='PULLBACK_REBOUND';
}
function pullback523(x){
 const w=x.pullback_watch_523||{};
 if(!watch523(x))return x.technical_side==='LONG'&&Number(x.technical_score)>=80&&w.reason?'<p class="muted">눌림목 관찰 보류 · '+esc(w.reason)+'</p>':'';
 const p=v=>Number.isFinite(v)?v.toLocaleString('en-US',{maximumSignificantDigits:9}):'미확인';
 const confirmed=w.status==='PULLBACK_REBOUND';
 const title=confirmed?'눌림목 반등 확인 · 관찰 후보':'눌림목 형성 · 반등 대기';
 const frames=(w.upper_frames||[]).join('·');
 return '<div class="position-alert" style="background:#123e3a;border-color:#31736b;color:#bbf7df"><b>'+title+'</b><p>'+esc(frames)+' 상승 · '+esc(w.timeframe)+' '+esc(w.support_basis)+' 관찰대 '+p(w.zone_low)+' ~ '+p(w.zone_high)+'</p>'
 +'<p>'+(confirmed?'최근 확정봉이 반등 기준을 상향 마감':'확정봉 종가 '+p(w.rebound_reference)+' 상향 확인 필요')+' · 관찰대 하단 '+p(w.invalidation_reference)+' 아래 마감 시 관찰 종료</p>'
 +'<p>이전 고점 참고 '+p(w.previous_high)+' · 종가 '+p(w.reference_price)+'</p><small>실험적 관찰 후보 · 수익성 미검증 · 기존 진입 판단과 별도</small></div>';
}
function combined524(x){
 const c=x.combined_score_524||{};
 if(c.version!=='5.24'||!Number.isInteger(c.score)||c.score<0||c.score>100)return null;
 if(c.score>=90){
   if(c.review_eligible!==true||c.status!=='REVIEW_ONLY'||x.summary_audit_521?.status!=='REVIEW_ONLY'||x.decision_427?.state!=='READY_REVIEW'||x.integrated_audit_439?.status!=='REVIEW_ONLY')return null;
 }else if(c.review_eligible!==false||c.status==='REVIEW_ONLY')return null;
 return c;
}
function ready524(x){
 const c=combined524(x);
 return !!c&&c.review_eligible===true&&c.status==='REVIEW_ONLY'&&c.score>=90&&x.summary_audit_521?.status==='REVIEW_ONLY'&&x.decision_427?.state==='READY_REVIEW'&&x.integrated_audit_439?.status==='REVIEW_ONLY';
}
function combinedPanel524(x){
 const c=combined524(x), raw=x.combined_score_524||{}, ready=ready524(x);
 if(!c)return '<p class="warning"><b>'+(raw.status==='NEUTRAL'?'방향 중립 · 관찰':'종합점수 미확인 · 진입 대기')+'</b></p><p>'+esc((raw.reasons||[])[0]||'통합 근거 검증 필요')+'</p>';
 const label=ready?'진입 검토 가능 · 수동 확인':c.review_eligible?'진입 대기 · 검토 상태 불일치':c.label_ko;
 const bars=(c.components||[]).map(v=>'<div style="margin:8px 0"><div style="display:flex;justify-content:space-between;gap:8px"><b>'+esc(v.label_ko)+'</b><b>'+esc(v.points)+' / '+esc(v.max)+'</b></div><div style="height:5px;background:#40536a;border-radius:5px"><div style="height:5px;border-radius:5px;background:'+(v.points===v.max?'#31c8a0':'#d8a44d')+';width:'+Math.max(0,Math.min(100,Number(v.points)/Number(v.max)*100))+'%"></div></div><small>'+esc(v.detail_ko||'')+'</small></div>').join('');
 const cap=c.gate_adjustment<0?'<p class="warning">기존 검증 미통과 · '+esc(c.raw_score)+'점에서 '+esc(c.score)+'점으로 제한</p>':'';
 return '<p class="'+(ready?'':'warning')+'"><b style="font-size:1.45em">종합점수 '+esc(c.score)+'점 / 100</b></p><p class="'+(ready?'':'warning')+'"><b>'+esc(label)+'</b></p>'+bars+cap+'<p class="muted">기술적 방향·추세·시점·위험을 합친 조건 충족 점수 (승률 아님). 90점 이상은 기존 검토 조건을 통과한 경우만 표시.</p>';
}

function opportunity525(x){
 const o=x.opportunity_525||{};
 if(o.version!=='5.25'||!Number.isInteger(o.score)||o.score<0||o.score>100||o.review_eligible!==ready524(x)||o.order_authorized!==false)return null;
 if((o.score>=90&&!ready524(x))||(o.watch_candidate===true&&ready524(x)))return null;
 return o;
}
function priority525(x){const o=opportunity525(x);return !!o&&(o.watch_candidate===true||o.review_eligible===true);}

function candidateContext526(x){
 const c=x.candidate_context_526||{};
 if(c.version!=='5.26'||c.status!=='AVAILABLE'||c.score_changed!==false||c.entry_gate_changed!==false||c.order_authorized!==false)return null;
 return c;
}
function room526(x){
 const c=candidateContext526(x);
 if(!c)return '';
 if(c.room_status==='UNAVAILABLE')return '<p class="muted">가까운 지지·저항까지 가격 여유 미확인</p>';
 const good=c.room_status==='ROOM_AT_LEAST_1R';
 const v=[c.room_pct,c.cost_pct,c.net_room_pct,c.net_rr_reference,c.level];
 if(!v.every(Number.isFinite))return '<p class="muted">가격 여유 계산 확인 필요</p>';
 const pct=v=>v.toFixed(3)+'%';
 const n=v=>v.toLocaleString('en-US',{maximumSignificantDigits:9});
 const label=x.technical_side==='LONG'?'저항':'지지';
 return '<div class="'+(good?'':'warning')+'"><p><b>'+esc(c.room_label_ko)+'</b></p><p>가까운 '+label+' '+n(c.level)+' ('+esc(c.level_frame)+') · 가격 폭 '+pct(c.room_pct)+' / 비용 가정 '+pct(c.cost_pct)+' · 비용 반영 '+n(c.net_rr_reference)+'R</p></div>'
 +'<p><b>다음 확인:</b> '+esc(c.next_check_ko)+'</p><small>가까운 관측 가격대 기준 · 주문이나 목표가 아님</small>';
}
function oi526(x){
 const c=candidateContext526(x);
 if(!c||c.oi_status!=='AVAILABLE')return '';
 return '<p><b>1시간 수급 해석:</b> '+esc(c.oi_label_ko)+'</p>';
}

function opportunityPanel525(x){
 const o=opportunity525(x),ready=ready524(x);
 if(!x.opportunity_525)return combinedPanel524(x);
 if(!o)return '<p class="warning"><b>후보 점수 미확인 · 기존 진입 준비도 참조</b></p>'+combinedPanel524(x);
 const n=v=>Number.isFinite(v)?v.toLocaleString('en-US',{maximumSignificantDigits:9}):'미확인';
 const pct=v=>Number.isFinite(v)?(v>0?'+':'')+v.toFixed(3)+'%':'미확인';
 const oi=o.oi||{},rows=(oi.windows||[]).filter(w=>Number.isFinite(w.price_change_pct)&&Number.isFinite(w.oi_change_pct));
 const flow=rows.length&&['AVAILABLE','PARTIAL'].includes(oi.status)?'<p><b>미결제약정 · Bitget'+(oi.status==='PARTIAL'?' (일부 구간)':'')+'</b> '+rows.map(w=>esc(w.window)+' 가격 '+pct(w.price_change_pct)+' / OI '+pct(w.oi_change_pct)).join(' · ')+'</p><small>같은 확정 구간 변화 · 매수·매도 방향을 단정하지 않음 · 점수 가산 없음</small>':'<p class="muted">미결제약정 · 같은 구간 가격/OI 비교 미확인</p>';
 const room=o.structure_room||{};
 const rr=room.status==='AVAILABLE'?'<p class="'+(room.net_rr_reference<1?'warning':'')+'"><b>'+esc(room.label_ko)+' '+n(room.near_level)+'</b> ('+esc(room.near_level_frame)+') · 비용 반영 참고 손익비 '+n(room.net_rr_reference)+'R'+(room.net_rr_reference<1?' · 여유 부족':'')+'</p><small>가까운 관측 가격대 기준 · 주문·목표가 아님</small>':'<p class="muted">가까운 지지·저항 손익 여유 미확인</p>';
 const bars=(o.components||[]).map(v=>'<p>'+esc(v.label_ko)+' '+n(v.points)+' / '+n(v.max)+' · '+esc(v.detail_ko||'')+'</p>').join('');
 const cap=o.gate_adjustment<0?'<p class="muted">기존 진입 검증 미통과로 89점 상한 적용</p>':'';
 return '<p><b style="font-size:1.45em">종합 후보점수 '+n(o.score)+'점 / 100</b></p><p class="'+(priority525(x)?'':'warning')+'"><b>'+esc(o.label_ko)+'</b> · '+(ready?'기존 진입 조건 통과':'직접 판단용 · 진입 검증 미통과')+'</p>'+(room526(x)||room)+flow+oi526(x)
 +'<p class="muted">진입 준비도 '+n(o.entry_readiness_score)+'점 / 100 · 후보점수는 관찰 순위이며 즉시 진입 우위·승률은 검증되지 않았습니다.</p>'
 +'<details><summary>후보점수 구성 및 기존 진입 준비도</summary>'+bars+cap+combinedPanel524(x)+'</details>';
}



function plainOI527(raw,side){
 const oi=raw?.oi||{};
 const pct=v=>Number.isFinite(v)?(v>0?'+':'')+(Math.abs(v)>0&&Math.abs(v)<.001?v.toFixed(5):v.toFixed(3))+'%':'미확인';
 const w=oi.source_exchange==='bitget'&&['AVAILABLE','PARTIAL'].includes(oi.status)&&oi.used_in_opportunity_score===false&&Array.isArray(oi.windows)?oi.windows.find(w=>w&&w.window==='1h'&&Number.isFinite(w.price_change_pct)&&Number.isFinite(w.oi_change_pct)&&Number.isInteger(w.start_ms)&&Number.isInteger(w.end_ms)&&w.end_ms-w.start_ms===3600000&&w.end_ms===oi.anchor_ms):null;
 if(!w)return '<p><b>미결제약정(OI):</b> 마감된 1시간 가격과 계약 규모를 함께 비교할 자료가 부족해요. 다른 구간은 세부 수치에서 확인할 수 있어요.</p>';
 const p=w.price_change_pct,z=w.oi_change_pct;
 const price=p>0?'올랐고':p<0?'내렸고':'변화 없고';
 const size=z>0?'늘었어요':z<0?'줄었어요':'변화 없어요';
 const relation=!['LONG','SHORT'].includes(side)?'':p===0?' 가격은 보합이에요.':p*(side==='LONG'?1:-1)>0?' 가격은 분석 방향과 같은 움직임이었어요.':' 가격은 분석 방향과 반대로 움직였어요.';
 return '<p><b>미결제약정(OI) · 마감된 1시간:</b> 가격은 '+price+' ('+pct(p)+'), 아직 정리되지 않은 계약 규모는 '+size+' ('+pct(z)+').'+relation+' 계약 규모만으로 매수·매도 힘을 판단할 수는 없어요.</p>';
}


function priceStory528(x){
 const c=x.price_story_528||{},cur=c.current||{};
 if(c.version!=='5.28'||c.status!=='AVAILABLE'||c.used_in_score!==false||c.entry_gate_changed!==false||c.order_authorized!==false||!Number.isFinite(cur.reference_price)||cur.reference_price!==x.analysis_reference_price)return null;
 return c;
}
function next528(x){
 const c=priceStory528(x);if(!c)return '';
 const cur=c.current,ref=cur.reference_price;
 const frames={'15m':'15분','30m':'30분','1H':'1시간','4H':'4시간','1D':'일봉'};
 const n=v=>v.toLocaleString('en-US',{maximumSignificantDigits:9});
 const distance=v=>{const pct=Math.abs(v/ref-1)*100;return pct<0.01?'0.01% 미만':pct.toFixed(2)+'%'};
 const tf=frames[cur.reference_frame];
 const stamp=Number.isFinite(cur.reference_close_ms)&&cur.reference_close_ms>0&&cur.reference_close_ms<=x.analysis_as_of_ms?
 new Intl.DateTimeFormat('ko-KR',{timeZone:'Asia/Seoul',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(cur.reference_close_ms):null;
 const reference=stamp&&tf?'확정봉 기준 '+n(ref)+' USDT · '+stamp+' ('+tf+'봉 마감, 한국시간)':'확정봉 기준 '+n(ref)+' USDT · 마감 시각 미확인';
 const up=cur.resistance,down=cur.support;
 const good=(v,sign)=>v&&Number.isFinite(v.price)&&v.price>0&&(v.price-ref)*sign>0&&frames[v.frame];
 if(!good(up,1)&&!good(down,-1))return '';
 const upper=good(up,1)?n(up.price)+' USDT ('+frames[up.frame]+', 기준가보다 '+distance(up.price)+' 위) 부근에서 상승이 막히는지, 그 가격 위로 마감하는지 확인.':'위쪽 저항 미확인.';
 const lower=good(down,-1)?n(down.price)+' USDT ('+frames[down.frame]+', 기준가보다 '+distance(down.price)+' 아래) 부근에서 반등하는지, 그 가격 아래로 마감하는지 확인.':'아래쪽 지지 미확인.';
 return '<div class="price-story-528"><p><b>가격 기준:</b> '+esc(reference)+'</p><p><b>다음 확인 · 가격이 오른다면:</b> '+esc(upper)+'</p><p><b>가격이 내린다면:</b> '+esc(lower)+'</p><small>거리는 확정봉 기준이에요. 실시간 가격과 청산가는 거래소에서 별도로 확인하세요. 지지·저항은 진입가나 목표가가 아니에요.</small></div>';
}
function prior528(x){
 const c=priceStory528(x),b=c?.prior_breakout, f=b?.followup;
 if(!b||!f||b.historical_band_not_current_level!==true||!['UP','DOWN'].includes(b.direction)||![b.lower,b.upper,b.event_close_ms].every(Number.isFinite)||b.lower<=0||b.lower>=b.upper)return '';
 const n=v=>v.toLocaleString('en-US',{maximumSignificantDigits:8});
 const up=b.direction==='UP',toward=up?'위':'아래',opposite=up?'아래':'위';
 const frames={'15m':'15분','1H':'1시간'};
 if(!frames[b.frame])return '';
 const time=new Intl.DateTimeFormat('ko-KR',{timeZone:'Asia/Seoul',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(b.event_close_ms);
 const labels={ALL_HELD:'그 뒤 '+f.bars+'개 봉 모두 '+toward+'에서 마감했어요.',
   OUTSIDE_AGAIN:'중간에 되돌아온 뒤 '+f.bars+'번째 봉은 다시 '+toward+'에서 마감했어요.',
   INSIDE_AGAIN:'그 뒤 '+f.bars+'번째 봉은 이전 가격대 안으로 돌아와 마감했어요.',
   OPPOSITE_CLOSE:'그 뒤 '+f.bars+'번째 봉은 반대쪽('+opposite+')으로 돌아가 마감했어요.',
   PENDING:'그 뒤 마감된 봉은 아직 없어요.',UNAVAILABLE:'그 뒤 움직임은 검증할 자료가 부족해요.'};
 if(!(f.status in labels)||(!['PENDING','UNAVAILABLE'].includes(f.status)&&![1,3,6].includes(f.bars)))return '';
 return '<p class="prior-story-528"><b>이전 가격대 '+(up?'돌파':'이탈')+' 이후:</b> '+esc(time)+' ('+frames[b.frame]+'봉), '+n(b.lower)+' ~ '+n(b.upper)+' USDT '+toward+'에서 마감. '+esc(labels[f.status])+' 이건 과거 가격대의 움직임이며 현재 지지·저항과는 별개예요.</p>';
}

function reaction529(x){
 const r=x.price_reaction_529||{},e=r.event||{},c=priceStory528(x);
 if(!c||r.version!=='5.29'||r.status!=='AVAILABLE'||r.used_in_score!==false||r.entry_gate_changed!==false||r.order_authorized!==false||e.historical_band_not_current_level!==true||!['SUPPORT','RESISTANCE'].includes(e.side)||!['SUPPORT_REACTION_CLOSE','RESISTANCE_REACTION_CLOSE','INSIDE_CLOSE'].includes(e.state)||![e.lower,e.upper,e.event_close_ms,e.latest_close_ms,e.latest_close,e.later_closed_bars].every(Number.isFinite)||e.lower<=0||e.upper<=e.lower||e.latest_close!==c.current.reference_price||e.latest_close_ms!==c.current.reference_close_ms||e.event_close_ms>e.latest_close_ms||e.later_closed_bars<0||e.later_closed_bars>11||!['ABOVE','INSIDE','BELOW'].includes(e.latest_position))return '';
 const f={'15m':'15분','1H':'1시간'}[e.frame];if(!f||e.frame!==c.current.reference_frame)return '';
 const n=v=>v.toLocaleString('en-US',{maximumSignificantDigits:8}),time=new Intl.DateTimeFormat('ko-KR',{timeZone:'Asia/Seoul',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(e.event_close_ms);
 const label=e.state==='SUPPORT_REACTION_CLOSE'?'지지 가격대에 닿은 뒤 위에서 마감했어요.':e.state==='RESISTANCE_REACTION_CLOSE'?'저항 가격대에 닿은 뒤 아래에서 마감했어요.':(e.side==='SUPPORT'?'지지':'저항')+' 가격대 안에서 마감했어요. 방향은 아직 확실하지 않아요.';
 const now=e.later_closed_bars===0?'아직 다음 봉 마감 전이에요.':'이후 '+e.later_closed_bars+'개 봉이 마감됐고, 최신 확정봉은 그 가격대 '+({'ABOVE':'위','INSIDE':'안','BELOW':'아래'}[e.latest_position])+'에 있어요.';
 return '<p class="recent-reaction-529"><b>최근 지지·저항 반응:</b> '+esc(time+' ('+f+'봉), '+n(e.lower)+' ~ '+n(e.upper)+' USDT. '+label+' '+now)+' 과거 가격대이며 현재 지지·저항과는 별개예요.</p>';
}

function rebound532(x){
 const r=x.rebound_532||{},v=r.episode||{},c=priceStory528(x);
 if(!c||r.version!=='5.32'||r.status!=='AVAILABLE'||r.source_exchange!=='bitget'||r.used_in_score!==false||r.entry_gate_changed!==false||r.order_authorized!==false||v.historical_band_not_current_level!==true)return '';
 const steps={'15m':900000,'1H':3600000},step=steps[v.frame],f={'15m':'15분','1H':'1시간'}[v.frame];
 const texts={
  BELOW_SUPPORT:'기존 지지 아래에 있어요. 아직 후속 종가 반등은 확인되지 않았어요.',
  BOUNCE_BELOW_SUPPORT:'저점 이후 반등했지만 깨진 지지를 아직 회복하지 못했어요.',
  RECOVERY_IN_BAND:'깨진 지지 구간 안으로 돌아왔어요. 상단 위 마감이 다음 확인 기준이에요.',
  RECLAIMED:'기존 지지 상단을 다시 넘었어요. 다음 눌림에서 지켜지는지 확인해요.',
  RETEST_PENDING:'회복한 가격대를 다시 시험 중이에요. 아직 지지가 확인되지 않았어요.',
  RETEST_HELD:'회복 후 후속 봉에서도 가격대에 닿고 상단 위에서 마감했어요.',
  RECLAIM_FAILED:'한 차례 상단 위로 회복했지만 다시 하단 아래에서 마감했어요. 회복 재확인이 필요해요.',
  SUPPORT_BOUNCE:'지지 구간에서 반등했어요. 아직 별도 재접촉에서 지지가 확인되지는 않았어요.',
  SUPPORT_TESTING:'지지 구간 안에서 마감했어요. 방향을 더 확인해요.',
  SUPPORT_RETEST_HELD:'처음 반등 후 후속 봉도 가격대에 닿고 상단 위로 마감했어요.'
 };
 if(!step||!texts[v.stage]||v.frame!==c.current.reference_frame||![v.lower,v.upper,v.event_close_ms,v.reference_close_ms,v.reference_price,v.observed_low,v.observed_low_close_ms,v.low_candle_close,v.from_low_pct].every(Number.isFinite)||v.lower<=0||v.upper<=v.lower||v.observed_low<=0||v.observed_low>v.reference_price||v.low_candle_close<v.observed_low||v.reference_price!==c.current.reference_price||v.reference_close_ms!==c.current.reference_close_ms||v.observed_low_close_ms<v.event_close_ms||v.observed_low_close_ms>v.reference_close_ms||!Number.isInteger(v.later_closed_bars)||v.later_closed_bars<0||v.later_closed_bars>11||v.reference_close_ms-v.event_close_ms!==v.later_closed_bars*step||(v.observed_low_close_ms-v.event_close_ms)%step)return '';
 const n=z=>z.toLocaleString('en-US',{maximumSignificantDigits:9}),pct=z=>(z>0?'+':'')+z.toFixed(2)+'%';
 function flow(a,start,end,basis){
  if(!a||a.used_in_score!==false||a.source_exchange!=='bitget'||a.basis!==basis||a.start_ms!==start||a.end_ms!==end||end<=start||a.price_frame!==v.frame||!Number.isFinite(a.price_change_pct)||!['PRICE_VOLUME_AVAILABLE','ALIGNED_CONTEXT_AVAILABLE'].includes(a.status))return '';
  const oi=a.status==='ALIGNED_CONTEXT_AVAILABLE'&&Number.isFinite(a.oi_change_pct)&&a.oi_value_kind==='LAST_OBSERVATION_WITHIN_BUCKET'?pct(a.oi_change_pct):'동일 구간 미확인';
  const volume=Number.isFinite(a.volume_ratio)&&a.volume_ratio>=0?' · 거래량 '+a.volume_ratio.toFixed(2)+'배':' · 거래량 비교 미확인';
  return '가격 '+pct(a.price_change_pct)+' · OI '+oi+volume;
 }
 const before=flow(r.before_flow,v.event_close_ms-step,v.observed_low_close_ms,'EVENT_OPEN_TO_LOW_CANDLE_CLOSE');
 const after=flow(r.flow,v.observed_low_close_ms,v.reference_close_ms,'LOW_CANDLE_CLOSE_TO_LATEST_CLOSE');
 return '<div class="price-story-528"><p><b>반등 분석 · '+f+'봉:</b> '+esc(texts[v.stage])+'</p><p>이전 지지 구간 '+n(v.lower)+' ~ '+n(v.upper)+' USDT · 관측 저점 '+n(v.observed_low)+' · 저점 대비 '+pct(v.from_low_pct)+'</p>'+
  (before?'<p><b>이탈~저점 포함 봉:</b> '+esc(before)+'</p>':'')+
  '<p><b>저점 봉 마감 이후:</b> '+esc(after||(v.observed_low_close_ms===v.reference_close_ms?'아직 다음 확정봉이 없어요.':'동일 구간 비교 자료가 부족해요.'))+'</p><small>거래량은 구간 전 20봉 평균 대비. OI는 열린 계약 규모이며 롱·숏 주체를 단정할 수 없어요. 과거 지지 구간의 반응 관측이며 전체 추세 전환이나 진입 신호가 아니에요.</small></div>';
}

function reboundAlignment535(x){
 const a=x.rebound_alignment_535||{},v=a.episode||{},r=x.rebound_532||{},p=r.episode||{},d=a.divergence||{},f=a.flow,step={'15m':900000,'1H':3600000}[p.frame];
 const missing='<div class="price-story-528"><p><b>반등 근거 함께 보기:</b> 같은 구간의 근거를 확인하지 못했어요.</p></div>';
 if(!step||a.version!=='5.35'||a.status!=='AVAILABLE'||a.source_exchange!=='bitget'||a.used_in_score!==false||a.entry_gate_changed!==false||a.order_authorized!==false||a.is_probability!==false||!['stage','frame','lower','upper','reference_close_ms','reference_price','observed_low_close_ms','observed_low','event_close_ms'].every(k=>v[k]===p[k]))return missing;
 const wait=p.reference_close_ms===p.observed_low_close_ms;
 const prior=r.flow||{};
 const same=!!f&&f.source_exchange==='bitget'&&f.used_in_score===false&&['PRICE_VOLUME_AVAILABLE','ALIGNED_CONTEXT_AVAILABLE'].includes(f.status)&&f.price_frame===p.frame&&f.start_ms===p.observed_low_close_ms&&f.end_ms===p.reference_close_ms&&f.end_ms>f.start_ms&&f.start_close===p.low_candle_close&&f.end_close===p.reference_price&&['start_ms','end_ms','price_change_pct','oi_change_pct','volume_ratio','status'].every(k=>f[k]===prior[k]);
 const dir=same&&Number.isFinite(f.price_change_pct)?(f.price_change_pct>0?'UP':f.price_change_pct<0?'DOWN':'FLAT'):'UNKNOWN';
 const vol=same&&Number.isFinite(f.volume_ratio)&&f.volume_ratio>=0&&['ABOVE','BELOW','EQUAL'].includes(f.volume_context)?f.volume_context:'UNKNOWN';
 const oi=same&&f.status==='ALIGNED_CONTEXT_AVAILABLE'&&f.oi_value_kind==='LAST_OBSERVATION_WITHIN_BUCKET'&&Number.isFinite(f.oi_change_pct)?(f.oi_change_pct>0?'UP':f.oi_change_pct<0?'DOWN':'FLAT'):'UNKNOWN';
 const indicatorList=l=>Array.isArray(l)&&l.length<=2&&l.every(k=>['RSI','MACD'].includes(k));
 let ds='UNKNOWN';
 if(d.used_in_score===false&&d.observed_low_open_ms===p.observed_low_close_ms-step&&indicatorList(d.indicators)&&indicatorList(d.opposing_indicators)){
  const known=p.observed_low_close_ms+3*step;
  if(['MATCHED_BULLISH','CONFLICT'].includes(d.status)&&d.indicators.length>0&&d.observable_close_ms===known&&known<=p.reference_close_ms&&((d.status==='CONFLICT')===(d.opposing_indicators.length>0)))ds=d.status;
  else if(d.indicators.length===0&&d.observable_close_ms===null){
   if(d.status==='PIVOT_PENDING'&&known>p.reference_close_ms)ds=d.status;
   else if(known<=p.reference_close_ms&&((d.status==='NO_MATCHED_BULLISH'&&d.opposing_indicators.length===0)||(d.status==='OPPOSING_ONLY'&&d.opposing_indicators.length>0)))ds=d.status;
  }
 }
 const dt={MATCHED_BULLISH:'이번 저점에서 상승 단서 확인',CONFLICT:'상승·하락 단서가 서로 충돌',OPPOSING_ONLY:'하락 단서만 확인',PIVOT_PENDING:'저점 이후 확정봉 3개가 아직 안 지났어요',NO_MATCHED_BULLISH:'이번 저점의 상승 단서 미확인',UNKNOWN:'확인 자료 부족'}[ds];
 const price={UP:'저점 봉 마감 이후 상승',DOWN:'저점 봉 마감 이후 하락',FLAT:'변화 없음',UNKNOWN:wait?'다음 확정봉 대기':'동일 구간 미확인'}[dir];
 const volume={ABOVE:'평소보다 많음',BELOW:'평소보다 적음',EQUAL:'평소 수준',UNKNOWN:'동일 구간 미확인'}[vol];
 const open={UP:'열린 계약 규모 증가',DOWN:'열린 계약 규모 감소',FLAT:'변화 없음',UNKNOWN:'동일 구간 미확인'}[oi];
 const full=a.context_state==='OBSERVED_CONFLUENCE'&&dir==='UP'&&vol==='ABOVE'&&oi==='UP'&&ds==='MATCHED_BULLISH';
 const conclusion=full?'여러 상승 근거가 한 구간에서 동시에 확인됐어요. 반등 지속을 보장하지는 않아요.':dir==='UP'?'가격은 반등했지만 거래량·OI·상승 단서가 모두 일치한 것은 아니에요.':wait?'아직 반등 지속 여부를 비교할 다음 봉이 없어요.':dir==='UNKNOWN'?'동일 구간 비교 자료가 부족해요.':'저점 봉 마감 후 상승이 확인되지 않았어요.';
 return '<div class="price-story-528"><p><b>반등 근거 함께 보기:</b> '+conclusion+'</p><p>가격: '+price+' · 거래량: '+volume+'</p><p>OI: '+open+' · 다이버전스: '+dt+(ds==='MATCHED_BULLISH'?' ('+d.indicators.join('·')+')':'')+'</p><small>확인된 사실만 표시하며 점수·진입 조건에는 반영하지 않아요. OI 증가만으로 롱·숏을 판단할 수 없어요.</small></div>';
}
function oiArchive536(x){
 const a=x.oi_archive_536||{},p=x.mode==='scalp'?'15m':x.mode==='swing'?'1h':null,s=a.periods?.[p],r=a.rebound,e=x.rebound_532?.episode;
 if(!p||a.version!=='5.36'||a.status!=='AVAILABLE'||a.symbol!==x.symbol||a.source_exchange!=='bitget'||a.used_in_score!==false||a.entry_gate_changed!==false||a.order_authorized!==false||a.continuous_collection!==false||a.storage_kind!=='VERSIONED_REPOSITORY_SNAPSHOT'||!s)return '';
 if(!['direct_count','archive_count','added_count','matching_overlap','conflicting_overlap'].every(k=>Number.isInteger(s[k])&&s[k]>=0))return '';
 const period=p==='15m'?'15분':'1시간';
 const txt={DIRECT:'저점 봉과 최신 확정봉의 OI를 거래소에서 직접 확인했어요.',
 ARCHIVE_SUPPLEMENTED:'부족했던 OI를 동일 시간대의 검증된 보관 자료로 보완했어요.',
 WAIT_NEXT_CLOSE:'아직 다음 확정봉이 없어 OI 변화를 비교할 수 없어요.',
 DIRECT_UNVERIFIED:'거래소 직접 자료의 시간 기준을 확인하지 못했거나 조회가 실패했어요.',
 ARCHIVE_CONFLICT:'직접 자료와 보관 자료가 서로 달라 보완하지 않았어요.',
 LATEST_BUCKET_MISSING:'최신 확정봉과 같은 시간의 OI가 아직 없어요.',
 HISTORY_TOO_SHORT:'저점이 보관·직접 조회 범위보다 오래됐어요.',
 EXACT_ENDPOINT_MISSING:'저점 또는 최신 확정봉의 정확한 시간에 OI 값이 없어요.',
 BOUNDARY_MISMATCH:'가격 봉과 OI의 시간 기준이 맞지 않아요.',
 NO_VERIFIED_SERIES:'검증된 OI 자료가 없어요.'};
 const verified=r&&e&&r.used_in_score===false&&r.continuous_coverage_verified===false&&r.period===p&&r.start_ms===e.observed_low_close_ms&&r.end_ms===e.reference_close_ms&&r.start_ms<=r.end_ms&&r.end_ms<=a.as_of_ms&&txt[r.reason];
 let explanation=verified?txt[r.reason]:s.status==='DIRECT_UNVERIFIED'?'직접 자료를 확인하지 못했어요. 보관 자료만으로 현재 반등을 판단하지 않아요.':s.status==='ARCHIVE_CONFLICT'?'보관 자료가 직접 자료와 달라 사용하지 않았어요.':'반등 구간이 확인되면 같은 시간의 OI를 비교해요.';
 if(verified&&['DIRECT','ARCHIVE_SUPPLEMENTED'].includes(r.reason)){
  const f=x.rebound_alignment_535?.flow;
  if(!Number.isFinite(r.oi_change_pct)||!f||f.start_ms!==r.start_ms||f.end_ms!==r.end_ms||f.oi_change_pct!==r.oi_change_pct||f.status!=='ALIGNED_CONTEXT_AVAILABLE')explanation='OI 끝값은 조회됐지만 가격과 같은 구간의 비교는 아직 확인되지 않았어요.';
 }
 const archiveLabel=a.archive_status==='AVAILABLE'?'보관 '+s.archive_count+'개 · 보완 가능 '+s.added_count+'개':'보관 자료 미확인';
 return '<div class="price-story-528"><p><b>OI 확인 상태 ('+period+' 기준):</b> '+explanation+'</p><p>직접 확인 '+s.direct_count+'개 · '+archiveLabel+'</p><small>보관 자료는 확인된 시점만 사용해요. 자동 연속 수집은 아직 연결하지 않았고, 점수에는 반영하지 않아요.</small></div>';
}

function reboundQuality537(x){
 const q=x.rebound_quality_537||{},e=q.episode||{},p=x.rebound_532?.episode||{},a=q.prior||{},r=q.recovery||{},s={'15m':900000,'1H':3600000}[p.frame];
 if(!s||q.version!=='5.37'||q.status!=='AVAILABLE'||q.source_exchange!=='bitget'||q.used_in_score!==false||q.entry_gate_changed!==false||q.order_authorized!==false||q.is_probability!==false||!['stage','frame','lower','upper','reference_close_ms','reference_price','observed_low_close_ms','observed_low','event_close_ms'].every(k=>e[k]===p[k]))return '';
 const num=v=>Number.isSafeInteger(v)&&v>=0;
 if(![e.reference_close_ms,e.event_close_ms,a.known_at_ms,a.pre_event_end_ms,a.separate_reactions,r.separate_contacts].every(num)||a.lookback_bars!==64||a.same_frame_only!==true||a.historical_band_not_current_level!==true||a.pre_event_end_ms!==e.event_close_ms-s||a.known_at_ms>a.pre_event_end_ms||a.separate_reactions>64||(a.separate_reactions>0&&(!num(a.last_reaction_close_ms)||a.last_reaction_close_ms>a.pre_event_end_ms||a.last_reaction_close_ms<=a.known_at_ms))||r.above_band_now!==(e.reference_price>e.upper))return '';
 let prior='';
 if(a.label==='PRIOR_REPEATED'&&a.separate_reactions>=2)prior='반등 시작 전, 같은 가격대에서 별도의 지지 반응이 '+a.separate_reactions+'번 확인됐어요.';
 else if(a.label==='PRIOR_ONCE'&&a.separate_reactions===1)prior='반등 시작 전, 같은 가격대에서 별도의 지지 반응이 1번 확인됐어요.';
 else if(a.label==='PRIOR_BROKEN'&&a.separate_reactions===0&&num(a.last_break_close_ms)&&a.last_break_close_ms<=a.pre_event_end_ms)prior='이전 이탈 뒤 확인된 별도 지지 반응이 없어요.';
 else if(a.label==='PIVOT_ONLY'&&a.separate_reactions===0&&a.last_break_close_ms===null)prior='확정 저점은 있었지만 이전의 별도 지지 반응은 확인되지 않았어요.';
 if(!prior)return '';
 let recovery='';
 if(r.above_band_now&&num(r.first_above_close_ms)&&r.first_above_close_ms>=e.event_close_ms&&r.first_above_close_ms<=e.reference_close_ms){
  if(r.label==='ABOVE_NOT_SEPARATELY_TESTED'&&r.separate_contacts===0)recovery='지지 상단은 회복했지만, 가격이 완전히 벗어났다가 다시 닿은 재시험은 아직 확인되지 않았어요.';
  else if(r.separate_contacts>0&&num(r.last_contact_close_ms)&&r.last_contact_close_ms>r.first_above_close_ms&&r.last_contact_close_ms<=e.reference_close_ms){
   if(r.label==='ABOVE_SEPARATE_HELD'&&r.last_contact_result==='HELD')recovery='가격대에서 완전히 벗어난 뒤 다시 닿은 봉이 지지 상단 위에서 마감했어요.';
   if(r.label==='ABOVE_RETEST_UNCONFIRMED'&&r.last_contact_result==='INSIDE')recovery='가격대에서 벗어났다가 다시 닿았지만 지지 유지가 명확하지 않았어요.';
  }
 }else if(!r.above_band_now&&r.separate_contacts===0){
  if(e.reference_price<e.lower&&r.label==='BELOW_AFTER_ABOVE')recovery='지지 상단을 회복했다가 다시 지지 아래로 내려왔어요.';
  if(e.reference_price<e.lower&&r.label==='BELOW_BAND')recovery='아직 지지 가격대 아래에서 마감했어요.';
  if(e.reference_price>=e.lower&&e.reference_price<=e.upper&&r.label==='INSIDE_BAND')recovery='지지 가격대 안으로 들어왔지만 아직 상단 위로 회복하지 못했어요.';
 }
 if(!recovery)return '';
 return '<div class="price-story-528"><p><b>반등 구조 다시 확인</b></p><p>'+prior+'</p><p>'+recovery+'</p><p>이전 지지 가격대의 관측 근거이며 현재 지지선 등급이나 상승 확률을 뜻하지 않아요.</p></div>';
}

function reboundEma541(x){
 const q=x.rebound_quality_537||{},b=q.episode||{},r=x.rebound_532?.episode||{},a=x.rebound_alignment_535||{},v=x.rebound_ema_541||{},ep=v.episode||{};
 if(q.status!=='AVAILABLE'||!reboundQuality537(x))return '';
 const missing='<div class="price-story-528"><p><b>반등과 이동평균선:</b> 이 반등과 같은 시간의 EMA 근거를 확인하지 못했어요.</p></div>';
 if(!Object.prototype.hasOwnProperty.call(x,'rebound_ema_541'))return '';
 const tf=x.mode==='scalp'?'15m':x.mode==='swing'?'1H':null,step={'15m':900000,'1H':3600000}[tf];
 const keys=['stage','frame','lower','upper','reference_close_ms','reference_price','observed_low_close_ms','observed_low','event_close_ms'];
 if(!step||v.version!=='5.41'||v.status!=='AVAILABLE'||v.source_exchange!=='bitget'||v.symbol!==x.symbol||v.as_of_ms!==x.analysis_as_of_ms||v.used_in_score!==false||v.entry_gate_changed!==false||v.order_authorized!==false||v.is_probability!==false||b.frame!==tf||!keys.every(k=>ep[k]===b[k]&&b[k]===r[k]&&b[k]===a.episode?.[k]))return missing;
 const f=emaFrame539(x,tf),end=ep.reference_close_ms,start=ep.observed_low_close_ms,p0=ep.low_close_price,p1=ep.reference_price;
 const positive=n=>Number.isFinite(n)&&n>0,sign=n=>n>0?'UP':n<0?'DOWN':'FLAT',close=(a,b)=>Number.isFinite(a)&&Number.isFinite(b)&&Math.abs(a-b)<=1e-8*Math.max(1,Math.abs(b));
 if(!f||f.reference_close_ms!==end||f.reference_price!==p1||!positive(p0)||p0!==r.low_candle_close||!positive(p1)||!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||start>end||end-start>11*step||(end-start)%step||v.bars_since_low!==(end-start)/step||v.window_status!==(start===end?'WAIT_NEXT_CLOSE':'OBSERVED')||ep.position!==(p1>ep.upper?'ABOVE':p1<ep.lower?'BELOW':'INSIDE'))return missing;
 const values=v.ema||{},low=[],current=[],rows=[];
 for(const k of [20,50,120,200,365]){
  const z=f.values[k],w=values[k],s=z?.chart_trace?.find(t=>t.open_time_ms===start-step)?.price,t=z?.price;
  if(!positive(s)||!positive(t)){if(w)return missing;continue}
  const ab=p0>s,ae=p1>t,trans=start===end?'WAIT_NEXT_CLOSE':ae?(ab?'HELD_ABOVE':'RECOVERED'):(ab?'LOST':'NOT_ABOVE');
  if(!w||w.period!==k||w.low_close_ema!==s||w.reference_close_ema!==t||!close(w.change_pct,(t/s-1)*100)||w.direction!==sign(t-s)||w.transition!==trans||w.low_in_band!==(ep.lower<=s&&s<=ep.upper)||w.current_in_band!==(ep.lower<=t&&t<=ep.upper))return missing;
  if(w.low_in_band)low.push(k);if(w.current_in_band)current.push(k);
  const labels={RECOVERED:'저점 이후 위로 회복',HELD_ABOVE:'두 시점 모두 위',LOST:'저점 이후 아래로 이탈',NOT_ABOVE:'아직 위로 회복하지 못함',WAIT_NEXT_CLOSE:'다음 확정봉 대기'};
  rows.push({k,text:'EMA'+k+' '+labels[trans]+' · 이평선 '+({UP:'상승',DOWN:'하락',FLAT:'보합'}[w.direction])});
 }
 if(!rows.length||Object.keys(values).length!==rows.length||JSON.stringify(low)!==JSON.stringify(v.low_band_periods)||JSON.stringify(current)!==JSON.stringify(v.current_band_periods))return missing;
 if(start===end)return '<div class="price-story-528"><p><b>반등과 이동평균선 ('+emaFrameName539(tf)+'):</b> 저점 봉이 방금 확정됐어요. 다음 봉부터 변화와 OI를 비교해요.</p></div>';
 const flow=v.flow||{},af=a.flow||{},qf=q.flow||{},same=af.start_ms===start&&af.end_ms===end&&af.price_frame===tf&&af.start_close===p0&&af.end_close===p1&&af.source_exchange==='bitget'&&af.used_in_score===false&&['PRICE_VOLUME_AVAILABLE','ALIGNED_CONTEXT_AVAILABLE'].includes(af.status);
 const good=(key,name)=>same&&Number.isFinite(flow[key])&&flow[key]===af[key]&&flow[name]===qf[name];
 const pd=good('price_change_pct','price_direction')&&flow.price_direction===sign(flow.price_change_pct)?flow.price_direction:'UNKNOWN';
 const vd=good('volume_ratio','volume_context')&&flow.volume_ratio>=0&&['ABOVE','BELOW','EQUAL'].includes(flow.volume_context)&&flow.volume_context===af.volume_context?flow.volume_context:'UNKNOWN';
 const od=good('oi_change_pct','oi_direction')&&af.status==='ALIGNED_CONTEXT_AVAILABLE'&&af.oi_value_kind==='LAST_OBSERVATION_WITHIN_BUCKET'&&flow.oi_direction===sign(flow.oi_change_pct)?flow.oi_direction:'UNKNOWN';
 const word={UP:'상승',DOWN:'하락',FLAT:'변화 없음',UNKNOWN:'미확인'},vol={ABOVE:'평소보다 많음',BELOW:'평소보다 적음',EQUAL:'평소 수준',UNKNOWN:'미확인'};
 const position={ABOVE:'이전 지지 가격대 위에서 마감',BELOW:'이전 지지 가격대 아래에서 마감',INSIDE:'이전 지지 가격대 안에서 마감'}[ep.position];
 const price=pd==='UNKNOWN'?'미확인':word[pd]+' '+(flow.price_change_pct>0?'+':'')+flow.price_change_pct.toFixed(2)+'%';
 const oi=od==='UNKNOWN'?'같은 시각 자료 미확인':({UP:'증가',DOWN:'감소',FLAT:'변화 없음'}[od])+' '+(flow.oi_change_pct>0?'+':'')+flow.oi_change_pct.toFixed(2)+'%';
 const volText=vol[vd]+(vd==='UNKNOWN'?'':' ('+flow.volume_ratio.toFixed(2)+'배)');
 const fast=rows.filter(w=>w.k===20||w.k===50),others=rows.filter(w=>w.k!==20&&w.k!==50);
 const overlap='저점 봉 마감: '+(low.length?low.map(k=>'EMA'+k).join('·'):'겹침 없음')+' / 현재 확정봉: '+(current.length?current.map(k=>'EMA'+k).join('·'):'겹침 없음');
 return '<div class="price-story-528"><p><b>반등과 이평선 함께 확인 ('+emaFrameName539(tf)+')</b></p><p><b>'+position+'</b> · 저점 봉 마감 이후 '+v.bars_since_low+'개 확정봉</p><p>'+esc((fast.length?fast:rows).map(w=>w.text).join(' / '))+'</p><p>가격: '+esc(price)+' · 거래량: '+esc(volText)+'</p><p>미결제약정(OI): '+esc(oi)+'</p><details><summary>다른 EMA와 이전 지지 가격대 겹침</summary><p>'+esc(others.map(w=>w.text).join(' / '))+'</p><p>'+esc(overlap)+'</p></details><small>저점 봉 마감과 현재 확정봉을 비교했어요. 봉 중간의 실제 반응이나 롱·숏의 증가를 단정하지 않으며 점수와 진입 기준에는 반영하지 않아요.</small></div>';
}

function reboundPanel535(x){const r=rebound532(x);return (r?r+reboundAlignment535(x)+reboundQuality537(x)+reboundEma541(x):reaction529(x))+oiArchive536(x);}

function levelData533(x){
 const r=x.level_strength_533||{},p=x.reversal_path_514||{};
 const f={'5m':'5분','15m':'15분','30m':'30분','1H':'1시간','4H':'4시간','1D':'1일'};
 if(r.version!=='5.33'||r.status!=='AVAILABLE'||p.status!=='AVAILABLE'||r.lookback_bars!==96||!Number.isFinite(x.analysis_as_of_ms)||r.source_exchange!=='bitget'||r.used_in_score!==false||r.entry_gate_changed!==false||r.order_authorized!==false||r.is_probability!==false||!f[r.reference_frame]||p.history_timeframe!==r.reference_frame||p.reference_price!==r.reference_price||p.reference_close_ms!==r.reference_close_ms||!Number.isFinite(r.reference_price)||r.reference_price<=0||!Number.isFinite(r.reference_close_ms)||r.reference_close_ms>x.analysis_as_of_ms||!Array.isArray(r.verified_frames)||!r.verified_frames.includes(r.reference_frame))return null;
 return r;
}
function levelPrice533(v){return Number.isFinite(v)&&v>0?v.toLocaleString('en-US',{maximumSignificantDigits:9}):'미확인';}
function levelLabel533(z){
 const name=z.side==='SUPPORT'?'지지':'저항';
 return ({STRONG:'강한 '+name+' 후보',WATCH:'주목할 '+name+' 후보',BASIC:'일반 '+name+' 후보',LIMITED:'근거 적음',RECHECK:'이탈 뒤 재확인 필요',CONTACT:'가격대 내부 · 방향 미확정',WRONG_SIDE:'반대편 마감 · 재검토'})[z.grade]||'근거 미확인';
}
function levelReason533(z){
 const fn={'5m':'5분','15m':'15분','30m':'30분','1H':'1시간','4H':'4시간','1D':'1일'};
 const frames=z.pivot_frames||[],word=z.side==='SUPPORT'?'별도 반등':'다시 상승이 막힌 경우';
 const a=frames.length?frames.map(f=>fn[f]).join('·')+'봉에서 과거 '+(z.side==='SUPPORT'?'저점':'고점')+' 확인':'해당 가격대의 확정 저점·고점 근거 부족';
 const b=z.separate_reactions>0?' · 이후 '+word+' '+z.separate_reactions+'회':' · 이후 별도 반응 미확인';
 return a+b+(z.grade==='RECHECK'?' · 반대편으로 마감한 뒤 재시험 필요':'');
}
function levelZone533(r,side,z){
 const d=r?.sides?.[side];if(!d||!Array.isArray(d.zones)||!z)return null;
 const v=d.zones.find(q=>q.side===side&&q.low===z.low&&q.high===z.high);
 if(!v||!Number.isFinite(v.low)||v.low<=0||!Number.isFinite(v.high)||v.high<=v.low||!['STRONG','WATCH','BASIC','LIMITED','RECHECK','CONTACT','WRONG_SIDE'].includes(v.grade)||!Array.isArray(v.pivot_frames)||!v.pivot_frames.every(f=>r.verified_frames.includes(f))||!Number.isInteger(v.separate_reactions)||v.separate_reactions<0||!Number.isFinite(v.distance_pct)||v.distance_pct<0||(v.grade==='STRONG'&&(r.complete_coverage!==true||v.pivot_frames.length===0||!(v.separate_reactions>=2||(v.pivot_frames.length>=2&&v.separate_reactions>=1)))))return null;
 const p=r.reference_price,position=p>=v.low&&p<=v.high?'INSIDE':(side==='SUPPORT'?p>v.high:p<v.low)?'EXPECTED_SIDE':'OPPOSITE_SIDE';
 if(position!==v.position||(v.grade==='STRONG'&&position!=='EXPECTED_SIDE'))return null;
 return v;
}
function emaData539(x){
 const r=x.ema_context_539||{};
 if(r.version!=='5.39'||r.status!=='AVAILABLE'||r.source_exchange!=='bitget'||r.symbol!==x.symbol||r.as_of_ms!==x.analysis_as_of_ms||!Number.isSafeInteger(r.as_of_ms)||r.used_in_score!==false||r.entry_gate_changed!==false||r.order_authorized!==false||r.is_probability!==false||r.method!=='SMA_SEED_THEN_RECURSIVE_EMA'||r.target_closed_bars!==540||JSON.stringify(r.periods)!=='[20,50,120,200,365]')return null;
 return r;
}
function emaFrame539(x,tf){
 const r=emaData539(x),v=r?.frames?.[tf],ms={'5m':300000,'15m':900000,'30m':1800000,'1H':3600000,'4H':14400000,'1D':86400000}[tf],periods=[20,50,120,200,365];
 const integer=n=>Number.isSafeInteger(n)&&n>=0,positive=n=>Number.isFinite(n)&&n>0,eq=(a,b)=>Number.isFinite(a)&&Number.isFinite(b)&&Math.abs(a-b)<1e-7*Math.max(1,Math.abs(b));
 if(!v||v.status!=='AVAILABLE'||v.timeframe!==tf||!ms||!integer(v.reference_close_ms)||v.reference_close_ms>r.as_of_ms||r.as_of_ms-v.reference_close_ms>ms+120000||!positive(v.reference_price)||!integer(v.closed_bar_count)||!integer(v.base_closed_count)||v.base_closed_count<64||v.closed_bar_count<v.base_closed_count||v.added_count!==v.closed_bar_count-v.base_closed_count||v.closed_bar_count>5000||!integer(v.first_open_ms)||v.first_open_ms+ms*v.closed_bar_count!==v.reference_close_ms||!integer(v.pages)||v.pages>2)return null;
 const values=v.values||{},ready=[],missing=[],comp=[];
 for(const k of periods){
  const a=values[k];
  if(v.closed_bar_count<k){if(a!==null)return null;missing.push(k);continue}
  if(!a||!positive(a.price)||a.warmup_after_seed!==v.closed_bar_count-k||!eq(a.distance_pct,(v.reference_price/a.price-1)*100))return null;
  if(v.closed_bar_count>=k+5){if(!positive(a.previous_5bar_price)||!eq(a.slope_5bar_pct,(a.price/a.previous_5bar_price-1)*100))return null;comp.push(k)}
  else if(a.previous_5bar_price!==null||a.slope_5bar_pct!==null)return null;
  if(!Array.isArray(a.chart_trace)||a.chart_trace.length!==Math.min(24,v.closed_bar_count-k+1)||!a.chart_trace.every((b,i)=>positive(b.price)&&b.open_time_ms===v.reference_close_ms-(a.chart_trace.length-i)*ms)||!eq(a.chart_trace.at(-1).price,a.price))return null;
  ready.push(k);
 }
 const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b),prices=ready.map(k=>values[k].price);
 const order=prices.length<2?'UNAVAILABLE':prices.every((a,i)=>i===0||prices[i-1]>a)?'BULLISH':prices.every((a,i)=>i===0||prices[i-1]<a)?'BEARISH':'MIXED';
 if(!same(v.ready_periods,ready)||!same(v.missing_periods,missing)||v.array!==order)return null;
 if(comp.length>=2){
  const a=comp.map(k=>values[k].price),b=comp.map(k=>values[k].previous_5bar_price),now=(Math.max(...a)/Math.min(...a)-1)*100,prev=(Math.max(...b)/Math.min(...b)-1)*100,s=v.spread;
  if(!s||!same(s.periods,comp)||!eq(s.now_pct,now)||!eq(s.previous_pct,prev)||!eq(s.change_pp,now-prev))return null;
 }else if(v.spread!==null)return null;
 return v;
}
function emaFrameName539(tf){return ({'5m':'5분봉','15m':'15분봉','30m':'30분봉','1H':'1시간봉','4H':'4시간봉','1D':'일봉'})[tf]||'시간봉';}
function emaSummary539(x,detail=false){
 if(!Object.prototype.hasOwnProperty.call(x,'ema_context_539'))return '';
 const r=emaData539(x),tfs=x.mode==='swing'?['1H','4H','1D']:['5m','15m','30m','1H'],heading='이동평균선(EMA) 분석';
 if(!r)return '<div class="price-story-528"><b>'+heading+'</b><p>현재 확인 가능한 EMA 참고 자료가 없어요. 기존 기술적 점수는 그대로예요.</p></div>';
 const rows=tfs.map(tf=>{
  const v=emaFrame539(x,tf),name=emaFrameName539(tf);if(!v)return '<p><b>'+name+'</b> · 확정봉 자료 미확인</p>';
  const count=v.ready_periods.length,order=({BULLISH:'정배열',BEARISH:'역배열',MIXED:'혼합 배열',UNAVAILABLE:'배열 미확인'})[v.array],color=v.array==='BULLISH'?'#6ce3c6':v.array==='BEARISH'?'#ffb2b2':'inherit';
  const prefix=count===5?'5개 EMA':('확인된 '+count+'개 EMA');
  const missing=v.missing_periods.length?' · '+v.missing_periods.map(k=>'EMA'+k).join('·')+' 미확인':'';
  const s=v.spread,spread=s?'5봉 전과 비교해 '+s.periods.length+'개 이평선 간격이 '+(Math.abs(s.change_pp)<.005?'거의 그대로예요.':s.change_pp>0?'넓어졌어요(확산).':'좁아졌어요(수렴).'):'이평선 간격 변화 미확인';
  const change=v.ready_periods.map(k=>v.values[k].slope_5bar_pct).filter(Number.isFinite),up=change.filter(a=>a>0).length,down=change.filter(a=>a<0).length;
  const slope=change.length?' · 5봉 기울기: 상승 '+up+'개, 하락 '+down+'개'+(change.length-up-down?' 보합 '+(change.length-up-down)+'개':''):' · 기울기 미확인';
  const table='<table class="prices">'+r.periods.map(k=>{const a=v.values[k];return '<tr><td>EMA '+k+'</td><td>'+(a?levelPrice533(a.price):'최소 '+k+'봉 필요')+'</td><td>'+(a&&Number.isFinite(a.slope_5bar_pct)?'5봉 '+(a.slope_5bar_pct>0?'+':'')+a.slope_5bar_pct.toFixed(3)+'%':a?'5봉 변화 확인에 '+(k+5)+'봉 필요':'미확인')+'</td></tr>';}).join('')+'</table>';
  return '<div style="margin:10px 0"><b>'+name+' · <span style="color:'+color+'">'+prefix+' '+order+'</span></b><p><small>확정봉 '+v.closed_bar_count+'개(추가 '+v.added_count+'개)'+missing+esc(slope)+'</small></p><p>'+esc(spread)+'</p>'+(detail?table:'<details><summary>EMA별 가격·기울기</summary>'+table+'</details>')+'</div>';
 }).join('');
 return '<div class="price-story-528"><b>'+heading+'</b>'+rows+'<small>별도 과거 확정봉으로 계산한 참고값이며 종합점수와 진입 기준에는 반영하지 않아요. 자료 기간·초기값에 따라 거래소 차트와 차이가 날 수 있고 배열이나 수렴만으로 반전을 단정하지 않아요.</small></div>';
}
function emaOverlap539(x,group,side,z){
 const r=emaData539(x),rank=levelData538(x),list=r?.overlaps?.[group]?.[side];
 if(!rank||!Array.isArray(list)||!z||!['SUPPORT','RESISTANCE'].includes(side))return '';
 const item=list.find(v=>v.ordinal===z.ordinal&&v.low===z.low&&v.high===z.high);
 if(!item||!Array.isArray(item.matches))return '';
 const groups={},seen=new Set(),directions=[];
 for(const v of item.matches){
  if(!v||typeof v!=='object')continue;
  const f=emaFrame539(x,v.frame),a=f?.values?.[v.period],key=v.frame+'/'+v.period;
  if(!f||!a||!rank.required_frames.includes(v.frame)||![20,50,120,200,365].includes(v.period)||f.reference_close_ms!==v.reference_close_ms||v.reference_close_ms>rank.reference_close_ms||a.price!==v.price||v.price<z.low||v.price>z.high||seen.has(key))continue;
  seen.add(key);
  const s=a.slope_5bar_pct,valid=Number.isFinite(s),direction=!valid?'변화 미확인':s>0?'상승':s<0?'하락':'보합';
  if(valid)directions.push(Math.sign(s));
  const change=!valid?'':s===0?' 0%':Math.abs(s)<.001?' (변화폭 0.001% 미만)':' '+(s>0?'+':'')+s.toFixed(3)+'%';
  (groups[v.frame]??=[]).push({k:v.period,t:'EMA '+v.period+' '+direction+change+' ('+levelPrice533(a.price)+')'});
 }
 const out=Object.entries(groups).map(([tf,ks])=>emaFrameName539(tf)+' '+ks.sort((a,b)=>a.k-b.k).map(v=>v.t).join(' · '));
 if(!out.length)return '';
 const aligned=side==='SUPPORT'?1:-1;
 const note=directions.length!==seen.size?'일부 이평선 방향 미확인':directions.every(d=>d===aligned)?(side==='SUPPORT'?'겹친 이평선이 모두 상승 중':'겹친 이평선이 모두 하락 중'):directions.every(d=>d===-aligned)?(side==='SUPPORT'?'겹친 이평선이 모두 하락 중':'겹친 이평선이 모두 상승 중'):directions.every(d=>d===0)?'겹친 이평선이 모두 보합':'겹친 이평선 방향이 섞여 있어요';
 return '<br><small>같은 가격대 이평선: '+esc(out.join(' / '))+'<br>'+esc(note)+' · 최근 5개 확정봉 동안의 변화예요. 실제 지지·저항 반응은 별도로 확인하며 점수에는 더하지 않아요.</small>';
}

function levelData538(x){
 const r=x.level_rank_538||{},p=x.reversal_path_514||{},frames=x.mode==='scalp'?['5m','15m','30m','1H']:x.mode==='swing'?['1H','4H','1D']:null;
 if(!frames||r.version!=='5.38'||r.status!=='AVAILABLE'||r.source_exchange!=='bitget'||r.used_in_score!==false||r.entry_gate_changed!==false||r.order_authorized!==false||r.is_probability!==false||r.ranking_basis!=='CONFIRMED_MULTIFRAME_NO_DISTANCE'||r.lookback_bars!==160||p.status!=='AVAILABLE'||p.score_is_probability!==false||p.history_timeframe!==r.reference_frame||r.reference_frame!==frames[0]||p.reference_price!==r.reference_price||p.reference_close_ms!==r.reference_close_ms||!Number.isFinite(r.reference_price)||r.reference_price<=0||!Number.isSafeInteger(r.reference_close_ms)||r.reference_close_ms>x.analysis_as_of_ms||!Array.isArray(r.required_frames)||JSON.stringify(r.required_frames)!==JSON.stringify(frames)||!Array.isArray(r.verified_frames)||!r.verified_frames.includes(frames[0])||new Set(r.verified_frames).size!==r.verified_frames.length||!r.verified_frames.every(t=>frames.includes(t))||r.complete_coverage!==(r.verified_frames.length===frames.length))return null;
 return r;
}
function levelGroup538(x,r,group,side){
 const g=r?.groups?.[group]?.[side],dir=side==='SUPPORT'?'DOWN':'UP',p=x.reversal_path_514||{},paths=p[group];
 if(!Array.isArray(paths)||!g||!Array.isArray(g.zones)||!Array.isArray(g.best_ordinals))return null;
 const m=paths.filter(v=>v.direction===dir);if(m.length!==1||!Array.isArray(m[0].zones)||m[0].zones.length!==g.zones.length||g.zones.length>(group==='paths'?3:5))return null;
 const order={STRONG:4,WATCH:3,BASIC:2,LIMITED:1,RECHECK:0,CONTACT:-1,WRONG_SIDE:-2},ms={'5m':300000,'15m':900000,'30m':1800000,'1H':3600000,'4H':14400000,'1D':86400000};
 const max=(v)=>Math.max(0,...v); const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
 const ni=v=>Number.isSafeInteger(v)&&v>=0;
 for(let i=0;i<g.zones.length;i++){
  const z=g.zones[i],orig=m[0].zones[i],b=z.by_frame||{};
  if(z.ordinal!==i+1||z.side!==side||z.low!==orig.low||z.high!==orig.high||!Number.isFinite(z.low)||z.low<=0||!Number.isFinite(z.high)||z.high<=z.low||!Number.isFinite(z.distance_pct)||z.distance_pct<0||(Object.keys(b).length!==r.verified_frames.length||!r.verified_frames.every(t=>Object.prototype.hasOwnProperty.call(b,t)))||!r.verified_frames.every(t=>ni(b[t].pivot_count)&&ni(b[t].reactions)&&ni(b[t].closed_bars)&&b[t].closed_bars>=64&&b[t].closed_bars<=160&&b[t].reactions<=b[t].closed_bars&&(b[t].reactions===0?b[t].last_reaction_ms===null:ni(b[t].last_reaction_ms)&&b[t].last_reaction_ms<=r.reference_close_ms&&(z.last_break_ms===null||b[t].last_reaction_ms>z.last_break_ms))))return null;
  const pf=r.verified_frames.filter(t=>b[t].pivot_count>0),rf=r.verified_frames.filter(t=>b[t].reactions>0),hits=max(rf.map(t=>b[t].reactions));
  const countTF=rf.slice().sort((a,c)=>b[c].reactions-b[a].reactions||ms[c]-ms[a])[0]||null;
  const pos=r.reference_price>=z.low&&r.reference_price<=z.high?'INSIDE':(side==='SUPPORT'?r.reference_price>z.high:r.reference_price<z.low)?'EXPECTED_SIDE':'OPPOSITE_SIDE';
  if(!same(z.pivot_frames,pf)||!same(z.reaction_frames,rf)||z.max_separate_reactions!==hits||z.reaction_count_frame!==countTF||pos!==z.position||!(z.last_break_ms===null||ni(z.last_break_ms)&&z.last_break_ms<=r.reference_close_ms))return null;
  const grade=pos!=='EXPECTED_SIDE'?(pos==='INSIDE'?'CONTACT':'WRONG_SIDE'):z.last_break_ms!==null&&!hits?'RECHECK':r.complete_coverage&&pf.length&&(hits>=2||(pf.length>=2&&hits>=1))?'STRONG':hits||pf.length>=2?'WATCH':pf.length?'BASIC':'LIMITED';
  if(z.grade!==grade||!same(z.evidence_key,[order[grade],hits,max(rf.map(t=>ms[t])),max(pf.map(t=>ms[t])),pf.length]))return null;
 }
 const eligible=g.zones.filter(z=>z.position==='EXPECTED_SIDE'&&order[z.grade]>=2);
 const cmp=(a,b)=>{for(let i=0;i<a.length;i++)if(a[i]!==b[i])return b[i]-a[i];return 0};
 const sorted=eligible.slice().sort((a,b)=>cmp(a.evidence_key,b.evidence_key));
 const best=sorted.length?eligible.filter(v=>cmp(v.evidence_key,sorted[0].evidence_key)===0).map(v=>v.ordinal):[];
 if(!same(best,g.best_ordinals)||g.tie!==(best.length>1)||g.has_strong!==g.zones.some(z=>z.grade==='STRONG'))return null;
 return g;
}
function levelReason538(z){
 const tf={'5m':'5분','15m':'15분','30m':'30분','1H':'1시간','4H':'4시간','1D':'일'};
 const p=z.pivot_frames.length?z.pivot_frames.map(t=>tf[t]+'봉').join('·')+' 확정 '+(z.side==='SUPPORT'?'저점':'고점'):'확정 '+(z.side==='SUPPORT'?'저점':'고점')+' 미확인';
 const react=z.reaction_frames.length?z.reaction_frames.map(t=>tf[t]+'봉 '+z.by_frame[t].reactions+'회').join('·')+' '+(z.side==='SUPPORT'?'별도 반등':'별도 저항 반응'):'별도 반응 미확인';
 return p+' · '+react+(z.last_break_ms!==null?' · 이전 이탈 이후의 반응만 비교':'');
}
function levelBadge538(g,z){
 const side=z.side==='SUPPORT'?'지지':'저항',best=g.best_ordinals.includes(z.ordinal);
 if(best&&z.grade==='STRONG')return (g.tie?'공동 최강 ':'가장 강한 ')+side+' 후보';
 if(best)return (g.tie?'공동 근거 우선':'근거 우선')+' · 강한 '+side+' 기준 미충족';
 return levelLabel533(z);
}
function levelSummary538(x){
 const r=levelData538(x),missing='<div class="price-story-528"><b>중요 지지·저항 한눈에</b><p>가격대별 비교 자료가 부족해 가장 강한 후보를 구분하지 못했어요.</p></div>';
 if(!r)return missing;
 const range=z=>levelPrice533(z.low)+' ~ '+levelPrice533(z.high)+' USDT';
 const list=(group,side)=>{
  const g=levelGroup538(x,r,group,side),label=side==='SUPPORT'?'지지':'저항';
  if(!g||!g.zones.length)return '<p><b>'+label+':</b> 비교할 가격대 자료 부족</p>';
  const best=g.best_ordinals.map(i=>i+'차').join('·');
  const intro=g.has_strong?'<p><b style="color:#6ce3c6">'+best+' '+(g.tie?'공동 최강 ':'가장 강한 ')+label+' 후보</b></p>':best?'<p><b>'+best+' 근거 우선</b> · 강한 '+label+' 기준 미충족</p>':'<p>강한 '+label+' 근거 미확인</p>';
  const rows=g.zones.map(z=>'<p style="margin:6px 0"><b>'+z.ordinal+'차 '+label+' · '+esc(range(z))+'</b><br><span style="color:'+(g.best_ordinals.includes(z.ordinal)&&z.grade==='STRONG'?'#6ce3c6':z.grade==='WATCH'?'#ffd99d':'inherit')+'">'+esc(levelBadge538(g,z))+'</span><br><small>'+esc(levelReason538(z))+'</small>'+emaOverlap539(x,group,side,z)+'</p>').join('');
  const absent=group==='paths'&&g.zones.length<3?'<small>나머지 차수는 확인된 가격대가 없어요.</small>':'';
  return '<div style="margin:10px 0"><b>'+label+' 가격대 비교</b>'+intro+rows+absent+'</div>';
 };
 const both=g=>list(g,'SUPPORT')+list(g,'RESISTANCE');
 const near=r.groups?.nearby_paths;
 return '<div class="price-story-528"><p><b>중요 지지·저항 한눈에</b></p><small>차수는 기존 가격대의 순서, 강도는 확정봉 근거로 별도 비교해요.</small>'+both('paths')+(near&&Object.values(near).some(g=>g.zones?.length)?'<details><summary>가까운 1시간봉 가격대 별도 비교</summary>'+both('nearby_paths')+'</details>':'')+'<small>'+(r.complete_coverage?'각 시간봉에서 최근 최대 160개 확정봉의 근거를 비교했어요.':'일부 시간봉 자료가 부족해 강한 후보를 확정하지 않아요.')+' 같은 가격 반응을 여러 시간봉에서 중복 합산하지 않아요. 거리는 강도 순위에 반영하지 않으며, 강한 후보도 이탈할 수 있어요. 점수·승률·주문 신호가 아니에요.</small></div>';
}

function levelTag533(x,direction,z,group='paths'){
 if(Object.prototype.hasOwnProperty.call(x,'level_rank_538')){
  const r=levelData538(x),g=levelGroup538(x,r,group,direction==='DOWN'?'SUPPORT':'RESISTANCE'),v=g?.zones.find(q=>q.low===z.low&&q.high===z.high);
  return v?'<span style="display:block;margin:5px 0"><b style="color:'+(g.best_ordinals.includes(v.ordinal)&&v.grade==='STRONG'?'#6ce3c6':'inherit')+'">'+esc(v.ordinal+'차 · '+levelBadge538(g,v))+'</b> · '+esc(levelReason538(v))+emaOverlap539(x,group,direction==='DOWN'?'SUPPORT':'RESISTANCE',v)+'</span>':'';
 }

 const r=levelData533(x);if(!r)return '';
 const v=levelZone533(r,direction==='DOWN'?'SUPPORT':'RESISTANCE',z);if(!v)return '';
 const color=v.grade==='STRONG'?'#6ce3c6':v.grade==='WATCH'?'#ffd99d':v.grade==='RECHECK'||v.grade==='WRONG_SIDE'?'#ffb2b2':'inherit';
 return '<span style="display:block;margin:5px 0"><b style="color:'+color+'">'+esc(levelLabel533(v))+'</b> · '+esc(levelReason533(v))+'</span>';
}
function levelContext534(x,r,side,key,z){
 const c=x.level_context_534,p=x.reversal_path_514||{},d=c?.sides?.[side]?.[key];
 if(!z||!d||c.version!=='5.34'||c.status!=='AVAILABLE'||c.source_exchange!=='bitget'||c.used_in_score!==false||c.entry_gate_changed!==false||c.order_authorized!==false||c.is_probability!==false||c.distance_basis!=='WILDER_ATR14_SAME_FRAME'||c.reference_frame!==r.reference_frame||c.reference_price!==r.reference_price||c.reference_close_ms!==r.reference_close_ms||!Number.isFinite(c.atr14)||c.atr14<=0||c.atr14!==p.atr14_wilder||d.side!==side||d.low!==z.low||d.high!==z.high||z.position!=='EXPECTED_SIDE')return '';
 const gap=side==='SUPPORT'?r.reference_price-z.high:z.low-r.reference_price;
 if(!Number.isFinite(d.gap_to_near_edge_atr)||d.gap_to_near_edge_atr<0||Math.abs(d.gap_to_near_edge_atr-gap/c.atr14)>0.000001||d.recheck_boundary!==(side==='SUPPORT'?z.low:z.high)||d.recheck_on_close!==(side==='SUPPORT'?'BELOW':'ABOVE'))return '';
 const tf=r.reference_frame==='5m'?'5분':'1시간';
 const ratio=d.gap_to_near_edge_atr<0.05?'0.1배 미만':'약 '+d.gap_to_near_edge_atr.toFixed(1)+'배';
 const last=d.last_reaction_close_ms;
 const stamp=Number.isInteger(last)&&last>0&&last<=r.reference_close_ms&&last===z.last_reaction_ms&&z.separate_reactions>0?new Intl.DateTimeFormat('ko-KR',{timeZone:'Asia/Seoul',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(last):null;
 return '<small style="display:block;margin:4px 0">평소 '+tf+'봉 움직임의 '+ratio+' 거리. '+(side==='SUPPORT'?'구간 아래쪽보다 더 아래에서':'구간 위쪽보다 더 위에서')+' '+tf+'봉이 마감되면 '+(side==='SUPPORT'?'지지':'저항')+' 근거를 다시 확인해요.'+(stamp?' 최근 별도 반응: '+stamp+'(한국시간).':'')+'</small>';
}
function levelSummary533(x){
 if(Object.prototype.hasOwnProperty.call(x,'level_rank_538'))return levelSummary538(x);
 const r=levelData533(x);if(!r)return x.level_strength_533?'<div class="price-story-528"><b>중요 지지·저항 한눈에</b><p>검증 가능한 가격대 또는 확정봉 자료가 부족해 강한 후보를 구분하지 못했어요.</p></div>':'';
 const frames={'5m':'5분','15m':'15분','30m':'30분','1H':'1시간','4H':'4시간','1D':'1일'};
 const t=new Intl.DateTimeFormat('ko-KR',{timeZone:'Asia/Seoul',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(r.reference_close_ms);
 const compact=v=>v.toLocaleString('en-US',{maximumSignificantDigits:6});
 const range=v=>compact(v.low)===compact(v.high)?levelPrice533(v.low)+' ~ '+levelPrice533(v.high)+' USDT':compact(v.low)+' ~ '+compact(v.high)+' USDT';
 const dist=v=>v.distance_pct===0?'0%':v.distance_pct<.01?'0.01% 미만':v.distance_pct.toFixed(2)+'%';
 const parts=['SUPPORT','RESISTANCE'].map(side=>{
  const d=r.sides?.[side],label=side==='SUPPORT'?'지지(내려갈 때)':'저항(올라갈 때)';
  const near=levelZone533(r,side,d?.nearest),best=levelZone533(r,side,d?.best);
  const showBest=best&&best.position==='EXPECTED_SIDE'&&['STRONG','WATCH','BASIC'].includes(best.grade);
  const showNear=near&&near.position==='EXPECTED_SIDE';
  const b=showBest?'<p><b style="color:'+(best.grade==='STRONG'?'#6ce3c6':'#ffd99d')+'">'+esc((best.grade==='STRONG'?levelLabel533(best):'근거 우선 · '+levelLabel533(best)))+' · '+esc(range(best))+'</b><br><small>'+esc(levelReason533(best))+' · 기준가에서 '+dist(best)+'</small></p>'+levelContext534(x,r,side,'best',best):'<p><b>강한 '+(side==='SUPPORT'?'지지':'저항')+' 근거 미확인</b></p>';
  const same=showBest&&showNear&&near.low===best.low&&near.high===best.high;
  return '<div style="margin:10px 0"><b>'+label+'</b>'+b+(showNear?'<p>가장 가까운 가격대: '+(same?'위 후보와 같아요.':esc(range(near))+' · '+esc(levelLabel533(near))+' · '+dist(near))+'</p>'+(!same?levelContext534(x,r,side,'nearest',near):''):'<p>가까운 가격대 자료 부족</p>')+'</div>';
 });
 return '<div class="price-story-528"><p><b>중요 지지·저항 한눈에</b> <small>가격 기준 '+levelPrice533(r.reference_price)+' · '+esc(t+' '+frames[r.reference_frame]+'봉 마감(한국시간)')+'</small></p>'+parts.join('')+'<small>'+(r.complete_coverage?'최근 최대 '+r.lookback_bars+'개 확정봉 근거를 비교했어요.':'일부 시간봉 자료가 부족해 강한 후보를 확정하지 않아요.')+' 강한 후보는 여러 번 반응했거나, 여러 시간봉 근거와 실제 반응이 함께 확인된 경우예요. 평소 봉 움직임 비교는 거리 설명이며 도달 시간이나 확률을 뜻하지 않아요. 요약 가격은 읽기 쉽게 반올림했어요. 가까운 구간이 가장 강한 것은 아니에요. 강한 후보도 이탈할 수 있으며, 실제 반등 성공률이 더 높다고 확인된 것은 아니에요.</small><details><summary>과거 실제 가격대 검증 결과</summary><p>2026년 12월 26~28일 한국시간, Bitget 6개 종목의 단타·스윙 확정봉 216개 관찰 시점. 가장 가까운 강한 후보에 실제로 닿은 78개 관찰 기록 중 36개는 이후 3개 봉까지 반대편 종가 이탈 없이 버텼고, 36개는 종가로 이탈했으며, 6개는 구간 안에 남았어요. 55개는 관찰 기간에 닿지 않았어요.</p><small>짧은 기간의 과거 기록으로 서로 겹치는 시장·시간봉이 포함되며, 매매 승률이나 수익률이 아니에요. 점수에는 반영하지 않아요.</small></details></div>';
}
function easyTerms533(){
 return '<details><summary>분석 용어 쉽게 보기</summary><p><b>지지·저항:</b> 하락이 멈추기 쉬웠던 가격대 / 상승이 막혔던 가격대.</p><p><b>재시험·눌림목:</b> 넘었던 가격대를 다시 확인하는 움직임 / 상승 뒤 잠깐 내려오는 움직임.</p><p><b>EMA·RSI·MACD:</b> 최근 가격의 평균 흐름, 상승·하락 힘의 균형, 추세의 힘이 강해지거나 약해지는 모습.</p><p><b>다이버전스·OBV:</b> 가격과 보조 지표의 방향이 엇갈리는 단서 / 거래량을 이용해 흐름을 보는 지표. 반전 확정은 아니에요.</p><p><b>엘리엇·피보나치:</b> 반복되는 상승·조정 구조의 가설 / 되돌림·목표 가격을 추정하는 비율.</p><p><b>ATR·OI·CVD:</b> 평소 가격 움직임 폭 / 미결제 계약 규모 / 매수·매도 체결량의 차이 누적(전체 자료가 확인될 때만 사용).</p><p><b>반전·목표 점수:</b> 확인된 기술적 근거를 숫자로 나타낸 참고값. 실제 확률이나 약속된 수익이 아니에요.</p></details>';
}

function plainPanel527(x,a){
 const o=opportunity525(x),c=candidateContext526(x);
 if(!o&&x.opportunity_525?.version==='5.25'&&x.opportunity_525.score===null){
   const neutral=x.opportunity_525.status==='NEUTRAL';
   return '<div class="plain-summary-527"><p><b>'+(neutral?'상승과 하락 방향이 비슷해요.':'분석에 필요한 자료를 충분히 확인하지 못했어요.')+'</b></p><p>후보점수는 표시하지 않아요. 방향과 자료를 다시 확인해요.</p>'+plainOI527(x.opportunity_525,null)+levelSummary533(x)+emaSummary539(x)+reboundPanel535(x)+prior528(x)+next528(x)+'<small>OI는 확인된 참고 자료이며 점수에는 더하지 않아요.</small>'+'</div>';
 }
 if(!o||!c||!['LONG','SHORT'].includes(o.technical_side)||o.technical_side!==a.technical_side||o.technical_side!==x.technical_side)return '';
 const up=o.technical_side==='LONG',direction=up?'상승':'하락',ready=ready524(x);
 const n=v=>Number.isFinite(v)?v.toLocaleString('en-US',{maximumSignificantDigits:9}):'미확인';
 const pct=v=>Number.isFinite(v)?v.toFixed(3)+'%':'미확인';
 const frameNames={'15m':'15분','30m':'30분','1H':'1시간','4H':'4시간','1D':'일봉'};
 const frameDirections={UP:'상승',DOWN:'하락',NEUTRAL:'횡보',UNAVAILABLE:'미확인'};
 const frames=(a.timeframes||[]).filter(f=>frameNames[f.timeframe]).map(f=>frameNames[f.timeframe]+' '+(f.verified?frameDirections[f.direction]||'미확인':'자료 미확인'));
 const status=ready?'진입 검토 조건 통과':o.status==='PRIORITY_REBOUND'?'우선 관찰 후보 · 반등 근거 있음':o.watch_candidate?'우선 관찰 후보':o.status==='PULLBACK_WATCH'?'눌림목 관찰 후보':o.status==='PULLBACK_REBOUND'?'반등 관찰 후보':'일반 관찰';
 const situation=ready?'기존 진입 검토 조건을 충족했어요. 실제 매매는 직접 판단하세요.':o.watch_candidate?'기술적 지표는 '+direction+' 쪽이 우세해요. 다만 실제 진입 조건은 아직 모두 확인되지 않았어요.':'기술적 지표는 '+direction+' 쪽을 가리키지만, 우선 관찰 또는 진입 조건은 아직 부족해요.';
 const warning=c.room_status!=='ROOM_AT_LEAST_1R';
 let room='<p><b>가격 여유:</b> 가까운 지지·저항까지 얼마나 움직일 수 있을지 아직 계산하지 못했어요.</p>';
 let next='가격이 어느 방향으로 움직이는지, 가까운 지지·저항이 어디인지 다시 확인해요.';
 const valid=['COST_EXCEEDS_ROOM','LOW_ROOM','ROOM_AT_LEAST_1R'].includes(c.room_status)&&[c.level,c.room_pct,c.cost_pct,c.net_rr_reference].every(Number.isFinite)&&c.level>0&&c.room_pct>=0&&c.cost_pct>=0;
 if(valid){
   const levelType=up?'위쪽 저항(상승이 막힐 수 있는 가격)':'아래쪽 지지(반등이 나올 수 있는 가격)';
   const level=n(c.level)+' USDT';
   const message=c.room_status==='COST_EXCEEDS_ROOM'?'이 가격까지 움직이더라도 남는 폭이 예상 거래비용보다 작거나 같아요.':
       c.room_status==='LOW_ROOM'?'이 가격에 도달한다고 가정해도 비용을 뺀 이익 폭이 예상 손절 시 손실 폭보다 작아요.':
       '이 가격에 도달한다고 가정하면 비용을 뺀 이익 폭이 예상 손절 시 손실 폭과 같거나 커요.';
   room='<p class="'+(warning?'warning':'')+'"><b>가격 여유:</b> '+esc(message)+'</p><p>'+esc(levelType)+' '+level+' ('+esc(frameNames[c.level_frame]||'기준봉')+') · 남은 폭 '+pct(c.room_pct)+' / 예상 왕복 거래비용 '+pct(c.cost_pct)+'.</p>';
   next=warning?(frameNames[c.level_frame]||'기준')+'봉이 끝났을 때 '+level+(up?' 위':' 아래')+'에 있는지, 이후에도 그 가격을 유지하는지 확인해요.':'가격이 '+direction+' 흐름을 유지하는지, 반대 방향으로 바뀌는지 확인해요.';
 }
 const oi=plainOI527(o,o.technical_side);
 return '<div class="plain-summary-527"><p><b style="font-size:1.45em">종합 후보점수 '+n(o.score)+'점 / 100</b></p><p><b>'+esc(status)+'</b></p><p><b>지금 상황:</b> '+esc(situation)+'</p>'+(frames.length?'<p><b>시간별 흐름:</b> '+esc(frames.join(' · '))+'</p>':'')+room+oi+levelSummary533(x)+emaSummary539(x)+reboundPanel535(x)+prior528(x)+(next528(x)||'<p><b>다음 확인:</b> '+esc(next)+'</p>')+'<small>가격 도달과 비용은 가정이며, 점수는 승률이 아니에요. OI는 참고 자료이며 점수에는 더하지 않아요.</small>'+'</div>';
}
function plainPullback527(x){
 const w=x.pullback_watch_523||{};
 if(!watch523(x))return '';
 const n=v=>Number.isFinite(v)?v.toLocaleString('en-US',{maximumSignificantDigits:9}):'미확인';
 const confirmed=w.status==='PULLBACK_REBOUND';
 if(![w.zone_low,w.zone_high,w.rebound_reference,w.invalidation_reference].every(Number.isFinite)||w.zone_low>w.zone_high)return pullback523(x);
 const body=confirmed?'가격이 눌렸다가 최근 봉에서 반등 기준을 넘어 마감했어요.':'상승 흐름 중 가격이 잠시 내려와 지지 가격대에 가까워졌어요.';
 return '<div class="position-alert" style="background:#123e3a;border-color:#31736b;color:#bbf7df"><b>'+(confirmed?'눌림목 반등 확인 · 관찰 후보':'눌림목 형성 · 반등 대기')+'</b><p>'+body+'</p><p>살펴볼 가격대 '+n(w.zone_low)+' ~ '+n(w.zone_high)+' USDT. '+(confirmed?'반등이 유지되는지':'봉이 끝날 때 '+n(w.rebound_reference)+' 위에 있는지')+' 확인하고, '+n(w.invalidation_reference)+' 아래에서 마감하면 이 반등 후보는 더 이상 유효하지 않아요.</p><small>추가 상승이나 수익을 보장하지 않아요.</small></div>';
}

function summaryAudit521(x){
 const a=x.summary_audit_521||{}, state=a.status, side=a.technical_side;
 const sideKo=side==='LONG'?'롱':side==='SHORT'?'숏':'중립';
 const tfKo={UP:'상승',DOWN:'하락',NEUTRAL:'중립',UNAVAILABLE:'미확인'};
 const lab={EMA:'EMA',MACD:'MACD',RSI:'RSI·다이버전스',VOLUME:'거래량',TRENDLINE:'추세선',FUNDING:'펀딩',OI:'OI',OTHER:'기타'};
 const checks=a.checks||[], reasons=a.reasons||[], tr=a.timeframes||[];
 const b=a.score_breakdown?.[side], families=b?.families||[];
 const score=Number.isFinite(a.technical_score)?a.technical_score+'점':'미확인';
 const color=state==='REVIEW_ONLY'?'':'warning';
 const title=state==='REVIEW_ONLY'?'기존 진입 조건 통과 · 수동 검토':state==='WAIT'?'진입 대기 · 점수와 별도':'진입 대기 · 종합 판단 검증 불가';
 const math=b?'기본 50'+families.map(z=>' + '+(lab[z.family]||'기타')+' '+Number(z.points)).join('')+' = '+Number(b.raw_score)+'점'+(b.capped_points?' (100점 상한)':''):'가산 근거 확인 불가';
 const missing=(a.missing_flow||[]).join(' · ');
 const frame=tr.map(f=>f.timeframe+' '+(tfKo[f.direction]||'미확인')+(f.verified?'':' (데이터 미검증)')).join(' · ');
 const reasonsHtml=reasons.length?'<p class="warning"><b>대기 사유:</b> '+reasons.slice(0,3).map(esc).join(' · ')+'</p>':'';
 const more=reasons.length>3?'<details><summary>나머지 검증 사유 ('+Number(reasons.length-3)+')</summary><p>'+reasons.slice(3).map(esc).join(' · ')+'</p></details>':'';
 const prior=opportunityPanel525(x)+'<p class="muted"><b>기존 기술적 '+sideKo+' 방향 점수 참고: '+esc(score)+'</b></p>'
  +reasonsHtml+'<details><summary>기존 기술적 점수 구성</summary><p>'+esc(math)+'</p><p class="muted">지표 일치 점수 (승률 아님). 동일 계열 가산은 독립적인 확인이 아닙니다.</p></details>'
  +(frame?'<p><b>기준봉 추세:</b> '+esc(frame)+'</p>':'')
  +(state==='REVIEW_ONLY'?'<p>비용 가정 반영 1차 손익비 '+esc(Number.isFinite(a.rr1_net_estimate)?a.rr1_net_estimate+'R':'미확인')+' · 실시간 체결·청산 위험은 별도</p>':'')
  +(a.oi_in_score===false?'<p class="muted">현재 OI는 기술적 점수에 미반영 · 파동 및 수급 자료는 별도 참고.</p>':'')
  +(missing?'<p class="muted">'+esc(missing)+'</p>':'')
  +more+'<details><summary>기존 진입 조건별 확인</summary>'+checks.map(c=>'<p>'+esc(c.label_ko)+' · '+({PASS:'통과',FAIL:'미통과',PENDING:'판정 대기',UNKNOWN:'미확인'}[c.status]||'미확인')+(c.status!=='PASS'&&c.reason?' — '+esc(c.reason):'')+'</p>').join('')+'</details>';
 const plain=plainPanel527(x,a);
 return '<div class="section"><h3>바당의 쉬운 판단</h3>'+chaseAlert522(a)+(plain?plainPullback527(x)+plain+'<details><summary>세부 수치와 분석 근거 보기</summary>'+pullback523(x)+prior+'</details>':pullback523(x)+prior)+easyTerms533()+'</div>';
}
function render(x){
  const side=x.technical_side;
  const ready=ready524(x);
  const plan=(ready?x.decision_427?.plan:x.technical_plan)||{};
  const frames=x.mode==='swing'?['1H','4H','1D']:['15m','30m','1H'];
  const quality=x.data_quality||{};
  const levels=frames.map(tf=>{
    const f=x.structure_427?.[tf]||{};
    const support=f.support_levels||[], resistance=f.resistance_levels||[];
    return tf+' · 지지 '+support.map(v=>fmt(v,8)).join(' → ')+' · 저항 '+resistance.map(v=>fmt(v,8)).join(' → ');
  }).map(esc).join('<br>');
  const caveats=(x.data_caveats||[]).map(esc).join(' · ');
  const checks=ready?[]:entryCheckDetails(x);
  const trendSummary=frames.map(tf=>tf+' '+({UP:'상승',DOWN:'하락',NEUTRAL:'중립'}[x.timeframe_trends?.[tf]]||'미확인')).join(' · ');
  const scoreSummary='롱 '+fmt(x.long_score,0)+'점 / 숏 '+fmt(x.short_score,0)+'점';
  return `<article class="card"><div class="head"><span class="coin">${esc(x.symbol)} · ${x.mode==='swing'?'스윙':'단타'}</span><span class="badge ${ready?side:'WAIT'}">${side==='LONG'?'롱':side==='SHORT'?'숏':'방향 미확인'} 후보 ${Number.isFinite(opportunity525(x)?.score??combined524(x)?.score)?fmt(opportunity525(x)?.score??combined524(x)?.score,0)+'점':'미확인'}</span></div>
  ${summaryAudit521(x)}${swingContext555(x)}
  <div class="metric">
  <p class="sub"><b>시간봉 추세:</b> ${esc(trendSummary)}</p><p class="sub"><b>기술적 근거:</b> ${esc(scoreSummary)} · RSI ${fmt(x.rsi,2)} · 거래량 비율 ${fmt(x.volume_ratio,2)}배</p><p class="sub muted">점수는 승률이 아니며 RSI·거래량만으로 반전이 확정되지 않습니다.</p>
  ${directOi(x)}<p class="sub flow">${esc(flowStatus(x))}</p>
  <p class="sub">확정봉 ${quality.candles==='VERIFIED'?'검증 통과':'점검 필요'} · ${caveats} · 검증된 승률 자료 없음</p>
  <p class="sub">${esc(divergenceText(x))}</p><p class="sub">${levels}</p></div>
  <div class="grid">${metric(ready?'검증된 진입 기준가':'기술적 참고 진입가',fmt(plan.entry,8))}
  ${metric('손절 기준',fmt(plan.stop,8))}${metric('1차 목표',fmt(plan.tp1,8))}
  ${metric('2차 목표',fmt(plan.tp2,8))}${metric(ready?'1차 순손익비':'1차 가격 손익비',fmt(ready?plan.rr1_net_estimate:plan.rr1_gross,2)+'R')}
  ${metric('확정봉 분석 기준가',fmt(x.analysis_reference_price,8))}</div>
  <details class="detail"><summary>분석 원본 상세 보기</summary><pre>${esc(JSON.stringify(x,null,2))}</pre></details></article>`;
}
async function load(next=false,symbol=''){
  if(busy)return;
  busy=true;
  const button=$('load'),nextButton=$('next'),mode=$('mode');
  const symbolInput=$('symbol'),searchButton=$('search-button');
  button.disabled=true;
  nextButton.disabled=true;
  mode.disabled=true;
  symbolInput.disabled=true;
  searchButton.disabled=true;
  const at=next?nextOffset:0;
  $('research').replaceChildren();$('top-targets').replaceChildren();
  $('status').textContent='거래소 데이터를 조회 중이야. 종목당 여러 API 요청으로 시간이 걸릴 수 있어…';
  const ctl=new AbortController();
  const timer=setTimeout(()=>ctl.abort(),110000);
  try{
    const query=new URLSearchParams({mode:mode.value,offset:at});
    if(symbol)query.set('symbol',symbol);
    const response=await fetch('/api/v13-scan?'+query,{cache:'no-store',signal:ctl.signal});
    if(!response.ok)throw new Error(`서버 HTTP ${response.status}`);
    const data=await response.json();
    if(data.error)throw new Error(data.error);
    const analyzed=Array.isArray(data.results)?data.results:[];
    const candidates=new Set((data.technical_candidates||[]).map(x=>x.symbol));
    const rows=analyzed.filter(x=>candidates.has(x.symbol)||watch523(x)||priority525(x));
    nextOffset=data.next_offset;
    $('total').textContent=analyzed.length;
    $('long').textContent=rows.filter(x=>x.technical_side==='LONG').length;
    $('short').textContent=rows.filter(x=>x.technical_side==='SHORT').length;
    const visible=(symbol?analyzed:rows).slice().sort((a,b)=>(opportunity525(b)?.score??combined524(b)?.score??-1)-(opportunity525(a)?.score??combined524(a)?.score??-1));
    $('cards').innerHTML=visible.length?visible.map(render).join(''):'<div class="panel empty muted">이 종목에는 기술적 후보 또는 눌림목 관찰 후보가 없습니다.</div>';
    const fold=(label,html)=>html?'<details class="panel" style="margin:8px 0"><summary style="cursor:pointer;font-weight:700;padding:8px 0">'+esc(label)+'</summary>'+html+'</details>':'';
    $('top-targets').innerHTML=analyzed.map(x=>fold(x.symbol+' · 가까운 지지·저항 (100점)',nearbyLevels(x))+fold(x.symbol+' · 주요 지지·저항 및 목표가',topTargets(x))).join('');
    $('research').innerHTML=analyzed.map(x=>fold(x.symbol+' · 세부 파동 및 기술적 근거',renderResearch(x))).join('');
    $('range').textContent=symbol?'개별 종목 '+symbol:'전체 '+fmt(data.total,0)+'종목 중 '+Math.min(at+1,data.total)+'번째';
    const errors=Array.isArray(data.errors)?data.errors:[];
    $('status').textContent=`${analyzed.length}종목 조회 완료${errors.length?` · 오류 ${errors.length}건`:''}`;
    if(errors.length){
      $('status').textContent+=' · '+errors.map(e=>`${e.symbol}: ${e.error}`).join(' / ').slice(0,220);
    }
    $('updated').textContent='마지막 조회: '+new Date().toLocaleString('ko-KR');
    nextButton.disabled=Boolean(symbol)||!(data.next_offset<data.total);
  }catch(e){
    const message=ctl.signal.aborted?'응답 대기 시간이 길어졌어요. 새로고침으로 다시 시도해 주세요.':e.message;
    $('status').innerHTML=`<span class="error">조회 실패: ${esc(message)}</span>`;
    $('cards').innerHTML='<div class="panel empty muted">새 조회 결과가 없어요.</div>';
    nextButton.disabled=true;
  }finally{
    clearTimeout(timer);
    busy=false;
    button.disabled=false;
    mode.disabled=false;
    symbolInput.disabled=false;
    searchButton.disabled=false;
  }
}
$('load').addEventListener('click',()=>load(false));$('next').addEventListener('click',()=>load(true));$('mode').addEventListener('change',()=>{$('cards').innerHTML='<div class="panel empty muted">모드가 바뀌었어. 분석 새로고침을 눌러줘.</div>';$('research').replaceChildren();$('top-targets').replaceChildren();$('next').disabled=true;nextOffset=0});
$('search').addEventListener('submit',event=>{
  event.preventDefault();
  const entered=$('symbol').value.trim().toUpperCase();
  if(!entered)return;
  load(false, entered.endsWith('USDT')?entered:entered+'USDT');
});
</script></body></html>'''

@badang_dashboard.get('/dashboard')
def dashboard():
    return Response(HTML, mimetype='text/html; charset=utf-8', headers={'Cache-Control': 'no-store'})


@badang_dashboard.after_app_request
def compact_analysis_pages_559(response):
    # Presentation only: preserve the pinned analysis app and all API payloads.
    kind = {'home': 'root', 'badang_dashboard.dashboard': 'dashboard'}.get(request.endpoint)
    if kind and response.status_code == 200 and response.mimetype == 'text/html' and not response.direct_passthrough:
        response.set_data(compact_html(response.get_data(as_text=True), kind))
    return response
