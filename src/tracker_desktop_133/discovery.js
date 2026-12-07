// UID discovery cards share the library but cannot be used for accounting yet.
(()=>{
 const t=(ru,en)=>currentLang==='ru'?ru:en;
 const title=c=>c.name||t('Новая катушка','New spool');
 const banner=node('aside',undefined,'rfid-discovery-banner');banner.hidden=true;
 document.querySelector('#view-overview').prepend(banner);
 const dialog=node('dialog',undefined,'inventory-dialog graphite-spool-dialog');dialog.id='rfid-complete-dialog';
 document.body.append(dialog);
 let latestCards=[];
 const shown=new Set();
 const promptKey=c=>'rfid-new-spool:'+c.spool_id+':'+c.uid;
 function wasShown(c){try{return shown.has(promptKey(c))||sessionStorage.getItem(promptKey(c))==='1'}catch(_){return shown.has(promptKey(c))}}
 function remember(c){shown.add(promptKey(c));try{sessionStorage.setItem(promptKey(c),'1')}catch(_){}}
 function nextPrompt(){
  if(document.querySelector('dialog[open]'))return;
  const c=latestCards.find(c=>!c.duplicate_uid&&!wasShown(c));
  if(c)open(c);
 }
 dialog.addEventListener('close',()=>queueMicrotask(nextPrompt));
 const style=node('style');style.textContent=`
 .rfid-discovery-banner{padding:18px;border:1px solid #7d8caa;border-radius:12px;margin:12px 0;background:#222933}
 .rfid-discovery-banner[hidden]{display:none}.rfid-discovery-banner button{margin:8px 8px 0 0}
 .rfid-discovery-row small{display:block;color:var(--muted);margin:5px 0;overflow-wrap:anywhere}
 #rfid-complete-dialog{max-width:620px;width:calc(100% - 32px);max-height:90vh;overflow:auto}
 #rfid-complete-dialog form{display:grid;grid-template-columns:1fr 1fr;gap:10px;padding:20px}
 #rfid-complete-dialog form>h2,#rfid-complete-dialog form>p,#rfid-complete-dialog form>footer{grid-column:1/-1;margin:0}
 #rfid-complete-dialog h2{font-size:20px}
 #rfid-complete-dialog label{display:grid;gap:6px}#rfid-complete-dialog input{width:100%;box-sizing:border-box}
 #rfid-complete-dialog .rfid-color-field{display:flex;flex-direction:column;gap:6px;min-width:0}
 #rfid-complete-dialog .rfid-color-row{display:flex;align-items:center;gap:10px;flex-wrap:wrap;position:relative}
 #rfid-complete-dialog .rfid-color-choose{display:inline-flex;align-items:center;gap:10px;min-height:40px;padding:6px 12px;margin:0;white-space:nowrap}
 #rfid-complete-dialog .rfid-color-swatch{display:block;width:26px;height:26px;flex:none;border:1px solid #aeb8c9;border-radius:50%;box-sizing:border-box}
 #rfid-complete-dialog .rfid-color-swatch.is-unknown{background:linear-gradient(135deg,transparent 46%,#aeb8c9 47%,#aeb8c9 53%,transparent 54%)}
 #rfid-complete-dialog .rfid-color-status{font-size:12px;color:var(--muted)}
 #rfid-complete-dialog .rfid-color-clear{padding:4px 0;margin:0;background:none;border:0;text-decoration:underline;font-size:12px}
 #rfid-complete-dialog .rfid-color-clear[hidden]{display:none}
 #rfid-complete-dialog input.rfid-native-color{position:absolute;left:0;top:0;width:150px;height:40px;opacity:0;padding:0;border:0;pointer-events:none}
 #rfid-complete-dialog .rfid-color-choose:focus-visible,#rfid-complete-dialog .rfid-color-clear:focus-visible{outline:2px solid #a7bbff;outline-offset:3px}
 #rfid-complete-dialog footer{display:flex;justify-content:flex-end;gap:12px}
 #rfid-complete-dialog .rfid-note{padding:12px;background:#29313d;border-radius:8px;line-height:1.5}
 #rfid-complete-dialog .rfid-error{color:#ffb5a8;white-space:pre-wrap}
 @media(max-width:480px){#rfid-complete-dialog form{grid-template-columns:1fr}}
 `;document.body.append(style);
 function context(c){
  if(c.duplicate_uid)return t('Один UID виден в нескольких держателях. Проверьте расположение меток.','One UID appears at multiple holders. Check tag positions.');
  if(!c.locations.length)return t('Нет свежего чтения. Карточка сохранена.','No fresh reading. The card is saved.');
  return c.locations.map(l=>{
   const base=t('Держатель №','Holder #')+(Number(l.channel)+1)+' · T'+l.channel;
   return base+(l.manual_assignment?t(' · Уже назначена: ',' · Already assigned: ')+l.manual_assignment.name:'');
  }).join(' · ');
 }
 function open(c){
  if(dialog.open)return;
  const form=node('form'), heading=node('h2',t('Новая катушка','New spool'));
  heading.id='rfid-complete-title';dialog.setAttribute('aria-labelledby',heading.id);
  form.append(heading,node('p',title(c)+' · UID '+c.uid),node('p',context(c),'rfid-note'));
  const meta=c.metadata,inputs={};
  function field(key,label,value,required=false){
   const item=node('label'),input=node('input');input.name=key;input.value=value??'';input.required=required;input.maxLength=64;
   item.append(node('span',label),input);form.append(item);inputs[key]=input;
  }
  field('manufacturer',t('Производитель (если известен)','Manufacturer (if known)'),meta.manufacturer);
  field('material',t('Материал *','Material *'),meta.material,true);
  field('variant',t('Вариант материала','Material variant'),meta.variant_id);
  const colorField=node('div',undefined,'rfid-color-field');
  const colorCaption=node('span',t('Цвет','Color'));colorCaption.id='rfid-color-label';
  const colorRow=node('div',undefined,'rfid-color-row');
  const colorInput=node('input');colorInput.type='color';colorInput.name='color';colorInput.value=meta.color?'#'+meta.color:'#808080';
  colorInput.className='rfid-native-color';colorInput.tabIndex=-1;colorInput.setAttribute('aria-label',t('Выбрать цвет','Choose color'));inputs.color=colorInput;
  const colorKnown={checked:Boolean(meta.color)};
  const chooseColor=node('button',undefined,'rfid-color-choose');chooseColor.type='button';
  const swatch=node('span',undefined,'rfid-color-swatch');swatch.setAttribute('aria-hidden','true');
  chooseColor.append(swatch,node('span',t('Выбрать цвет','Choose color')));
  const colorStatus=node('span',undefined,'rfid-color-status');colorStatus.setAttribute('aria-live','polite');
  const clearColor=node('button',t('Убрать','Clear'),'rfid-color-clear');clearColor.type='button';clearColor.setAttribute('aria-label',t('Убрать выбранный цвет','Clear selected color'));
  const paintColor=()=>{
   swatch.classList.toggle('is-unknown',!colorKnown.checked);
   swatch.style.backgroundColor=colorKnown.checked?colorInput.value:'';
   colorStatus.textContent=colorKnown.checked?t('Цвет выбран','Color selected'):t('Цвет не указан','Color not specified');
   clearColor.hidden=!colorKnown.checked;
  };
  chooseColor.onclick=()=>colorInput.click();
  colorInput.onchange=()=>{colorKnown.checked=true;paintColor()};
  clearColor.onclick=()=>{colorKnown.checked=false;paintColor()};
  colorRow.append(chooseColor,colorStatus,clearColor,colorInput);colorField.append(colorCaption,colorRow);form.append(colorField);paintColor();
  form.append(node('p',meta.nominal_weight_g==null?
   t('Начальная масса не получена. Укажите начальный остаток.','Initial weight was not received. Enter the starting balance.'):
   t('Начальный остаток взят с метки. При необходимости измените его перед сохранением.','The starting balance comes from the tag. You can change it before saving.'),'rfid-note'));
  field('remaining_g',t('Начальный остаток, г *','Starting balance, g *'),meta.nominal_weight_g??'',true);
  Object.assign(inputs.remaining_g,{type:'number',min:'0',max:'100000',step:'0.001'});
  inputs.remaining_g.parentElement.style.gridColumn='1/-1';
  form.append(node('p',t('Далее остаток хранит Tracker по UID. Повторное чтение метки его не сбросит.','Tracker keeps the balance by UID. Reading the tag again will not reset it.')));
  const error=node('p',undefined,'rfid-error');error.setAttribute('role','alert');form.append(error);
  const footer=node('footer'),later=node('button',t('Позже','Later')),save=node('button',t('Сохранить катушку','Save spool'));
  later.type='button';later.onclick=()=>dialog.close();save.type='submit';footer.append(later,save);form.append(footer);
  form.onsubmit=async e=>{
   e.preventDefault();save.disabled=true;error.textContent='';
   try{
    const details=Object.fromEntries(Object.entries(inputs).map(([k,input])=>[k,input.value]));
    if(!colorKnown.checked)details.color='';
    await desktopCore('discovery_complete',{uid:c.uid,revision:c.revision,details});
    dialog.close();await loadData();
   }catch(e){error.textContent=e.message;save.disabled=false;}
  };
  dialog.replaceChildren(form);dialog.showModal();remember(c);
  (inputs.material.value?inputs.remaining_g:inputs.material).focus();
 }
 function render(data){
  const cards=data?.discovered_spools||[];
  latestCards=cards;
  queueMicrotask(nextPrompt);
  const table=el('spools-table'),signature=JSON.stringify([currentLang,cards]);
  if(table.dataset.discoverySignature===signature && table.querySelectorAll('.rfid-discovery-row').length===cards.length)return;
  table.dataset.discoverySignature=signature;
  banner.hidden=!cards.length;banner.replaceChildren();
  if(cards.length){
   banner.append(node('strong',t('Новые катушки RFID: ','New RFID spools: ')+cards.length),
    node('p',t('Проверьте данные новых катушек. Начальный остаток берётся с метки; его можно изменить.','Review the new spools. Their starting balance comes from the tag and can be edited.')));
   const view=node('button',t('Открыть библиотеку','Open library'));view.type='button';view.onclick=()=>el('nav-spools').click();banner.append(view);
  }
  for(const row of table.querySelectorAll('.rfid-discovery-row'))row.remove();
  for(const c of cards){
   const row=node('tr',undefined,'rfid-discovery-row');row.dataset.archived='false';
   row.dataset.search=[title(c),c.uid,c.metadata.material].join(' ');
   const identity=node('td'),group=node('div',undefined,'inventory-name'),copy=node('span');
   if(window.trackerSpoolArt)group.append(window.trackerSpoolArt(c.metadata.color?'#'+c.metadata.color:''));
   copy.append(node('strong',title(c)),node('small','UID '+c.uid),
    node('small',t('Проверьте данные','Review details')));group.append(copy);identity.append(group);
   const mass=node('td');mass.append(node('strong',c.metadata.nominal_weight_g==null?
    t('Укажите остаток','Enter balance'):displayGrams(c.metadata.nominal_weight_g)+' '+gramUnit()));
   if(c.metadata.nominal_weight_g!=null)mass.append(node('small',t('Начальный · с метки','Starting · from tag')));
   const actions=node('td'),button=node('button',t('Проверить данные','Review details'));
   button.type='button';button.onclick=()=>open(c);actions.append(button);
   row.append(identity,node('td',c.metadata.material||'—'),mass,node('td',context(c)),actions);table.append(row);
  }
 }
 const loaded=window.desktopInventoryLoaded;
 window.desktopInventoryLoaded=data=>{loaded?.(data);render(data)};
 const sidebar=renderSidebar;renderSidebar=data=>{sidebar(data);render(data)};
 if(desktopLatestData)render(desktopLatestData);
})();
