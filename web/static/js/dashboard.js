(() => {
  const palette = ['#a78bfa','#c084fc','#22d3ee','#f472b6','#a3e635','#fb923c','#818cf8','#2dd4bf'];
  const $ = (id) => document.getElementById(id);
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const fmt = (v) => Number(v || 0).toLocaleString('en-IN');
  const date = (v) => { const d = new Date(v); return Number.isNaN(d.getTime()) ? '—' : d.toLocaleDateString('en-IN',{day:'2-digit',month:'short',year:'numeric'}); };
  const pill = (v) => `<span class="status-pill status-${esc(String(v).toLowerCase().replaceAll(' ','-'))}">${esc(v)}</span>`;
  const charts = {};
  let page = 1, pages = 1, debounce;
  const options = {responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false},tooltip:{backgroundColor:'#171329',titleColor:'#f5f3ff',bodyColor:'#d8d4e8',borderColor:'#393052',borderWidth:1,padding:12}},scales:{x:{grid:{color:'rgba(167,139,250,.09)'},border:{display:false},ticks:{color:'#9b95b2'}},y:{grid:{color:'rgba(167,139,250,.09)'},border:{display:false},ticks:{color:'#9b95b2'}}}};
  function draw(id, type, data, extra={}) { if(charts[id]) charts[id].destroy(); charts[id]=new Chart($(id),{type,data,options:{...options,...extra}}); return charts[id]; }
  async function loadDashboard() {
    const windowValue=$('analytics-window').value;
    try {
      const res=await fetch(`/api/dashboard?window=${encodeURIComponent(windowValue)}`), d=await res.json(); if(!res.ok)throw Error(d.error);
      $('dashboard-error').classList.add('d-none');
      $('kpi-total').textContent=fmt(d.kpi.total); $('kpi-resolved').textContent=fmt(d.kpi.resolved); $('kpi-pending').textContent=fmt(d.kpi.pending); $('kpi-rate').textContent=d.kpi.resolution_rate; $('kpi-aging').textContent=fmt(d.kpi.backlog_30); $('kpi-wards').textContent=fmt(d.kpi.covered_wards);
      $('scope-label').textContent=windowValue==='all'?'ALL AVAILABLE RECORDS':`LAST ${windowValue.replace('d',' DAYS')}`;
      $('updated-label').textContent=`Synced ${new Date().toLocaleTimeString('en-GB',{hour:'2-digit',minute:'2-digit',second:'2-digit'})}`;
      draw('wardChart','bar',{labels:d.wards.map(x=>x.label),datasets:[{data:d.wards.map(x=>x.value),backgroundColor:d.wards.map((_,i)=>palette[i%palette.length]),borderRadius:5,maxBarThickness:22}]},{indexAxis:'y',onClick:(_,els)=>{if(els.length){$('ward-filter').value=d.wards[els[0].index].id;loadComplaints(1);$('complaints').scrollIntoView({behavior:'smooth'});}},scales:{x:{beginAtZero:true,grid:{color:'rgba(167,139,250,.09)'},ticks:{color:'#9b95b2',precision:0}},y:{grid:{display:false},ticks:{color:'#b9b3cb'}}}});
      const donut=(id,rows,click)=>draw(id,'doughnut',{labels:rows.map(x=>x.label),datasets:[{data:rows.map(x=>x.value),backgroundColor:rows.map((_,i)=>palette[i%palette.length]),borderColor:'#171522',borderWidth:4,hoverOffset:7}]},{cutout:'67%',onClick:(_,els)=>{if(els.length)click(rows[els[0].index]);},plugins:{...options.plugins,legend:{display:true,position:'bottom',labels:{color:'#aaa4be',usePointStyle:true,pointStyle:'circle',padding:15,boxWidth:7,font:{size:10}}}}});
      donut('categoryChart',d.categories,x=>{$('complaint-category-filter').value=x.id;loadComplaints(1);$('complaints').scrollIntoView({behavior:'smooth'});});
      donut('statusChart',d.statuses,x=>{$('status-filter').value=x.id;loadComplaints(1);$('complaints').scrollIntoView({behavior:'smooth'});});
      draw('trendChart','line',{labels:d.monthly.map(x=>x.month),datasets:[{data:d.monthly.map(x=>x.value),borderColor:'#c084fc',backgroundColor:'rgba(192,132,252,.13)',fill:true,tension:.38,pointRadius:3,pointHoverRadius:6,pointBackgroundColor:'#22d3ee',borderWidth:2}]},{scales:{x:{grid:{display:false},ticks:{color:'#9b95b2',maxTicksLimit:9,maxRotation:0}},y:{beginAtZero:true,ticks:{color:'#9b95b2',precision:0},grid:{color:'rgba(167,139,250,.09)'}}}});
      $('agency-rows').innerHTML=d.agencies.map(a=>`<tr><td><b>${esc(a.label)}</b></td><td>${fmt(a.total)}</td><td>${fmt(a.resolved)}</td><td>${a.rate}%</td><td><div class="progress slim"><div class="progress-bar" style="width:${Math.max(0,Math.min(100,Number(a.rate)||0))}%"></div></div></td></tr>`).join('')||'<tr><td colspan="5" class="empty-state">No agency data in this window.</td></tr>';
      $('aging-rows').innerHTML=d.aging.map(x=>`<a class="aging-item" href="/complaints/${x.complaint_id}/edit"><span class="aging-age ${x.age_days>90?'critical':x.age_days>30?'hot':''}">${fmt(x.age_days)}d</span><span class="aging-main"><b>${esc(x.title)}</b><small>${esc(x.ward_title)} · ${esc(x.status_title)}</small></span><span class="aging-arrow">↗</span></a>`).join('')||'<div class="empty-state">No open reports in the queue.</div>';
      $('insight-ward').textContent=d.wards[0]?.label||'No reports'; $('insight-category').textContent=d.categories[0]?.label||'No reports';
      const lead=[...d.agencies].sort((a,b)=>b.rate-a.rate)[0]; $('insight-agency').textContent=lead?`${lead.label} · ${lead.rate}%`:'Awaiting data';
    } catch(err) { $('dashboard-error').classList.remove('d-none'); $('dashboard-error').textContent=`Analytics unavailable: ${err.message}`; }
  }
  function complaintParams(p) { const q=new URLSearchParams({page:String(p),q:$('complaint-search').value.trim(),ward:$('ward-filter').value,status:$('status-filter').value,category:$('complaint-category-filter').value,agency:$('complaint-agency-filter').value}); return q; }
  async function loadComplaints(p=1) {
    page=p; const params=complaintParams(p), body=$('complaint-rows');
    $('export-dashboard').href=`/complaints/export.csv?${new URLSearchParams([...params].filter(([k])=>k!=='page'))}`;
    try { const res=await fetch(`/api/complaints?${params}`),d=await res.json(); if(!res.ok)throw Error(d.error); pages=d.pages;
      body.innerHTML=d.rows.map(x=>`<tr><td><b class="complaint-id">#${x.complaint_id} · ${esc(x.title)}</b><small class="cell-muted">${esc(x.description||'')}</small></td><td>${esc(x.ward_title)}</td><td>${esc(x.category_title)}</td><td>${esc(x.civic_agency_title)}</td><td>${pill(x.status_title)}</td><td>${date(x.created_at)}</td><td><div class="row-actions"><a href="/complaints/${x.complaint_id}/edit" title="Edit">✎</a><button type="button" data-delete-id="${x.complaint_id}" title="Delete">⌫</button></div></td></tr>`).join('')||'<tr><td colspan="7" class="empty-state">No incidents match these filters.</td></tr>';
      $('complaint-count').textContent=`${fmt(d.total)} report${d.total===1?'':'s'} · ${fmt(d.resolved)} resolved · ${fmt(d.active)} active`; $('page-label').textContent=`Page ${d.page} / ${d.pages}`; $('page-prev').disabled=d.page<=1; $('page-next').disabled=d.page>=d.pages;
    } catch(err) { body.innerHTML=`<tr><td colspan="7" class="empty-state">${esc(err.message)}</td></tr>`; $('complaint-count').textContent='Register unavailable'; }
  }
  function classify() { const out=$('classification-result'); if(!out)return; const text=`${$('quick-title').value.trim()} ${$('quick-description').value.trim()}`.trim(); if(text.length<4){out.textContent='Describe the issue to see its category';return;} clearTimeout(debounce); debounce=setTimeout(async()=>{out.textContent='Scanning issue taxonomy…';try{const r=await fetch(`/api/classify?text=${encodeURIComponent(text)}`),d=await r.json();out.textContent=r.ok?`${d.category_title} · ${d.sub_category_title}`:'Classification unavailable';}catch{out.textContent='Classification unavailable';}},300); }
  $('analytics-window').addEventListener('change',loadDashboard); $('refresh-dashboard').addEventListener('click',()=>Promise.all([loadDashboard(),loadComplaints(page)]));
  $('complaint-search').addEventListener('input',()=>{clearTimeout(debounce);debounce=setTimeout(()=>loadComplaints(1),250);});
  ['ward-filter','status-filter','complaint-category-filter','complaint-agency-filter'].forEach(id=>$(id).addEventListener('change',()=>loadComplaints(1)));
  $('reset-filters').addEventListener('click',()=>{['complaint-search','ward-filter','status-filter','complaint-category-filter','complaint-agency-filter'].forEach(id=>$(id).value='');loadComplaints(1);});
  $('page-prev').addEventListener('click',()=>loadComplaints(page-1)); $('page-next').addEventListener('click',()=>loadComplaints(page+1));
  $('complaint-rows').addEventListener('click',async e=>{const b=e.target.closest('[data-delete-id]');if(!b)return;const id=b.dataset.deleteId;if(!confirm(`Permanently delete complaint #${id}?`))return;try{const r=await fetch(`/complaints/${id}/delete`,{method:'POST',headers:{'X-Requested-With':'XMLHttpRequest'}});if(!r.ok)throw Error();await Promise.all([loadComplaints(page),loadDashboard()]);}catch{alert('Could not delete the complaint. Please retry.');}});
  $('quick-title').addEventListener('input',classify); $('quick-description').addEventListener('input',classify);
  $('quick-complaint-form').addEventListener('submit',()=>{const button=$('quick-complaint-form').querySelector('[type=submit]');button.disabled=true;button.textContent='Submitting…';});
  $('newComplaintModal').addEventListener('hidden.bs.modal',()=>{if($('quick-complaint-form').dataset.submitting!=='true')$('quick-complaint-form').reset();});
  $('quick-complaint-form').addEventListener('submit',()=>{$('quick-complaint-form').dataset.submitting='true';});
  loadDashboard(); loadComplaints();
})();
