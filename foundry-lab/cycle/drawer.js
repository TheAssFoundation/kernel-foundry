// All information views share one native modal. Keep the normal Escape and focus behavior.
const infoDialog=el('drawer');
let drawerRevision=0,pressedBackdrop=false;
function onBackdrop(event){
 if(event.target!==infoDialog)return false;
 const r=infoDialog.getBoundingClientRect();
 return event.clientX<r.left||event.clientX>=r.right||event.clientY<r.top||event.clientY>=r.bottom;
}
infoDialog.addEventListener('pointerdown',event=>{
 pressedBackdrop=event.isPrimary&&event.button===0&&onBackdrop(event);
});
infoDialog.addEventListener('pointercancel',()=>{pressedBackdrop=false});
infoDialog.addEventListener('click',event=>{
 // A text selection, a scrollbar drag or a click on dialog padding must stay inside.
 const dismiss=pressedBackdrop&&event.button===0&&onBackdrop(event);
 pressedBackdrop=false;
 if(dismiss)infoDialog.close();
});
el('drawerClose').onclick=()=>infoDialog.close();
function drawer(title,html){
 ++drawerRevision;
 pressedBackdrop=false;
 str('drawTitle',title);
 put('drawBody',html);
 if(!infoDialog.open)infoDialog.showModal();
 el('drawBody').scrollTop=0;
}
