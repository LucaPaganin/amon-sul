// Logica condivisa delle pagine. Ogni pagina ha <body data-page="..."> e un <main id="app">.
const PAGES=[['index.html','Panoramica'],['google.html','Prezzi Google'],['calendario.html','Calendario'],
  ['travelpayouts.html','Travelpayouts'],['stato.html','Stato e alert']];
const COL=['--c1','--c2','--c3','--c4','--c5'];
const css=n=>getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const $=id=>document.getElementById(id);
const eur=v=>v==null?'–':Math.round(v)+' €';
const CABIN={economy:'Economy',premium_economy:'Premium economy'};
const charts={};
function draw(id,cfg){charts[id]&&charts[id].destroy();charts[id]=new Chart($(id),cfg)}
function chartOpts(xTitle){const ax=t=>({title:{display:!!t,text:t,color:css('--mut')},ticks:{color:css('--mut')},grid:{color:css('--line')}});
  return{responsive:true,maintainAspectRatio:false,interaction:{mode:'nearest',intersect:false},
    plugins:{legend:{labels:{color:css('--fg')}},tooltip:{callbacks:{label:c=>`${c.dataset.label}: ${eur(c.parsed.y)}`,afterLabel:c=>itinLine(c.dataset.meta&&c.dataset.meta[c.dataIndex])}}},
    scales:{x:ax(xTitle),y:ax('€ a persona')}}}
function nav(){const cur=location.pathname.split('/').pop()||'index.html';
  $('nav').innerHTML=PAGES.map(([h,t])=>`<a href="${h}"${h===cur?' aria-current="page"':''}>${t}</a>`).join('')}
const opts=(a,sel)=>a.map(([v,t])=>`<option value="${v}"${v===sel?' selected':''}>${t}</option>`).join('');

const EXPLAIN={
overview:['Le card mostrano anche gli scali (dove, quanto dura l\'attesa) e la durata del viaggio di andata, la variazione rispetto alla prima rilevazione e il minimo storico, cioè il prezzo più basso visto finora.','Scali e durata sono del volo di andata: il prezzo è andata e ritorno, ma il volo di ritorno non è nei dati.','Sotto trovi quante ricerche sono state fatte e quali combinazioni di date (P1, P2, P3) sono già attive.'],
google:['Ogni linea è una variante del pannello (origine, classe, numero di passeggeri) per una combinazione di date.','Asse orizzontale: il giorno in cui è stato raccolto il prezzo (oppure i giorni mancanti alla partenza). Con un solo giorno di raccolta vedi solo dei punti.','Una combinazione compare solo quando Google vende già la data di ritorno (circa 330 giorni prima).'],
calendario:['Ogni riga è una data di partenza (una ogni {step} giorni), ogni colonna un giorno di raccolta. Il numero è il miglior prezzo a persona in economy.','Colore più scuro = più caro. Le celle vuote sono date non ancora in vendita su Google.'],
travelpayouts:['Prezzi in cache di Aviasales: sono un secondo parere gratuito e NON si confrontano con quelli di Google Flights, per questo le linee sono tratteggiate e separate.'],
stato:['Se la raccolta funziona: ricerche riuscite, senza risultati, saltate (normali) ed errori veri.','Più sotto gli ultimi errori e gli alert inviati su Telegram.']};
function explain(page,D){const e=EXPLAIN[page];if(!e)return;
  $('app').insertAdjacentHTML('beforeend',`<div class="card explain"><b>Cosa vedi qui</b><ul>${e.map(t=>`<li>${t.replace('{step}',D.summary.sweep.step_days)}</li>`).join('')}</ul></div>`)}
const pl=(n,one,many)=>`${n} ${n===1?one:many}`;
const hm=m=>m==null?'–':m<60?`${m} min`:`${Math.floor(m/60)} h${m%60?' '+String(m%60).padStart(2,'0')+' min':''}`;
function stopsText(i){if(!i)return'';
  const t=i.stops===0?'<b>Volo diretto</b>':i.layovers_min.map((m,k)=>`scalo a <b>${i.layover_airports[k]||'?'}</b> di ${hm(m)}`).join(', ');
  return `<br>Andata: ${t}${i.duration_min?` · durata andata ${hm(i.duration_min)} (scali inclusi)`:''}`}
const sig=pts=>JSON.stringify(pts.map(p=>[p.collected,p.price,(p.itinerary||{}).flights]));  // unisce le linee solo se prezzo E voli coincidono
function itinLine(i){if(!i)return'';
  const sc=i.stops===0?'diretto':i.layovers_min.map((m,k)=>`scalo ${i.layover_airports[k]||'?'} ${hm(m)}`).join(', ');
  return [(i.flights||[]).join(' + '),sc].filter(Boolean).join(' · ')}
