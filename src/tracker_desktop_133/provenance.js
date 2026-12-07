// Read-only provenance for the exact values displayed, never a new reader poll.
(()=>{
 const t=desktopText;
 const finite=n=>typeof n==='number'&&Number.isFinite(n);
 const age=(stamp,now)=>finite(stamp)&&stamp>0&&stamp<=now+5?Math.max(0,now-stamp):null;
 const mark=(kind,seconds,source)=>({kind,seconds,source});
 function model(d,now=Date.now()/1000){
  const m=d.monitor||{},elapsed=age(m.checked_at,now),live=m.connected&&elapsed!==null&&elapsed<5;
  const reader=d.uid_channels?.[d.selected_printer]||{},channels=reader.channels||{};
  const reading=c=>{
   const seconds=finite(c?.age_seconds)&&c.age_seconds>=0?c.age_seconds+(elapsed||0):null;
   return mark(live&&reader.state==='ready'&&['present','absent'].includes(c?.state)&&seconds!==null?'live':'cached',seconds,'rfid');
  };
  const values=Object.values(channels).map(reading),times=values.map(v=>v.seconds).filter(finite);
  const rfid=mark(live&&reader.state==='ready'&&values.length&&values.every(v=>v.kind==='live')?'live':'cached',times.length?Math.max(...times):null,'rfid');
  const sm=d.data_sources?.spoolman||{};
  return {connection:mark(live?'live':'cached',elapsed,'printer'),
   // Unknown active toolhead is still a printer observation, not a manual choice.
   head:mark(live?'live':'cached',elapsed,'printer'),rfid,
   spoolman:mark(['unconfigured','disabled'].includes(sm.state)?'manual':sm.state==='current'?'live':'cached',age(sm.checked_at,now),['unconfigured','disabled'].includes(sm.state)?'settings':'spoolman'),
   heads:[0,1,2,3].map(i=>{
    const spool=d.spools?.[d.slots?.[String(i+1)]],state=d.slot_status?.[String(i+1)];
    // Material/name come from the saved library when a spool is assigned.
    if(spool)return mark(state==='manual_confirmed'?'manual':'cached',null,'library');
    return reading(channels[String(i)]);
   })};
 }
 window.desktopProvenanceModel=model;
 const labels=()=>({live:'LIVE',cached:t('КЭШ','CACHED','CACHE','КЕШ','CACHÉ'),manual:t('ВРУЧНУЮ','MANUAL','MANUELL','ВРУЧНУ','MANUAL')});
 const sources=()=>({printer:t('Данные принтера','Printer data','Druckerdaten','Дані принтера','Datos de impresora'),rfid:t('Последнее чтение RFID','Last RFID reading','Letzte RFID-Lesung','Останнє читання RFID','Última lectura RFID'),library:t('Сохранённая карточка библиотеки','Saved library record','Gespeicherter Bibliothekseintrag','Збережена картка бібліотеки','Registro guardado'),settings:t('Настройки пользователя','User settings','Benutzereinstellungen','Налаштування користувача','Ajustes del usuario'),spoolman:t('Каталог Spoolman','Spoolman catalog','Spoolman-Katalog','Каталог Spoolman','Catálogo Spoolman')});
 function badge(parent,value){
  if(!parent)return;
  let b=parent.querySelector(':scope > .provenance-badge');
  if(!b){b=node('span',undefined,'provenance-badge');parent.append(b)}
  const n=value.seconds;
  const duration=n===null?'—':n<60?Math.floor(n)+t('с','s','s','с','s'):n<3600?Math.floor(n/60)+t('м','m','m','хв','m'):n<86400?Math.floor(n/3600)+t('ч','h','h','г','h'):Math.floor(n/86400)+t('д','d','T','д','d');
  const caption=value.kind==='manual'&&value.source==='library'?t('Назначена вручную','Assigned manually','Manuell zugewiesen','Призначена вручну','Asignada manualmente'):labels()[value.kind];
  b.dataset.provenance=value.kind;b.textContent=caption+(n===null?'':' · '+duration);
  b.title=sources()[value.source]+'. '+(n===null?t('Время изменения не записано','Change time not recorded','Änderungszeit nicht erfasst','Час зміни не записаний','Hora del cambio no registrada'):t('Возраст данных: ','Data age: ','Datenalter: ','Вік даних: ','Antigüedad: ')+duration);
  b.setAttribute('aria-label',b.textContent+'. '+b.title);
 }
 let latest=null;
 function update(d){
  latest=d;
  const p=model(d);
  badge(el('desktop-tags-open'),p.rfid);
  for(const name of ['connection','head','rfid','spoolman'])badge(document.querySelector('[data-source="'+name+'"] .dash-source-short'),p[name]);
  document.querySelectorAll('#sidebar-slots .sidebar-slot').forEach((card,i)=>{
   const title=card.querySelector('.dash-spool-info > div > strong');
   if(title)title.classList.toggle('provenance-empty',title.firstChild?.textContent==='—');
   badge(title,p.heads[i]);
  });
 }
 setInterval(()=>{if(latest)update(latest)},1000);
 const overview=renderOverview;renderOverview=d=>{overview(d);update(d)};
 const sidebar=renderSidebar;renderSidebar=d=>{sidebar(d);update(d)};
 const loaded=window.desktopInventoryLoaded;window.desktopInventoryLoaded=d=>{loaded(d);update(d)};
 const health=window.desktopUidStatus;window.desktopUidStatus=d=>{health(d);update(d)};
})();
