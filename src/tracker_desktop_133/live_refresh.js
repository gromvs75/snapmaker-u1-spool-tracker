// Reconcile the complete read model, not just the overview, on the existing poll.
// Rendering never submits assignments or changes balances.
(()=>{
 let rendered='',baseline=new Map(),rendering=false;
 const value=e=>e.type==='checkbox'||e.type==='radio'?e.checked:e.value;
 const editable=e=>e.matches('input,select,textarea')&&!e.closest('dialog')&&
  e.type!=='search'&&!['desktop-archive-view','lang-picker','desktop-printer-picker'].includes(e.id);
 const controls=()=>[...document.querySelectorAll('input,select,textarea')].filter(editable);
 const signature=d=>JSON.stringify({
  printer:d.selected_printer,printers:d.printers,settings:d.settings_revision,
  spools:d.spools,slots:d.slots,status:d.slot_status,discovered:d.discovered_spools,
  observations:d.observations,connections:d.connections,
  monitor:[d.monitor?.connected,d.monitor?.state],
  // Observation ages/sequences change every poll, but are not form changes.
  channels:Object.fromEntries(Object.entries(d.uid_channels||{}).map(([id,c])=>[id,{
   state:c.state,channels:Object.fromEntries(Object.entries(c.channels||{}).map(([n,v])=>[n,[v.state,v.uid]]))
  }]))
 });
 const loaded=window.desktopInventoryLoaded;
 window.desktopInventoryLoaded=data=>{
  rendering=true;
  try{
   loaded(data);
   rendered=signature(data);
   baseline=new Map(controls().map(e=>[e,value(e)]));
  }finally{rendering=false}
 };
 window.desktopRefreshInventory=async data=>{
  // Connection/RFID health is live even while a form draft is protected.
  window.desktopUidStatus?.(data);
  if(rendering||fullLoadInFlight||!desktopFormData||signature(data)===rendered)return;
  // A full refresh must not erase a draft, close a picker, or steal typing focus.
  if(document.querySelector('dialog[open],[role="combobox"][aria-expanded="true"]'))return;
  const active=document.activeElement;
  if(active&&editable(active))return;
  if([...baseline].some(([e,v])=>e.isConnected&&value(e)!==v))return;
  // Use this poll's snapshot: no second request and no additional printer scan.
  await loadData(data);
 };
})();
