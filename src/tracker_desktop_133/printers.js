// A single printer context for the original overview, inventory and history.
(()=>{
 const text=(ru,en,de,uk,es)=>({ru,en,de,uk,es}[currentLang]||en);
 const row=node('div');row.id='desktop-printer-context';row.style.cssText='display:flex;align-items:center;gap:12px;margin:-8px 0 24px;flex-wrap:wrap';
 const label=node('label'),picker=node('select'),status=node('span');picker.id='desktop-printer-picker';picker.style.cssText='flex:0 1 320px;max-width:100%;min-width:0';label.htmlFor=picker.id;status.className='subtitle';status.id='desktop-printer-connection';status.setAttribute('role','status');
 row.append(label,picker,status);document.querySelector('.header-bar').after(row);
 const base=window.desktopInventoryLoaded;
 window.desktopInventoryLoaded=data=>{
  base(data);
  label.textContent=text('Принтер','Printer','Drucker','Принтер','Impresora');
  picker.replaceChildren();
  for(const p of data.printers){const o=node('option',p.name);o.value=p.id;picker.append(o)}
  picker.value=data.selected_printer;picker.disabled=!data.printers.length;
  window.desktopPrinterConnection(data);
 };
 window.desktopPrinterConnection=data=>{
  status.dataset.connected=data.monitor.connected?'true':'false';
  const caption=data.monitor.connected?
   text('Подключён','Connected','Verbunden','Підключено','Conectada'):
   data.monitor.state==='disabled'?text('Подключения остановлены','Connections stopped','Verbindungen gestoppt','Підключення зупинені','Conexiones detenidas'):text('Нет связи с принтером','Printer offline','Drucker offline','Немає зв’язку з принтером','Impresora sin conexión');
  if(status.textContent!==caption)status.textContent=caption;
 };
 picker.onchange=()=>act(async()=>{
  const selected=picker.value;picker.disabled=true;
  try{await api('/api/select_printer',{selected_printer:selected});await loadData();await window.refreshSliceForecast?.(false)}
  finally{picker.disabled=false;picker.value=desktopFormData?.selected_printer||''}
 });
})();