const CITY={ICN:'Seoul',PVG:'Shanghai'};
const route=x=>x.destination&&x.destination!=='ICN'?`${x.origin}→${x.destination}`:x.origin;
const fmtDate=d=>d.split('-').reverse().join('/');

const VIEWS={
overview(D){
  const o=D.overview;
  if(!o.length){$('app').insertAdjacentHTML('beforeend','<div class="card empty">Ancora nessun dato raccolto.</div>');return}
  $('app').insertAdjacentHTML('beforeend','<div class="cards">'+o.map(x=>{
    const d=x.current-x.first,pct=x.first?Math.round(d/x.first*100):0;
    const tr=x.n_points<2?'prima rilevazione':`<span class="${d>0?'up':'down'}">${d>0?'+':''}${pct}%</span> dalla prima rilevazione (${eur(x.first)})`;
    return `<div class="card"><div class="mut">${x.origin} → ${CITY[x.destination]||'Seoul'} · ${CABIN[x.cabin]||x.cabin}</div>
      <div class="big">${eur(x.current)}</div><div class="mut">a persona, andata e ritorno</div>
      <p>Partenza ${fmtDate(x.departure)}, ritorno ${fmtDate(x.return)}${stopsText(x.itinerary)}<br>${tr}<br>Minimo storico: <b>${eur(x.min)}</b></p></div>`}).join('')+'</div>');
  const S=D.summary,c=S.searches;
  $('app').insertAdjacentHTML('beforeend',`<div class="card"><b>Ricerche fatte</b>
    <p class="note">In ${pl(S.collection_days,'giorno','giorni')} di raccolta: <b>${c.planned}</b> ricerche pianificate.
    <b>${c.launched}</b> sono state lanciate su Google Flights: ${c.ok} con un prezzo, ${c.empty} senza voli, ${pl(c.error,'in errore','in errore')}.
    Le altre <b>${c.horizon}</b> sono state saltate perché la data è oltre l'orizzonte di Google (non ancora in vendita) o la partenza è già passata: è normale.
    Il pannello ha ${S.slots.length} combinazioni di date × ${S.panel_variants} varianti; lo sweep ${S.sweep.dates} date di partenza (una ogni ${pl(S.sweep.step_days,'giorno','giorni')}) × ${S.sweep.origins.join(' e ')}.</p></div>
    <div class="card"><b>Combinazioni di date del pannello</b>
    <p class="note">Ognuna è una partenza fissa con ritorno dopo lo stesso numero di giorni. Si attiva quando Google vende la data di ritorno.</p>
    <div class="wrap"><table><tr><th>Codice</th><th>Partenza → ritorno</th><th>Stato</th></tr>`+
    S.slots.map(x=>`<tr><td>${x.slot}</td><td>${fmtDate(x.departure)} → ${fmtDate(x.return)}</td><td>${x.active?`<span class="down">attiva</span> dal ${fmtDate(x.first_ok)}`:`da circa il ${fmtDate(x.available_from)}`}</td></tr>`).join('')+'</table></div></div>');
  $('app').insertAdjacentHTML('beforeend',`<p class="note">Per ogni origine e classe è mostrata la combinazione di date oggi più economica del pannello (itinerari con filtri applicati). Ultimo dato: ${fmtDate(o.map(x=>x.last_collected).sort().pop())}. Il dettaglio è nelle altre pagine.</p>`);
},
google(D){
  // prima gli slot ancora in raccolta (ordine di config), poi quelli storici
  const on=D.summary.slots.map(x=>x.slot),all=[...new Set(D.panel.map(s=>s.slot))];
  const slots=[...on.filter(s=>all.includes(s)),...all.filter(s=>!on.includes(s))],cabins=[...new Set(D.panel.map(s=>s.cabin))];
  if(!slots.length){$('app').insertAdjacentHTML('beforeend','<div class="card empty">Nessun dato del pannello.</div>');return}
  const slotName=s=>{const e=D.panel.find(p=>p.slot===s);return[s,`${s} · ${e.departure} → ${e.return}${on.includes(s)?'':' (storico)'}`]};
  $('app').insertAdjacentHTML('beforeend',`<div class="card"><div class="row">
    <label>Partenza <select id="slot">${opts(slots.map(slotName))}</select></label>
    <label>Classe <select id="cabin">${opts(cabins.map(c=>[c,CABIN[c]||c]))}</select></label>
    <span><button id="xc" class="on">per data di raccolta</button> <button id="xd">per giorni alla partenza</button></span></div>
    <div class="chart"><canvas id="panel"></canvas></div><p class="note" id="pn"></p></div>`);
  let rev=false;
  const go=()=>{
    const raw=D.panel.filter(s=>s.slot===$('slot').value&&s.cabin===$('cabin').value);
    // 1 e 2 passeggeri con prezzi a persona identici: una linea sola
    const ser=[];
    for(const s of raw){const same=ser.find(t=>t.origin===s.origin&&t.destination===s.destination&&sig(t.points)===sig(s.points));
      if(same)same.pax.push(s.adults);else ser.push({...s,pax:[s.adults]})}
    ser.forEach(s=>s.label=`${route(s)} ${CABIN[s.cabin]||s.cabin} · ${s.pax.sort().join(' e ')} pax`);
    const key=p=>rev?p.dtd:p.collected;
    const labels=[...new Set(ser.flatMap(s=>s.points.map(key)))].sort((a,b)=>rev?b-a:(a<b?-1:1));
    const ds=ser.map((s,i)=>({label:s.label,borderColor:css(COL[i%5]),backgroundColor:css(COL[i%5]),tension:0,spanGaps:true,pointRadius:3,
      data:labels.map(l=>{const p=s.points.find(p=>key(p)===l);return p?p.price:null}),
      meta:labels.map(l=>{const p=s.points.find(p=>key(p)===l);return p&&p.itinerary})}));
    $('pn').textContent=ser.length?`1 e 2 passeggeri sono ricerche separate: il prezzo a persona può cambiare, anche con itinerari diversi (tocca o passa il mouse su un punto per vederlo). Se prezzo e voli coincidono sono mostrati in una linea sola. ${pl(ser[0].points.length,'rilevazione','rilevazioni')} finora.`:'Nessuna serie per questa scelta.';
    draw('panel',{type:'line',data:{labels,datasets:ds},options:chartOpts(rev?'giorni alla partenza':'data di raccolta')})};
  $('slot').onchange=$('cabin').onchange=go;
  for(const [id,r] of [['xc',false],['xd',true]])$(id).onclick=()=>{rev=r;$('xc').classList.toggle('on',!r);$('xd').classList.toggle('on',r);go()};
  go();
},
calendario(D){
  const os=Object.keys(D.sweep);
  if(!os.length){$('app').insertAdjacentHTML('beforeend','<div class="card empty">Nessun dato di sweep ancora.</div>');return}
  $('app').insertAdjacentHTML('beforeend',`<div class="card"><div class="row"><label>Origine <select id="orig">${opts(os.map(o=>[o,o]))}</select></label></div>
    <div class="wrap" id="heat"></div><div class="legend">più economico <i></i> più caro</div></div>`);
  const go=()=>{const h=D.sweep[$('orig').value];
    const all=h.cells.flat().filter(v=>v!=null),mn=Math.min(...all),mx=Math.max(...all);
    const col=v=>v==null?'':`background:color-mix(in srgb,${css('--c1')} ${Math.round(8+(v-mn)/Math.max(1,mx-mn)*70)}%,transparent)`;
    $('heat').innerHTML='<table class="heat"><tr><th>partenza ↓ · raccolta →</th>'+h.collected.map(c=>`<th>${c.slice(5)}</th>`).join('')+'</tr>'+
      h.departures.map((d,i)=>`<tr><th>${d}</th>`+h.cells[i].map(v=>`<td style="${col(v)}">${v==null?'':Math.round(v)}</td>`).join('')+'</tr>').join('')+'</table>'};
  $('orig').onchange=go;go();
},
travelpayouts(D){
  const t=D.travelpayouts;
  const ctl=D.travelpayouts_control||[];
  const control=()=>$('app').insertAdjacentHTML('beforeend',`<h2>Rotte di controllo</h2>
    <p class="lead">Servono solo a verificare che la raccolta riceva prezzi veri (mesi vicini, codici città): non entrano nei grafici sopra né negli alert. Se la data di ritorno manca il prezzo può essere di sola andata.</p>
    <div class="card">${ctl.length?`<div class="wrap"><table><tr><th>Rotta</th><th>Partenza</th><th>Ritorno</th><th class="n">Prezzo</th><th>Compagnia</th><th class="n">Scali</th><th class="n">Rilevato</th></tr>${ctl.map(c=>`<tr><td>${c.origin} → ${c.destination}</td><td>${c.departure}</td><td>${c.return||'–'}</td><td class="n">${eur(c.price)}</td><td>${c.airline||'–'}</td><td class="n">${c.transfers===''?'–':c.transfers}</td><td class="n">${c.collected}</td></tr>`).join('')}</table></div>`:'<div class="empty">Nessun prezzo per le rotte di controllo ancora raccolto.</div>'}</div>`);
  if(!t.some(s=>s.points.length)){$('app').insertAdjacentHTML('beforeend','<div class="card empty">Nessun dato Travelpayouts per le rotte MXP/GOA → ICN: la cache di Aviasales ha pochi prezzi per date così lontane. La raccolta continua ogni giorno.</div>');control();return}
  const os=[...new Set(t.map(s=>s.origin))];
  $('app').insertAdjacentHTML('beforeend',`<div class="card"><div class="row"><label>Origine <select id="orig">${opts(os.map(o=>[o,o]))}</select></label></div>
    <div class="chart"><canvas id="tp"></canvas></div></div><div class="card"><b>Prezzo più recente</b><div class="wrap"><table id="tb"></table></div></div>`);
  const go=()=>{
    const ser=t.filter(s=>s.origin===$('orig').value&&s.points.length).sort((a,b)=>a.points.at(-1).price-b.points.at(-1).price);
    const lab=[...new Set(ser.flatMap(s=>s.points.map(p=>p.collected)))].sort();
    draw('tp',{type:'line',data:{labels:lab,datasets:ser.slice(0,6).map((s,i)=>({label:`${s.departure} → ${s.return}`,borderDash:[6,4],borderColor:css(COL[i%5]),
      backgroundColor:css(COL[i%5]),pointRadius:2,spanGaps:true,data:lab.map(l=>{const p=s.points.find(p=>p.collected===l);return p?p.price:null})}))},options:chartOpts('data di raccolta')});
    $('tb').innerHTML='<tr><th>Partenza</th><th>Ritorno</th><th class="n">Prezzo</th><th class="n">Rilevato</th></tr>'+
      ser.map(s=>{const p=s.points.at(-1);return `<tr><td>${s.departure}</td><td>${s.return}</td><td class="n">${eur(p.price)}</td><td class="n">${p.collected}</td></tr>`}).join('')};
  $('orig').onchange=go;go();
  control();
},
stato(D){
  const S=D.status,tbl=(rows,head,fn)=>rows.length?`<div class="wrap"><table><tr>${head.map(h=>`<th>${h}</th>`).join('')}</tr>${rows.map(fn).join('')}</table></div>`:'<div class="empty">Niente da mostrare.</div>';
  const kind={panel:'Pannello',sweep:'Sweep'};
  $('app').insertAdjacentHTML('beforeend',
   `<div class="card"><b>Raccolta Google Flights</b><p class="note">Ricerche per giorno. «Saltate» = data oltre il limite di vendita di Google (circa 330 giorni, si risolve da solo) o partenza già passata: è normale. Solo gli errori sono un problema.</p>${tbl(S.google_days,['Giorno','Tipo','Ok','Nessun volo','Saltate','Errori'],d=>`<tr><td>${d.date}</td><td>${kind[d.kind]||d.kind}</td><td>${d.ok}</td><td>${d.empty}</td><td>${d.horizon}</td><td>${d.error?`<span class="up">${d.error}</span>`:0}</td></tr>`)}</div>
    <div class="card"><b>Raccolta Travelpayouts</b>${tbl(S.travelpayouts_days,['Giorno','Ok','Nessuna offerta','Errori'],d=>`<tr><td>${d.date}</td><td>${d.ok}</td><td>${d.empty}</td><td>${d.error}</td></tr>`)}</div>
    <div class="card"><b>Ultimi errori</b><p class="note">Solo errori veri, escluse le ricerche saltate.</p>${tbl(S.errors,['Quando','Tipo','Origine','Partenza','Errore'],e=>`<tr><td>${e.at}</td><td>${kind[e.kind]||e.kind}</td><td>${e.origin}</td><td>${e.departure}</td><td>${e.error}</td></tr>`)}</div>
    <div class="card"><b>Alert inviati</b><p class="note">Nuovo minimo di prezzo o raccolta problematica, via Telegram.</p>${tbl(S.alerts,['Quando','Tipo','Chiave','Prezzo'],a=>`<tr><td>${a.sent_at_utc}</td><td>${a.type}</td><td>${a.key}</td><td>${a.price_eur?eur(+a.price_eur):''}</td></tr>`)}</div>`);
}};

nav();
fetch('data.json',{cache:'no-cache'}).then(r=>r.json()).then(D=>{
  $('gen').textContent=`aggiornato ${D.generated_at}`;
  explain(document.body.dataset.page,D);
  VIEWS[document.body.dataset.page](D);
}).catch(e=>$('app').insertAdjacentHTML('beforeend',`<p class="empty">Dati non disponibili (${e}).</p>`));
