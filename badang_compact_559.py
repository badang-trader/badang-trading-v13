"""Presentation-only compact analysis cards for both pages.

Reuse the strict 5.38 rank validator verbatim. No price generation, score,
selection, entry, order or API changes. Transform only the two HTML pages.
"""
CSS = """
<style id="compact-559-css">
.compact-559{margin:12px 0 0;line-height:1.5;min-width:0}
.compact-559 h3{font-size:15px;margin:0 0 6px}
.compact-559 p{margin:4px 0;line-height:1.45}
.compact-559 .compact-status{font-weight:750;font-size:14px;overflow-wrap:anywhere}
.compact-559 .compact-reference{font-size:12px;color:#9baec9;overflow-wrap:anywhere}
.compact-559 .compact-support{margin-top:10px;padding:10px;background:#101b2c;border:1px solid #344961;border-radius:11px}
.compact-559 .compact-support h4{font-size:14px;margin:0 0 5px;color:#eef4ff}
.compact-559 .compact-support p{font-size:12px}
.compact-559 .compact-row{display:grid;grid-template-columns:35px minmax(0,1fr) auto;gap:5px 7px;align-items:baseline;padding:7px 0;border-top:1px solid #303f55}
.compact-559 .compact-row .compact-price{font-weight:750;font-size:14px;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
.compact-559 .compact-row .compact-evidence{grid-column:2/-1;color:#9baec9;font-size:11.5px;overflow-wrap:anywhere}
.compact-559 .compact-row .compact-order{font-size:12px;color:#cdd9ec}
.compact-559 .compact-grade{font-size:11px;font-weight:750;white-space:normal;text-align:right;color:#cdd9ec}
.compact-559 .compact-grade.strong{color:#8df1cc}
.compact-559 .compact-grade.caution{color:#ffd28a}
.compact-559 .compact-note{font-size:11.5px;color:#9baec9;margin-top:7px}
.compact-559 .compact-risk{font-size:12px;color:#ffd28a;font-weight:700}
.coin-detail-559{margin-top:10px;border-top:1px solid #344961;padding-top:8px;min-width:0}
.coin-detail-559>summary{cursor:pointer;font-size:13px;font-weight:750;color:#afd0fc;padding:8px 2px}
.coin-detail-559[open]>summary{color:#eef4ff}
.cards{align-items:start}
@media(max-width:360px){.compact-559 .compact-row{grid-template-columns:29px minmax(0,1fr)}.compact-559 .compact-grade{grid-column:2;text-align:left}.compact-559 .compact-row .compact-evidence{grid-column:2}}
</style>
"""
JS = r"""
// 5.59: display only; same validated rank and existing candidate decision.
function compactEscape559(v){return String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function compactPrice559(v){if(typeof v!=='number'||!Number.isFinite(v)||v<=0)return '미확인';const opts=v>=1000?{maximumFractionDigits:2}:v>=1?{maximumFractionDigits:4}:v>=.01?{maximumFractionDigits:6}:v>=.0001?{maximumFractionDigits:8}:{maximumSignificantDigits:7};return v.toLocaleString('en-US',opts);}
function compactRange559(lo,hi){const a=compactPrice559(lo),b=compactPrice559(hi);return a!==b?a+' ~ '+b:String(lo)+' ~ '+String(hi);}
function compactSupportData559(x){
 const r=levelData538(x);
 if(!r||x.exchange!=='bitget'||!Number.isSafeInteger(x.analysis_as_of_ms))return null;
 const step={'5m':300000,'1H':3600000}[r.reference_frame];
 // Must represent the most recent completed reference candle at this scan.
 if(!step||r.reference_close_ms!==Math.floor(x.analysis_as_of_ms/step)*step)return null;
 if(x.mode==='swing'&&x.analysis_reference_price!==r.reference_price)return null;
 const g=levelGroup538(x,r,'paths','SUPPORT');
 if(!g||!g.zones.length)return null;
 const ranges=new Set();
 for(const z of g.zones){
  const key=z.low+'|'+z.high;if(ranges.has(key))return null;ranges.add(key);
  const actual=Math.max(z.low-r.reference_price,r.reference_price-z.high,0)/r.reference_price*100;
  if(Math.abs(actual-z.distance_pct)>0.0000011)return null;
 }
 return {r,g};
}
function compactSupport559(x){
 const d=compactSupportData559(x),esc=compactEscape559,p=compactPrice559;
 const head='<h4>분할매수 관찰 지지선</h4>';
 if(!d)return '<div class="compact-support">'+head+'<p class="compact-risk">검증된 지지 가격대 확인 불가</p><p>자료 부족 또는 기준 시각 불일치 · 임의 가격 표시하지 않음</p></div>';
 const {r,g}=d,tf={'5m':'5분','15m':'15분','30m':'30분','1H':'1시간','4H':'4시간','1D':'일'};
 const stamp=new Intl.DateTimeFormat('ko-KR',{timeZone:'Asia/Seoul',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(r.reference_close_ms);
 const rows=g.zones.map(z=>{
  const grade=({STRONG:g.best_ordinals.includes(z.ordinal)?(g.tie?'공동 최강':'가장 강한 지지'):'강한 지지',WATCH:'주목',BASIC:'일반',LIMITED:'근거 적음',RECHECK:'이탈 재확인',CONTACT:'접촉 중',WRONG_SIDE:'이미 이탈'})[z.grade]||'미확인';
  const good=z.grade==='STRONG',caution=['RECHECK','CONTACT','WRONG_SIDE','LIMITED'].includes(z.grade);
  const distance=z.distance_pct<.01&&z.distance_pct>0?'0.01% 미만':z.distance_pct.toFixed(2)+'%';
  const overlap=g.zones.some(q=>q.ordinal!==z.ordinal&&Math.max(q.low,z.low)<=Math.min(q.high,z.high));
  const known=z.pivot_frames.length?z.pivot_frames.map(t=>tf[t]+'봉').join('·')+' 저점':'저점 근거 부족';
  const hits=z.max_separate_reactions?tf[z.reaction_count_frame]+'봉 반응 '+z.max_separate_reactions+'회':'별도 반응 없음';
  return '<div class="compact-row"><span class="compact-order">'+z.ordinal+'차</span><span class="compact-price">'+esc(compactRange559(z.low,z.high))+'</span><span class="compact-grade '+(good?'strong':caution?'caution':'')+'">'+esc(grade)+'</span><span class="compact-evidence">'+esc(known+' · '+hits+' · 거리 '+distance)+(overlap?' · 다른 가격대와 겹침':'')+'</span></div>';
 }).join('');
 const strong=g.has_strong?'':'<p class="compact-risk">강한 지지 근거 미확인</p>';
 const n=g.zones.length<3?'<p class="compact-note">나머지 차수는 확인된 가격대 없음</p>':'';
 const coverage=r.complete_coverage?'':'<p class="compact-risk">일부 시간봉 자료 부족 · 강한 지지로 판정하지 않음</p>';
 return '<div class="compact-support">'+head+'<p class="compact-reference">USDT · '+esc(tf[r.reference_frame])+'봉 '+esc(stamp)+' 마감 · 기준 '+esc(p(r.reference_price))+'</p>'+strong+coverage+rows+n+'<p class="compact-note">'+esc(tf[r.reference_frame])+'봉이 구간 하단 아래 마감하면 해당 지지 근거 재검토. 가격은 표시용 반올림 · 차수는 가격대 순서 · 강도는 과거 근거로 매수 신호가 아니에요.</p></div>';
}
function compactSummary559(x){
 const ready=ready524(x),c=combined524(x),a=x.summary_audit_521||{},loc=a.price_location_522||{},esc=compactEscape559;
 const t=x.mode==='swing'?['1H','4H','1D']:['15m','30m','1H'];
 const tr=t.map(tf=>tf+' '+({UP:'↑ 상승',DOWN:'↓ 하락',NEUTRAL:'중립',FLAT:'횡보',SIDEWAYS:'횡보'}[x.timeframe_trends?.[tf]]||'미확인')).join(' · ');
 const issue=x.data_quality_warning_411||x.direction_conflict_416||x.direction_conflict_415||(Array.isArray(a.reasons)?a.reasons[0]:null);
 const warning=({CHASE_LONG:'추격 롱 주의',CHASE_SHORT:'추격 숏 주의',RANGE_OUTSIDE:'범위 이탈 · 돌파 확인 필요'})[loc.status];
 const side=x.technical_side==='LONG'?'롱 우세':x.technical_side==='SHORT'?'숏 우세':'방향 미확인';
 const realScore=Number.isInteger(c?.score)?c.score+'점':'미확인';
 return '<section class="compact-559"><h3>종합분석</h3><p class="compact-status">'+esc(ready?'수동 진입 검토 가능':'진입 대기')+' · '+esc(side)+' · 종합 '+esc(realScore)+'</p><p class="compact-reference">확정봉 '+esc(compactPrice559(x.analysis_reference_price))+' USDT · '+esc(tr)+'</p>'+(warning?'<p class="compact-risk">'+esc(warning)+'</p>':'')+(!ready&&issue?'<p class="compact-reference">'+esc(String(issue).slice(0,170))+'</p>':'')+compactSupport559(x)+'</section>';
}
function compactOpenKeys559(container){
 return new Set(Array.from(container?.querySelectorAll?.('details.coin-detail-559[open]')||[],d=>d.dataset.coinKey));
}
function compactRestore559(container,keys){
 for(const d of container?.querySelectorAll?.('details.coin-detail-559')||[]){if(keys.has(d.dataset.coinKey))d.open=true;}
}
"""

