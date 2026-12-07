// Presentation only. The original select remains the form's spool-ID owner.
// A color is never used to match, assign, or account for a physical spool.
(()=>{
 let opened=null,instances=[],nextId=0;
 const live=new Set();
 new MutationObserver(()=>{for(const item of live)if(!item.select.isConnected)item.destroy()}).observe(document.body,{childList:true,subtree:true});
 const t=desktopText;
 function close(){if(opened){opened.close();opened=null}}
 document.addEventListener('pointerdown',event=>{
  if(opened&&!opened.contains(event.target))close();
 });
 document.addEventListener('focusin',event=>{
  if(opened&&!opened.contains(event.target))close();
 });
 window.addEventListener('resize',()=>opened?.position());
 document.addEventListener('scroll',event=>{
  if(opened&&!opened.popup.contains(event.target))opened.position();
 },true);

 function enhance(select,spools,label){
  const head=label||(/^slot_\d+$/.test(select.name)?'T'+(Number(select.name.split('_')[1])-1):t('Катушка','Spool','Spule','Котушка','Bobina'));
  select.classList.add('spool-picker-native');
  const button=node('button',undefined,'spool-picker-trigger');button.type='button';
  button.id='spool-picker-'+(++nextId);button.setAttribute('role','combobox');
  button.setAttribute('aria-haspopup','listbox');button.setAttribute('aria-expanded','false');
  const popup=node('div',undefined,'spool-picker-popup');popup.hidden=true;
  popup.id=button.id+'-options';popup.setAttribute('role','listbox');popup.setAttribute('aria-label',head);
  button.setAttribute('aria-controls',popup.id);
  select.hidden=true;select.after(button);document.body.append(popup);
  let active=select.value,search='',searchedAt=0;
  const options=()=>[...select.options].filter(o=>!o.disabled);
  function colorLabel(id){
   const spool=spools[id];if(!spool)return '';
   return validColor(spool.color)?t('Цвет ','Color ','Farbe ','Колір ','Color ')+spool.color:
    t('Цвет не задан','Color not set','Farbe nicht festgelegt','Колір не задано','Color sin definir');
  }
  function contents(option){
   const nodes=[],spool=spools[option.value];
   if(spool){
    const dot=node('span',undefined,'spool-picker-dot');dot.setAttribute('aria-hidden','true');
    if(validColor(spool.color))dot.style.backgroundColor=spool.color;
    else dot.classList.add('spool-picker-dot-unknown');
    dot.title=colorLabel(option.value);nodes.push(dot);
   }
   nodes.push(node('span',option.textContent,'spool-picker-label'));return nodes;
  }
  function paintButton(){
   const option=select.selectedOptions[0];if(!option)return;
   button.replaceChildren(...contents(option));
   const arrow=node('span','⌄','spool-picker-arrow');arrow.setAttribute('aria-hidden','true');button.append(arrow);
   button.setAttribute('aria-label',[head,option.textContent,colorLabel(option.value)].filter(Boolean).join(': '));
   button.disabled=select.disabled;
  }
  function highlight(scroll=false){
   for(const row of popup.children){
    row.dataset.active=String(row.dataset.value===active);
    if(row.dataset.value===active){
     button.setAttribute('aria-activedescendant',row.id);
     if(scroll)row.scrollIntoView({block:'nearest'});
    }
   }
  }
  function choose(value){
   select.value=value;
   select.dispatchEvent(new Event('change',{bubbles:true}));
   close();button.focus();
  }
  function render(){
   popup.replaceChildren();
   options().forEach((option,index)=>{
    const row=node('div',undefined,'spool-picker-option');row.id=popup.id+'-'+index;
    row.dataset.value=option.value;row.setAttribute('role','option');
    row.setAttribute('aria-selected',String(option.selected));
    row.setAttribute('aria-label',[option.textContent,colorLabel(option.value)].filter(Boolean).join(', '));
    row.append(...contents(option));
    const mark=node('span',option.selected?'✓':'','spool-picker-check');mark.setAttribute('aria-hidden','true');row.append(mark);
    row.addEventListener('pointerdown',event=>event.preventDefault());
    row.addEventListener('click',()=>choose(option.value));popup.append(row);
   });
   if(!options().some(o=>o.value===active))active=select.value;
   highlight();
  }
  function position(){
   if(popup.hidden)return;
   const r=button.getBoundingClientRect(),margin=8,gap=4;
   // Close if scrolling removes the control from the visible page.
   if(r.bottom<0||r.top>innerHeight){close();return}
   const width=Math.min(Math.max(r.width,340),innerWidth-margin*2);
   popup.style.width=width+'px';popup.style.left=Math.max(margin,Math.min(r.right-width,innerWidth-width-margin))+'px';
   const below=innerHeight-r.bottom-margin-gap,above=r.top-margin-gap;
   const up=below<Math.min(popup.scrollHeight,280)&&above>below;
   popup.style.maxHeight=Math.max(40,Math.min(320,up?above:below))+'px';
   popup.style.top=(up?Math.max(margin,r.top-popup.getBoundingClientRect().height-gap):r.bottom+gap)+'px';
  }
  const instance={select,button,popup,position,contains:target=>button.contains(target)||popup.contains(target),
   close(){popup.hidden=true;button.setAttribute('aria-expanded','false');button.removeAttribute('aria-activedescendant');search=''},
   destroy(){if(opened===instance)close();observer.disconnect();live.delete(instance);popup.remove();button.remove();select.hidden=false;select.classList.remove('spool-picker-native')}};
  function open(){
   close();(select.closest('dialog')||document.body).append(popup);opened=instance;active=select.value;search='';render();popup.hidden=false;
   button.setAttribute('aria-expanded','true');position();highlight(true);
  }
  button.addEventListener('click',()=>opened===instance?close():open());
  button.addEventListener('keydown',event=>{
   const wasOpen=opened===instance;
   if(event.key==='Tab'){close();return}
   if(event.key==='Escape'){if(wasOpen){event.preventDefault();event.stopPropagation();close()}return}
   if(['ArrowDown','ArrowUp','Home','End'].includes(event.key)){
    event.preventDefault();if(!wasOpen)open();
    const items=options();let index=items.findIndex(o=>o.value===active);
    if(event.key==='Home')index=0;
    else if(event.key==='End')index=items.length-1;
    else if(wasOpen)index=Math.max(0,Math.min(items.length-1,index+(event.key==='ArrowDown'?1:-1)));
    active=items[index]?.value??'';highlight(true);return;
   }
   if(event.key==='Enter'||(event.key===' '&&!search)){
    event.preventDefault();if(wasOpen)choose(active);else open();return;
   }
   if(event.key.length===1&&!event.ctrlKey&&!event.metaKey&&!event.altKey){
    event.preventDefault();if(!wasOpen)open();
    const now=Date.now();search=(now-searchedAt>700?'':search)+event.key.toLocaleLowerCase();searchedAt=now;
    const match=options().find(o=>o.textContent.toLocaleLowerCase().startsWith(search));
    if(match){active=match.value;highlight(true)}
   }
  });
  select.addEventListener('change',()=>{paintButton();if(opened===instance){active=select.value;render()}});
  // Polling updates balances in the native options; preserve a pending choice
  // and keyboard focus while reflecting the updated display text.
  const observer=new MutationObserver(()=>{paintButton();if(opened===instance){render();position()}});
  observer.observe(select,{childList:true,subtree:true,characterData:true,attributes:true});
  paintButton();live.add(instance);return instance;
 }
 window.desktopSpoolPicker=enhance;
 const loaded=window.desktopInventoryLoaded;
 window.desktopInventoryLoaded=data=>{
  close();instances.forEach(i=>i.destroy());instances=[];
  loaded(data);
  for(const row of el('slots-container').children){
   const select=row.querySelector('select');if(!select)continue;
   instances.push(enhance(select,data.spools));
   row.querySelector('.slot-color-choices')?.remove();
  }
 };
})();
