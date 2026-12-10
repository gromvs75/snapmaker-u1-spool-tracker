window.trackerForecastLabels={"en": {"idle_after": "After printing ≈", "current": "Current print", "next": "If this slice is printed next", "idle": "If this slice is printed", "now": "Remaining now ≈", "last": "Last measurement ≈", "current_after": "After the current print ≈", "next_after": "After the next print ≈", "needed": "Additional usage", "unknown": "Current job forecast for this spool is unavailable", "balance": "Spool balance or assignment unavailable", "saved": "Based on saved assignment", "usage": "Used this print ≈", "orca_access": ["Allow Tracker access so the forecast uses the toolheads you select in Orca.", "System Settings → Privacy & Security", "Device Control and Data Access or Accessibility"]}, "ru": {"idle_after": "После печати ≈", "current": "Текущая печать", "next": "Если напечатать эту нарезку следующей", "idle": "Если напечатать эту нарезку", "now": "Осталось сейчас ≈", "last": "Последнее измерение ≈", "current_after": "После текущей печати ≈", "next_after": "После следующей печати ≈", "needed": "Дополнительный расход", "unknown": "Прогноз текущей печати для этой катушки недоступен", "balance": "Нет данных об остатке или назначении катушки", "saved": "По сохранённому назначению", "usage": "Расход текущей печати ≈", "orca_access": ["Включите доступ для Tracker, чтобы прогноз учитывал выбор головок в Orca.", "Системные настройки → Конфиденциальность и безопасность", "«Управление устройством и доступ к данным» или «Универсальный доступ»"]}, "de": {"idle_after": "Nach dem Druck ≈", "current": "Aktueller Druck", "next": "Wenn dieser Slice als Nächstes gedruckt wird", "idle": "Wenn dieser Slice gedruckt wird", "now": "Aktuell verbleibend ≈", "last": "Letzte Messung ≈", "current_after": "Nach dem aktuellen Druck ≈", "next_after": "Nach dem nächsten Druck ≈", "needed": "Zusätzlicher Verbrauch", "unknown": "Prognose des aktuellen Drucks für diese Spule nicht verfügbar", "balance": "Spulenrest oder Zuordnung nicht verfügbar", "saved": "Gemäß gespeicherter Zuordnung", "usage": "Verbrauch dieses Drucks ≈", "orca_access": ["Erlaube Tracker den Zugriff, damit die Prognose die in Orca gewählten Druckköpfe berücksichtigt.", "Systemeinstellungen → Datenschutz & Sicherheit", "„Gerätesteuerung und Datenzugriff“ oder „Bedienungshilfen“"]}, "uk": {"idle_after": "Після друку ≈", "current": "Поточний друк", "next": "Якщо надрукувати цю нарізку наступною", "idle": "Якщо надрукувати цю нарізку", "now": "Залишилось зараз ≈", "last": "Останнє вимірювання ≈", "current_after": "Після поточного друку ≈", "next_after": "Після наступного друку ≈", "needed": "Додаткова витрата", "unknown": "Прогноз поточного друку для цієї котушки недоступний", "balance": "Немає даних про залишок або призначення котушки", "saved": "За збереженим призначенням", "usage": "Витрата поточного друку ≈", "orca_access": ["Надайте Tracker доступ, щоб прогноз враховував вибрані в Orca друкувальні головки.", "Системні параметри → Приватність і безпека", "«Керування пристроями й доступ до даних» або «Доступність»"]}, "es": {"idle_after": "Tras la impresión ≈", "current": "Impresión actual", "next": "Si este laminado se imprime a continuación", "idle": "Si se imprime este laminado", "now": "Queda ahora ≈", "last": "Última medición ≈", "current_after": "Tras la impresión actual ≈", "next_after": "Tras la siguiente impresión ≈", "needed": "Consumo adicional", "unknown": "Previsión del trabajo actual para esta bobina no disponible", "balance": "Saldo o asignación de bobina no disponible", "saved": "Según la asignación guardada", "usage": "Consumo de esta impresión ≈", "orca_access": ["Permite el acceso a Tracker para que la previsión use los cabezales que elijas en Orca.", "Ajustes del Sistema → Privacidad y seguridad", "«Control de dispositivos y acceso a datos» o «Accesibilidad»"]}};window.trackerForecastText=key=>(trackerForecastLabels[currentLang]||trackerForecastLabels.en)[key];
// Read-only dashboard. Navigation opens existing guarded forms; no new writes.
(()=>{
 const t=desktopText,card=document.querySelector('.overview-card');
 const words={unknown:()=>t('Нет данных','No data','Keine Daten','Немає даних','Sin datos'),
  remaining:()=>t('Осталось ≈','Remaining ≈','Verbleibend ≈','Залишилось ≈','Restante ≈'),
  balance:()=>t('Остаток неизвестен','Remaining unknown','Restmenge unbekannt','Залишок невідомий','Saldo desconocido')};
 const known=x=>typeof x==='number'&&Number.isFinite(x)&&x>=0;
 const duration=value=>{if(!known(value))return '—';const m=Math.ceil(value/60),h=Math.floor(m/60);return h?`${h} ${t('ч','h','Std.','год','h')} ${m%60} ${t('мин','min','Min.','хв','min')}`:`${m} ${t('мин','min','Min.','хв','min')}`};
 const telemetry=node('section',undefined,'dash-telemetry');telemetry.id='dashboard-telemetry';
 const percent=node('strong','—','dash-percent'),bar=node('progress');bar.max=100;bar.id='dashboard-progress';
 const layer=node('span',undefined,'dash-layer'),metrics=node('div',undefined,'dash-metrics'),hint=node('p',undefined,'dash-hint');
 const cells=['elapsed','remaining','finish'].map(id=>{const wrap=node('div'),label=node('small'),value=node('strong');value.id='dashboard-'+id;wrap.append(label,value);metrics.append(wrap);return {wrap,label,value}});
 const heading=card.querySelector('.overview-heading');
 const remainingSummary=node('div',undefined,'dash-remaining-summary');
 const toggle=node('button',undefined,'dash-print-toggle');
 const details=node('div',undefined,'dash-print-details');
 details.id='dashboard-print-details';toggle.type='button';
 toggle.setAttribute('aria-controls',details.id);
 let activeFile=null,expanded=false,warningJob=null;
 function showDetails(open){
  expanded=open;details.hidden=activeFile!==null&&!open;
  toggle.setAttribute('aria-expanded',String(open));
 }
 toggle.onclick=()=>showDetails(!expanded);
 window.dashboardPrintWarning=job=>{
  if(job&&warningJob!==job)showDetails(true);
  warningJob=job;toggle.classList.toggle('has-warning',Boolean(job));
 };
 heading.append(remainingSummary,percent,toggle);
 details.append(layer,metrics,hint,card.querySelector('#guard-content'));
 telemetry.append(bar,details);
 heading.after(telemetry);
 function print(data){
  const m=data.monitor||{},age=Date.now()/1000-m.checked_at,fresh=m.connected&&age>=-5&&age<5;
  const printing=m.state==='printing',file=printing?m.filename||'':null;
  if(file!==activeFile){
   activeFile=file;
   if(printing)remainingSummary.append(cells[1].wrap);
   else metrics.insertBefore(cells[1].wrap,cells[2].wrap);
   showDetails(false);
  }
  remainingSummary.hidden=toggle.hidden=!printing;
  toggle.textContent=t('Детали','Details','Details','Деталі','Detalles');
  const p=fresh&&known(m.progress)&&m.progress<=1?m.progress:null;
  percent.textContent=p===null?'—':`${Math.min(m.state==='complete'?100:99,Math.floor(p*100))}%`;
  if(p===null){bar.removeAttribute('value');bar.classList.add('is-unknown')}else{bar.value=p*100;bar.classList.remove('is-unknown')}
  bar.setAttribute('aria-label',t('Прогресс печати','Print progress','Druckfortschritt','Прогрес друку','Progreso de impresión'));
  bar.setAttribute('aria-valuetext',p===null?words.unknown():percent.textContent);
  layer.textContent=fresh&&Number.isInteger(m.current_layer)&&m.total_layers>0?t('Слой','Layer','Schicht','Шар','Capa')+` ${m.current_layer} / ${m.total_layers}`:t('Прогресс задания','Job progress','Auftragsfortschritt','Прогрес завдання','Progreso del trabajo');
  cells[0].label.textContent=t('Время печати','Print time','Druckzeit','Час друку','Tiempo de impresión');cells[0].value.textContent=duration(fresh?m.elapsed_seconds:null);
  const eta=fresh&&m.state==='printing'&&known(m.remaining_seconds)?m.remaining_seconds:null;
  cells[1].label.textContent=words.remaining();cells[1].value.textContent=duration(eta);
  cells[2].label.textContent=t('Завершение ≈','Finishes ≈','Fertig ≈','Завершення ≈','Finaliza ≈');
  if(eta===null)cells[2].value.textContent='—';else{
   const end=new Date((m.checked_at+eta)*1000),today=new Date(),options={hour:'2-digit',minute:'2-digit'};
   if(end.toDateString()!==today.toDateString()){options.day='numeric';options.month='short'}
   cells[2].value.textContent=end.toLocaleString({ru:'ru-RU',en:'en-GB',de:'de-DE',uk:'uk-UA',es:'es-ES'}[currentLang]||'en-GB',options);
  }
  hint.textContent=!fresh?t('Ожидаем актуальные данные принтера','Waiting for live printer data','Warten auf aktuelle Druckerdaten','Очікуємо актуальні дані принтера','Esperando datos actuales de la impresora'):m.state==='paused'?t('На паузе — время завершения пока неизвестно','Paused — finish time is unknown','Pausiert — Endzeit unbekannt','На паузі — час завершення невідомий','En pausa — hora de finalización desconocida'):eta!==null?t('Оценка по текущему прогрессу; время может измениться','Estimate based on current progress; time may change','Schätzung anhand des Fortschritts; Zeit kann sich ändern','Оцінка за поточним прогресом; час може змінитися','Estimación según el progreso; el tiempo puede cambiar'):m.state==='printing'?t('Недостаточно данных для оценки времени','Not enough data to estimate time','Zu wenig Daten zur Zeitschätzung','Недостатньо даних для оцінки часу','Datos insuficientes para estimar el tiempo'):'';
 }
 function rfid(data,ch,spool){
  const reader=data.uid_channels?.[data.selected_printer]||{},channel=reader.channels?.[String(ch)]||{};
  if(!data.monitor?.connected)return t('RFID · нет связи','RFID · offline','RFID · offline','RFID · немає зв’язку','RFID · sin conexión');
  if(reader.state==='module_missing')return t('RFID · без модуля','RFID · no module','RFID · ohne Modul','RFID · без модуля','RFID · sin módulo');
  if(reader.state!=='ready')return t('RFID · недоступен','RFID · unavailable','RFID · nicht verfügbar','RFID · недоступний','RFID · no disponible');
  if(channel.state==='present')return spool&&data.slot_status?.[String(ch+1)]==='recognized'?t('RFID · распознана','RFID · recognized','RFID · erkannt','RFID · розпізнана','RFID · reconocida'):t('RFID · подтвердите метку','RFID · confirm tag','RFID · Tag bestätigen','RFID · підтвердьте мітку','RFID · confirme etiqueta');
  return ({absent:t('RFID · нет метки','RFID · no tag','RFID · kein Tag','RFID · немає мітки','RFID · sin etiqueta'),unreadable:t('RFID · ошибка чтения','RFID · read error','RFID · Lesefehler','RFID · помилка читання','RFID · error de lectura'),stale:t('RFID · данные устарели','RFID · stale data','RFID · Daten veraltet','RFID · дані застаріли','RFID · datos obsoletos'),conflict:t('RFID · конфликт меток','RFID · tag conflict','RFID · Tag-Konflikt','RFID · конфлікт міток','RFID · conflicto de etiquetas')})[channel.state]||t('RFID · проверяем','RFID · checking','RFID · wird geprüft','RFID · перевіряємо','RFID · comprobando');
 }
 const {liveAmount,liveCaption,paintAmount}=window.desktopLiveSpoolDisplay;
 function paintHeadBalance(head,remaining,total,live){
  const {amount,meter,fill,note,percentage,usage}=head.spoolBalance;
  const projected=live&&known(live.remaining_g);
  const value=projected?live.remaining_g:remaining;
  const animationKey=live?.state==='live'?live.printer_id+'|'+live.tool+'|'+currentLang:'';
  head.dataset.liveState=projected?live.state:'';
  paintAmount(amount,value===null?words.balance():projected?'≈ '+liveAmount(value):displayGrams(value)+' '+gramUnit(),projected?animationKey:'');
  if(fill){
   const ratio=Math.min(1,value/total);
   fill.style.width=ratio*100+'%';
   meter.classList.toggle('is-low',ratio<=.1);
   meter.setAttribute('aria-valuenow',String(Math.min(total,value)));
   percentage.textContent=ratio.toLocaleString(currentLang,{style:'percent',maximumFractionDigits:1});
  }
  percentage.hidden=!projected||!fill;
  const caption=projected&&liveCaption(live.state);
  note.textContent=caption||(remaining===null?'':total===null?t('Номинальная масса неизвестна','Nominal weight unknown','Nenngewicht unbekannt','Номінальна маса невідома','Peso nominal desconocido'):t('Остаток по учёту','Tracked remaining','Erfasste Restmenge','Залишок за обліком','Saldo registrado'));
  usage.hidden=!live;
  if(live){
   paintAmount(usage.querySelector('strong'),'≈ '+liveAmount(live.used_g),animationKey);
  }else{
   usage.querySelector('strong').dataset.liveKey='';
  }
 }
 let forecastPrinter=null, forecastRows=new Map(), forecastContext={};
 const forecastWord=key=>window.trackerForecastText(key);
 const forecastGrams=value=>Number(value).toLocaleString(currentLang,{maximumFractionDigits:2});
 function heads(data){
  const m=data.monitor||{},age=Date.now()/1000-m.checked_at;
  const printing=m.connected&&['printing','paused','error'].includes(m.state);
  const currentRows=new Map(printing&&age>=-5&&age<5?(data.current_print_forecast||[]).map(row=>[row.tool,row]):[]);
  [...el('sidebar-slots').querySelectorAll('.sidebar-slot')].forEach((head,i)=>{
   const sid=data.slots?.[String(i+1)],spool=data.spools?.[sid],channel=data.uid_channels?.[data.selected_printer]?.channels?.[String(i)],tag=channel?.tag;
   const active=m.connected&&age>=-5&&age<5&&m.state==='printing'&&m.active_head===i;
   const tool='T'+i;
   const sample=data.live_spools?.[sid];
   const live=sample?.printer_id===data.selected_printer&&sample?.tool===tool?sample:null;
   const remaining=known(spool?.remaining_g)?spool.remaining_g:null;
   const capacity=spool?.rfid?.nominal_weight_g??spool?.nominal_weight_g;
   const total=known(capacity)&&capacity>0?capacity:null;
   const row=printing?currentRows.get(tool):data.selected_printer===forecastPrinter?forecastRows.get(tool):null;
   const orca=row?.mapping_source==='orca';
   const estimate=(spool&&row?.spool_id===sid)||(orca&&!spool&&!row.spool_id)
    ?{used:row.used,after:row.after,unknown:row.unknown,enough:row.enough,deficit:row.deficit}:null;
   const usageLabel=printing?t('По G-code','G-code estimate','Laut G-Code','За G-code','Según G-code'):
    orca?t('По назначениям Orca','Orca assignment','Orca-Zuordnung','За призначенням Orca','Asignación de Orca'):
    t('Прогноз нарезки','Slice forecast','Slicing-Prognose','Прогноз нарізки','Previsión de laminado');
   const nextRow=data.selected_printer===forecastPrinter?forecastRows.get(tool):null;
   const following=printing&&nextRow&&nextRow.spool_id===sid?nextRow:null;
   const current=printing&&data.selected_printer===forecastPrinter?(forecastContext.rows||[]).find(r=>r.channel===String(i)&&r.spool_id===sid):null;
   const signature=JSON.stringify([following,current,estimate,estimate&&usageLabel,spool,channel?.state,channel?.uid,channel?.tag,data.slot_status?.[String(i+1)],rfid(data,i,spool),active,currentLang]);
   if(head.dataset.dashboard===signature){paintHeadBalance(head,remaining,total,live);return}
   head.dataset.dashboard=signature;
   head.classList.toggle('selected-head',active);
   const color=spool?.color||(tag?.color?'#'+tag.color:null),safe=validColor(color)?color:null;
   const stripe=node('div',undefined,'dash-head-stripe'),id=node('strong','T'+i);stripe.append(id);
   if(safe){stripe.style.backgroundColor=safe;const rgb=[1,3,5].map(n=>parseInt(safe.slice(n,n+2),16));stripe.style.color=(rgb[0]*299+rgb[1]*587+rgb[2]*114)/1000>150?'#14171d':'#fff'}
   if(active)stripe.append(node('span',t('● Печатает','● Printing','● Druckt','● Друкує','● Imprimiendo'),'dash-active'));
   const info=node('div',undefined,'dash-spool-info'),art=node('span',undefined,'dash-spool-art'),copy=node('div');art.append(window.trackerSpoolArt(safe));
   copy.append(node('strong',spool?.material||tag?.material||'—'),node('span',spool?.name||t('Катушка не назначена','No spool assigned','Keine Spule zugewiesen','Котушку не призначено','Sin bobina asignada')));info.append(art,copy);
   const balance=node('div',undefined,'dash-balance'),amount=node('strong',undefined,'head-remaining');
   const percentage=node('span',undefined,'dash-live-percent');
   balance.append(amount);
   if(total!==null)balance.append(node('span',' / '+displayGrams(total)+' '+gramUnit()));
   balance.append(percentage);
   const meter=node('div',undefined,'dash-balance-track');
   let fill=null;
   if(remaining!==null&&total!==null){
    fill=node('span');meter.append(fill);
    meter.setAttribute('role','meter');
    meter.setAttribute('aria-label',t('Остаток катушки','Spool remaining','Spulenrest','Залишок котушки','Saldo de bobina'));
    meter.setAttribute('aria-valuemin','0');meter.setAttribute('aria-valuemax',String(total));
   }else meter.classList.add('is-unknown');
   const note=node('small',undefined,'dash-balance-note');
   const usage=node('div',undefined,'dash-live-usage');
   usage.append(node('small',t('Расход за печать','Used this print','Verbrauch dieses Drucks','Витрати за друк','Consumo de esta impresión')),node('strong'));
   const statuses=node('div',undefined,'dash-head-status'),tagButton=node('button',rfid(data,i,spool),'dash-status-button');tagButton.type='button';tagButton.onclick=()=>el('desktop-tags-open').click();statuses.append(tagButton);
   const sm=spool?.spoolman,smButton=node('button',sm?'Spoolman #'+sm.id+(spool.pending_deliveries?' · '+t('очередь','pending','ausstehend','черга','pendiente')+' '+spool.pending_deliveries:' · '+t('привязана','linked','verknüpft','прив’язана','vinculada')):spool?t('Локальный учёт','Local tracking','Lokale Erfassung','Локальний облік','Registro local'):t('Spoolman · не привязана','Spoolman · not linked','Spoolman · nicht verknüpft','Spoolman · не прив’язана','Spoolman · sin vincular'),'dash-status-button');
   smButton.type='button';smButton.onclick=()=>{el('nav-settings').click();document.querySelector('[data-settings-section=spoolman]').click()};statuses.append(smButton);
   if(spool&& !['recognized','manual_confirmed'].includes(data.slot_status?.[String(i+1)]))statuses.append(node('small',t('Назначение требует проверки','Assignment needs review','Zuordnung prüfen','Призначення потребує перевірки','Revise la asignación'),'dash-warning'));
   const children=[stripe,info,balance,meter,note,usage];
   if(estimate){
    const used=usageLabel+' '+estimate.used.toLocaleString(currentLang,{maximumFractionDigits:3})+' '+gramUnit();
    const result=estimate.unknown?spool?words.balance():
     t('Назначьте катушку','Assign a spool','Spule zuweisen','Призначте котушку','Asigne una bobina'):estimate.enough
     ? forecastWord(printing?'current_after':'idle_after')+' '+forecastGrams(estimate.after)+' '+gramUnit()
     : t('Не хватает с резервом','Short with reserve','Fehlt mit Reserve','Не вистачає із запасом','Falta con reserva')+' '+displayGrams(estimate.deficit)+' '+gramUnit();
    const forecast=node('div',undefined,'dash-head-forecast '+(estimate.unknown?'unknown':estimate.enough?'ok':'shortage'));
    if(printing)forecast.append(node('small',forecastWord('current')));
    forecast.append(node('small',used),node('strong',result));
    children.push(forecast);
   }
   if(printing&&!estimate&&current){
    const box=node('div',undefined,'dash-head-forecast unknown');
    box.append(node('small',forecastWord('current')),node('strong',current.after==null?forecastWord('unknown'):forecastWord('current_after')+' '+forecastGrams(current.after)+' '+gramUnit()));children.push(box);
   }
   if(following){
    const box=node('div',undefined,'dash-head-forecast dash-next-forecast '+(following.unknown?'unknown':following.enough?'ok':'shortage'));
    box.append(node('small',forecastWord('next')),node('strong',forecastWord('needed')+' '+forecastGrams(following.used)+' '+gramUnit()));
    box.append(node('small',following.unknown?forecastWord(following.reason==='active_usage_unknown'?'unknown':'balance'):forecastWord('next_after')+' '+forecastGrams(following.after)+' '+gramUnit()));
    if(!following.unknown&&!following.enough)box.append(node('small',t('Не хватает с резервом','Short with reserve','Fehlt mit Reserve','Не вистачає із запасом','Falta con reserva')+' '+forecastGrams(following.deficit)+' '+gramUnit()));
    if(following.provisional)box.append(node('small',forecastWord('saved')));
    children.push(box);
   }
   head.spoolBalance={amount,meter,fill,note,percentage,usage};
   paintHeadBalance(head,remaining,total,live);
   head.replaceChildren(...children,statuses);
  });
 }
 const overview=renderOverview;renderOverview=data=>{overview(data);print(data)};
 let latest=null;
 window.desktopForecastHeads=(printer,rows,context={})=>{
  forecastContext=context;
  forecastPrinter=printer;
  forecastRows=new Map(rows.map(row=>[row.tool,row]));
  if(latest)heads(latest);
 };
 const sidebar=renderSidebar;renderSidebar=data=>{latest=data;sidebar(data);heads(data)};
 const loaded=window.desktopInventoryLoaded;window.desktopInventoryLoaded=data=>{latest=data;loaded(data);print(data);heads(data)};
 // Forecast may rebuild the original four cards without changing inventory.
 new MutationObserver(()=>{if(latest)heads(latest)}).observe(el('sidebar-slots'),{childList:true});
})();
