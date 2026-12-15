// Spool dialogs follow the approved atlas; mutations keep the 2.0 API guards.
(()=>{
 const t=desktopText;
 const words={close:()=>t('Закрыть','Close','Schließen','Закрити','Cerrar'),cancel:()=>t('Отмена','Cancel','Abbrechen','Скасувати','Cancelar'),params:()=>t('Параметры катушки','Spool parameters','Spulenparameter','Параметри котушки','Parámetros de bobina'),color:()=>t('Цвет катушки','Spool color','Spulenfarbe','Колір котушки','Color de bobina'),balance:()=>t('Скорректировать остаток','Adjust balance','Restmenge korrigieren','Скоригувати залишок','Ajustar saldo')};
 const button=(text,fn,cls='')=>{const b=node('button',text,cls);b.type='button';b.onclick=fn;return b};
 const positions=s=>(s.assignments||[]).map(a=>a.printer_name+' / T'+a.channel).join(' · ');
 const context=s=>s.name+(positions(s)?' · '+positions(s):'');
 const newDialog=id=>{const d=node('dialog',undefined,'inventory-dialog graphite-spool-dialog');d.id=id;document.body.append(d);return d};
 function shell(d,title,subtitle){
  d.classList.add('graphite-spool-dialog');
  const header=node('header',undefined,'gs-header'),copy=node('div'),h=node('h2',title),sub=node('p',subtitle,'subtitle');
  h.id=d.id+'-title';d.setAttribute('aria-labelledby',h.id);copy.append(h,sub);
  const close=button('×',()=>d.close(),'gs-close dialog-close');close.setAttribute('aria-label',words.close());header.append(copy,close);
  const body=node('div',undefined,'gs-body'),footer=node('footer',undefined,'gs-footer');d.replaceChildren(header,body,footer);return {body,footer,sub};
 }
 const field=(text,input)=>{const label=node('label',undefined,'gs-field');label.append(node('span',text),input);return label};
 const pair=(...nodes)=>{const row=node('div',undefined,'gs-two');row.append(...nodes);return row};
 const open=d=>{for(const other of document.querySelectorAll('dialog[open]'))if(other!==d)other.close();d.showModal()};
 const footer=(d,host,save)=>host.append(button(words.cancel(),()=>d.close(),'gs-secondary'),save);
 const summary=s=>{const row=node('div',undefined,'gs-spool-summary'),copy=node('div');copy.append(node('strong',s.name),node('p',(s.material||'—')+' · '+displayGrams(s.remaining_g)+' '+gramUnit(),'subtitle'));row.append(window.trackerSpoolArt(s.color),copy);return row};
 const weighTitle=()=>t('Сверить по весам','Check with scales','Mit Waage abgleichen','Звірити за вагою','Comprobar con báscula');
 const tareLabel=()=>t('Пустая катушка, г','Empty spool, g','Leerspule, g','Порожня котушка, г','Bobina vacía, g');
 function scaleInput(id,value){
  const input=node('input');input.type='number';input.id=id;input.min='0.001';input.max='100000';input.step='0.001';input.value=value??'';
  return input;
 }
 const scaleGrams=mg=>(mg/1000).toLocaleString(currentLang,{maximumFractionDigits:3})+' '+gramUnit();
 const icons={weigh:'M3 4h18v16H3z M7 10q5-6 10 0 M12 13l3-5',params:'M4 7h16M4 17h16M8 4v6M16 14v6',balance:'M4 16l12-12 4 4L8 20H4z',transfer:'M4 7h16m-4-4 4 4-4 4M20 17H4m4-4-4 4 4 4',archive:'M3 3h18v5H3zM5 8v13h14V8M10 12h4',delete:'M3 6h18M9 6V3h6v3M6 6v15h12V6M10 10v7M14 10v7'};
 const icon=key=>{const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');svg.innerHTML='<path d="'+icons[key]+'" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>';return svg};
 const actions=newDialog('graphite-spool-actions'),adjust=newDialog('graphite-balance-dialog'),colors=newDialog('graphite-color-dialog');
 window.graphiteSpoolActions=(row,s,params)=>{
  const {body,footer:foot}=shell(actions,t('Действия с катушкой','Spool actions','Spulenaktionen','Дії з котушкою','Acciones de bobina'),context(s));foot.hidden=true;body.classList.add('gs-action-list');
  const action=(key,caption,fn)=>{const b=button('',()=>{actions.close();fn()},'gs-action');b.dataset.action=key;b.append(icon(key),node('span',caption));body.append(b)};
  action('params',t('Параметры','Parameters','Parameter','Параметри','Parámetros'),()=>params.click());
  if(!s.spoolman)action('balance',words.balance(),()=>act(()=>balance(row.dataset.spoolId,s)));
  if(!s.spoolman&&!s.archived)action('weigh',weighTitle(),()=>act(()=>balance(row.dataset.spoolId,s,true)));
  const transfer=row.querySelector('[id^=desktop-transfer-]');if(transfer)action('transfer',t('Перенести между принтерами','Transfer between printers','Zwischen Druckern verschieben','Перенести між принтерами','Transferir entre impresoras'),()=>transfer.click());
  const archive=row.querySelector('.desktop-archive-action');if(archive)action('archive',archive.textContent,()=>archive.click());
  const remove=row.querySelector('.delete-spool');if(remove)action('delete',remove.textContent,()=>remove.click());
  open(actions);
 };
 async function balance(id,s,weigh=false){
  await loadData();s=desktopFormData.spools[id];if(!s)return;
  let revision=desktopFormData.inventory_revision;
  const {body,footer:foot}=shell(adjust,weigh?weighTitle():words.balance(),context(s));
  const current=node('div',undefined,'gs-current-balance');current.append(node('small',t('Сейчас в Tracker','Current balance','Aktuell in Tracker','Зараз у Tracker','Saldo actual')),node('strong',displayGrams(s.remaining_g)+' '+gramUnit()));
  const input=node('input');input.id='graphite-balance-value';input.type='number';input.min='0';input.step='any';input.value=s.remaining_g;
  const ack=node('input');ack.type='checkbox';ack.id='graphite-balance-ack';const ackLabel=node('label',undefined,'gs-check');ackLabel.append(ack,node('span',t('Подтверждаю новое значение остатка.','I confirm the new balance.','Ich bestätige die neue Restmenge.','Підтверджую нове значення залишку.','Confirmo el nuevo saldo.')));
  const gross=scaleInput('scale-gross'),tare=scaleInput('scale-tare',s.tare_g);
  const preview=node('p',undefined,'gs-notice');preview.id='scale-preview';preview.setAttribute('role','status');
  const controls=weigh?[gross,tare]:[input];
  const checkScale=()=>{
   preview.textContent='';
   if(controls.some(x=>!x.value||!x.checkValidity()||!/^[0-9]{1,6}(?:\.[0-9]{1,3})?$/.test(x.value)))return false;
   const net=Math.round(gross.valueAsNumber*1000)-Math.round(tare.valueAsNumber*1000);
   if(net<0){
    preview.textContent=t('Общий вес меньше веса пустой катушки.','Total weight is less than the empty spool.','Gesamtgewicht ist kleiner als das Leergewicht.','Загальна вага менша за вагу порожньої котушки.','El peso total es inferior al de la bobina vacía.');
    return false;
   }
   const delta=net-Math.round(s.remaining_g*1000);
   preview.textContent=t('Остаток','Balance','Restmenge','Залишок','Saldo')+' '+scaleGrams(net)+' · '+
    t('Корректировка','Adjustment','Korrektur','Коригування','Ajuste')+' '+(delta>0?'+':'')+scaleGrams(delta);
   return true;
  };
  if(weigh){
   current.lastChild.textContent=scaleGrams(Math.round(s.remaining_g*1000));
   body.append(current,pair(field(t('Вес с филаментом, г','With filament, g','Mit Filament, g','З філаментом, г','Con filamento, g'),gross),field(tareLabel(),tare)),
    node('p',t('Вес пустой катушки сохранится в параметрах, разница — в истории.','Empty weight is saved in parameters and the adjustment in History.','Leergewicht wird in den Parametern gespeichert, die Korrektur im Verlauf.','Вага порожньої котушки збережеться в параметрах, різниця в історії.','La tara se guarda en parámetros y el ajuste en el historial.'),'subtitle'),preview,ackLabel);
  }else body.append(current,field(t('Новый остаток, г','New balance, g','Neue Restmenge, g','Новий залишок, г','Nuevo saldo, g'),input),node('p',t('Для расхода конкретного задания используйте ручной учёт в истории: там сохраняется защита от повторного списания.','For a particular job, use manual accounting in History to retain protection against duplicate deductions.','Für einen bestimmten Auftrag die manuelle Erfassung im Verlauf verwenden, damit keine doppelten Abbuchungen entstehen.','Для витрат конкретного завдання використовуйте ручний облік в історії із захистом від повторного списання.','Para un trabajo concreto, use el registro manual del historial para evitar descuentos duplicados.'),'gs-notice'),ackLabel);
  const notice=node('p','','gs-notice');notice.id='graphite-balance-result';notice.setAttribute('role','status');notice.hidden=true;body.append(notice);
  const explain=node('p',t('Это изменение остатка катушки. Оно не подтверждает назначение на головку и не закрывает задания в истории.','This changes the spool balance. It does not confirm its toolhead assignment or settle jobs in History.','Dies ändert die Restmenge, bestätigt aber keine Kopfzuordnung und schließt keine Aufträge im Verlauf ab.','Це зміна залишку котушки. Вона не підтверджує призначення на голівку й не закриває завдання в історії.','Esto cambia el saldo de la bobina. No confirma su asignación al cabezal ni cierra trabajos del historial.'),'subtitle');if(!weigh)ackLabel.before(explain);
  let busy=false,succeeded=false;
  const save=button(t('Установить остаток','Set balance','Restmenge setzen','Встановити залишок','Establecer saldo'),()=>act(async()=>{if(busy||!ack.checked||(weigh?!checkScale():!input.reportValidity()))return;busy=true;save.disabled=true;try{
   notice.hidden=true;
   controls.forEach(x=>x.readOnly=true);
   const change=weigh?{id,gross_g:gross.value,tare_g:tare.value}:{id,remaining_g:input.value};
   const response=await fetch(weigh?'/api/spools/weigh':'/api/spools/update',{method:'POST',headers:{'Content-Type':'application/json'},trackerInventoryRevision:revision,trackerInventoryConfirmed:true,body:JSON.stringify(change)});
   const result=await response.json();
   if(!response.ok){
    if(response.status===409&&result.error?.startsWith('Катушки или назначения изменились')){
     await loadData();const latest=desktopFormData.spools[id];revision=desktopFormData.inventory_revision;
     if(weigh&&latest){
      if(s.tare_g!==latest.tare_g)tare.value=latest.tare_g??'';
      s=latest;
     }
     current.lastChild.textContent=latest?scaleGrams(Math.round(latest.remaining_g*1000)):'—';
     controls.forEach(x=>x.disabled=false);ack.checked=false;
     notice.textContent=t('Изменение не сохранено. Данные обновлены автоматически. Проверьте текущий и введённый остаток и подтвердите снова.','Change not saved. Data refreshed automatically. Review the current and entered balances and confirm again.','Änderung nicht gespeichert. Daten automatisch aktualisiert. Aktuelle und eingegebene Restmenge prüfen und erneut bestätigen.','Зміну не збережено. Дані оновлено автоматично. Перевірте поточний і введений залишок та підтвердьте знову.','Cambio no guardado. Datos actualizados automáticamente. Revise el saldo actual y el introducido y confirme de nuevo.');
     // The backend guard remains authoritative; no automatic mutation retry.
     notice.hidden=false;return;
    }
    throw Error(result.error||String(response.status));
   }
   succeeded=true;await loadData();adjust.close();
   let saved=el('graphite-balance-saved');if(!saved){saved=node('p',undefined,'gs-notice');saved.id='graphite-balance-saved';saved.setAttribute('role','status');el('inventory-toolbar').after(saved)}
   saved.textContent=t('Остаток сохранён: ','Balance saved: ','Restmenge gespeichert: ','Залишок збережено: ','Saldo guardado: ')+scaleGrams(result.remaining_mg);
  }catch(error){
   notice.textContent=succeeded?t('Остаток сохранён. Сейчас не удалось загрузить обновлённые данные.','Balance saved. Updated data could not be loaded right now.','Restmenge gespeichert. Aktualisierte Daten konnten nicht geladen werden.','Залишок збережено. Оновлені дані поки не вдалося завантажити.','Saldo guardado. No se pudieron cargar los datos actualizados.'):
    error instanceof TypeError?t('Ответ не получен: результат сохранения пока неизвестен. Повторное подтверждение проверит тот же запрос.','No response: the save result is unknown. Confirm again to check the same request.','Keine Antwort: Speicherergebnis unbekannt. Erneut bestätigen, um dieselbe Anfrage zu prüfen.','Відповіді немає: результат збереження невідомий. Повторне підтвердження перевірить той самий запит.','Sin respuesta: se desconoce el resultado. Confirme de nuevo para comprobar la misma solicitud.'):error.message;
   if(error instanceof TypeError){controls.forEach(x=>x.disabled=true);ack.checked=false}
   notice.hidden=false;
  }finally{busy=false;controls.forEach(x=>x.readOnly=false);validate()}}),'gs-primary');save.id='graphite-balance-save';
  function validate(){
   const valid=weigh?checkScale():input.value!==''&&input.checkValidity();
   ack.disabled=!valid;save.disabled=busy||succeeded||!ack.checked||!valid;
  }
  for(const control of controls)control.oninput=()=>{ack.checked=false;validate()};
  ack.onchange=validate;validate();footer(adjust,foot,save);open(adjust);controls[0].focus();
 }
 function color(id,s){
  const {body,footer:foot}=shell(colors,words.color(),context(s));body.append(summary(s));let selected=s.color||'',busy=false;
  const palette=node('div',undefined,'gs-palette'),value=node('code',selected||'—');palette.setAttribute('role','group');palette.setAttribute('aria-label',words.color());
  function select(c){selected=c;value.textContent=c||'—';for(const b of palette.children)b.setAttribute('aria-pressed',String(b.dataset.color===c))}
  for(const c of PALETTE){const swatch=button('',()=>select(c),'gs-swatch');swatch.style.backgroundColor=c;swatch.dataset.color=c;swatch.setAttribute('aria-label',c);palette.append(swatch)}select(selected);
  const clear=button(t('Убрать цвет','Clear color','Farbe entfernen','Прибрати колір','Quitar color'),()=>select(''),'gs-secondary');body.append(palette,pair(value,clear));
  const save=button(t('Сохранить цвет','Save color','Farbe speichern','Зберегти колір','Guardar color'),()=>act(async()=>{if(busy)return;busy=true;save.disabled=true;try{await api('/api/spools/color',{id,color:selected});colors.close();await loadData()}finally{busy=false;save.disabled=false}}),'gs-primary');save.id='graphite-color-save';footer(colors,foot,save);open(colors);
 }
 // Rebuild only the presentation around the original calibration form.
 const params=el('inventory-param-dialog'),form=el('cal-form'),save=el('cal-save'),oldTitle=el('cal-title'),help=el('cal-help');
 const hidden=node('div');hidden.hidden=true;hidden.append(el('cal-spool'),el('cal-mode'),el('cal-uid'),oldTitle,help,el('cal-read'),el('cal-tags'));
 const diameter=el('cal-diameter'),density=el('cal-density'),nominal=el('cal-nominal');
 hidden.append(diameter,density,nominal,save);form.replaceChildren(hidden);save.setAttribute('form','cal-form');
 window.inventoryParameters=id=>{
  el('cal-spool').value=id;el('cal-spool').onchange?.();const s=desktopFormData.spools[id];if(!s)return;
  const {body,footer:foot}=shell(params,words.params(),context(s));body.append(form);
  const info=summary(s),badge=node('span',s.uid?'RFID':t('Без метки','No tag','Ohne Tag','Без мітки','Sin etiqueta'),'gs-badge');info.append(badge);
  if(!s.spoolman)info.append(button(t('Цвет','Color','Farbe','Колір','Color'),()=>color(id,s),'gs-secondary gs-edit-color'));
  const tag=node('div',undefined,'gs-tag'),copy=node('div');copy.append(node('h3',t('Метка катушки','Spool tag','Spulen-Tag','Мітка котушки','Etiqueta de bobina')),node(s.uid?'code':'span',s.uid||t('Метка не привязана','No tag attached','Kein Tag verknüpft','Мітку не прив’язано','Sin etiqueta vinculada')));
  tag.append(copy,button('RFID / UID',()=>{params.close();el('desktop-tags-open').click()},'gs-secondary'));
  form.replaceChildren(hidden,info,pair(field(t('Диаметр, мм','Diameter, mm','Durchmesser, mm','Діаметр, мм','Diámetro, mm'),diameter),field(t('Плотность, г/см³','Density, g/cm³','Dichte, g/cm³','Густина, г/см³','Densidad, g/cm³'),density)),tag,node('p',t('Расход по движению — расчётная оценка, а не измерение весами.','Motion-based usage is an estimate, not a scale measurement.','Bewegungsbasierter Verbrauch ist eine Schätzung, keine Waagenmessung.','Витрата за рухом — розрахункова оцінка, а не вимірювання вагами.','El consumo por movimiento es una estimación, no una medición con báscula.'),'subtitle'));
  nominal.disabled=!!s.uid||!!s.spoolman;
  if(nominal.disabled)hidden.append(nominal);
  else tag.before(field(t('Номинальная масса филамента, г','Nominal filament weight, g','Nenngewicht des Filaments, g','Номінальна маса філаменту, г','Peso nominal del filamento, g'),nominal));
  const location=node('input');location.id='cal-location';location.maxLength=100;location.value=s.storage_location||'';
  tag.before(field(t('Место хранения','Storage location','Lagerort','Місце зберігання','Lugar de almacenamiento'),location));
  if(!s.spoolman)tag.before(field(tareLabel(),scaleInput('cal-tare',s.tare_g)));
  footer(params,foot,save);save.classList.add('gs-primary');open(params);diameter.focus();
 };
 // Called from the existing transfer handler, retaining its request/retry closure.
 window.graphiteTransferDialog=(d,s,source,target,head,apply)=>{
  const {body,footer:foot}=shell(d,t('Перенести катушку','Transfer spool','Spule verschieben','Перенести котушку','Transferir bobina'),s.name+' · '+(s.material||'—')+' · '+displayGrams(s.remaining_g)+' '+gramUnit());
  const route=node('div',undefined,'gs-route'),from=node('div'),to=node('div'),dest=node('strong'),destHead=node('p',undefined,'subtitle');
  from.append(node('small',t('Откуда','From','Von','Звідки','Desde')),node('strong',source),node('p','T'+d.dataset.sourceChannel,'subtitle'));
  to.append(node('small',t('Куда','To','Nach','Куди','Hacia')),dest,destHead);route.append(from,node('span','→','gs-route-arrow'),to);
  const update=()=>{dest.textContent=target.selectedOptions[0]?.textContent||'—';destHead.textContent='T'+head.value};target.addEventListener('change',update);head.addEventListener('change',update);update();
  body.append(route,pair(field(t('Принтер назначения','Destination printer','Zieldrucker','Принтер призначення','Impresora de destino'),target),field(t('Головка назначения','Destination toolhead','Zieldruckkopf','Голівка призначення','Cabezal de destino'),head)),node('p',t('Подтверждение означает, что катушка уже физически перенесена. Остаток не меняется.','Confirm only after physically moving the spool. The balance stays unchanged.','Erst nach dem physischen Umsetzen bestätigen. Die Restmenge bleibt unverändert.','Підтверджуйте після фізичного перенесення котушки. Залишок не змінюється.','Confirme después de mover físicamente la bobina. El saldo no cambia.'),'gs-notice'));
  apply.classList.add('gs-primary');footer(d,foot,apply);
 };
})();