def replace_once(html,old,new):
    if html.count(old)!=1:raise ValueError('5.59 HTML anchor mismatch: '+old[:70])
    return html.replace(old,new,1)

def compact_html(html,kind):
    if 'id="compact-559-css"' in html:return html
    html=replace_once(html,'</head>',CSS+'</head>')
    html=replace_once(html,'\nfunction levelSummary538(x){','\n'+JS+'\nfunction levelSummary538(x){')
    if kind=='root':
        html=replace_once(html,'</div>${summaryAudit521(x)}${swingContext555(x)}','</div>${compactSummary559(x)}<details class="coin-detail-559" data-coin-key="${e(x.mode)}:${e(x.symbol)}"><summary>상세 분석 펼치기</summary>${summaryAudit521(x)}${swingContext555(x)}')
        html=replace_once(html,'</div></details></article>`;','</div></details></details></article>`;')
        html=replace_once(html,"$('results').innerHTML=list.length?","const open559=compactOpenKeys559($('results'));$('results').innerHTML=list.length?")
        html=replace_once(html,"$('count').textContent=items.length;","compactRestore559($('results'),open559);$('count').textContent=items.length;")
    elif kind=='dashboard':
        html=replace_once(html,'${summaryAudit521(x)}${swingContext555(x)}','${compactSummary559(x)}<details class="coin-detail-559" data-coin-key="${esc(x.mode)}:${esc(x.symbol)}"><summary>상세 분석 펼치기</summary>${summaryAudit521(x)}${swingContext555(x)}')
        html=replace_once(html,'</pre></details></article>`;','</pre></details><details><summary>가까운 지지·저항 및 목표가</summary>${nearbyLevels(x)}${topTargets(x)}</details><details><summary>세부 파동 및 기술적 근거</summary>${renderResearch(x)}</details></details></article>`;')
        # Next-symbol navigation keeps prior candidates visible; a new query or
        # mode resets the list. Existing candidate filter is unchanged.
        html=replace_once(html,'let nextOffset=0,busy=false;', 'let nextOffset=0,busy=false,scanned559=[],visible559=[];')
        html=replace_once(html,"const at=next?nextOffset:0;","const at=next?nextOffset:0;\n  if(!next){scanned559=[];visible559=[];}")
        html=replace_once(html,"$('total').textContent=analyzed.length;\n    $('long').textContent=rows.filter(x=>x.technical_side==='LONG').length;\n    $('short').textContent=rows.filter(x=>x.technical_side==='SHORT').length;\n    const visible=(symbol?analyzed:rows).slice().sort", """const merge559=(old,added)=>Array.from(new Map([...old,...added].map(x=>[x.mode+':'+x.symbol,x])).values());
    scanned559=merge559(scanned559,analyzed);visible559=merge559(visible559,symbol?analyzed:rows);
    $('total').textContent=scanned559.length;
    $('long').textContent=visible559.filter(x=>x.technical_side==='LONG').length;
    $('short').textContent=visible559.filter(x=>x.technical_side==='SHORT').length;
    const visible=visible559.slice().sort""")
        html=replace_once(html,"$('cards').innerHTML=visible.length?","const open559=next?compactOpenKeys559($('cards')):new Set();$('cards').innerHTML=visible.length?")
        first="    const fold=(label,html)=>html?"
        start=html.index(first);end=html.index("    $('range').textContent=",start)
        html=html[:start]+"    compactRestore559($('cards'),open559);\n"+html[end:]
        html=replace_once(html,"${analyzed.length}종목 조회 완료", "${scanned559.length}종목 누적 조회 완료")
        html=replace_once(html,"$('cards').innerHTML='<div class=\"panel empty muted\">새 조회 결과가 없어요.</div>';","if(!next)$('cards').innerHTML='<div class=\"panel empty muted\">새 조회 결과가 없어요.</div>';")
        html=replace_once(html,"$('next').disabled=true;nextOffset=0","$('next').disabled=true;nextOffset=0;scanned559=[];visible559=[]")
    else:raise ValueError('unknown page')
    return html
