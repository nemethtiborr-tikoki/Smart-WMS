(() => {
  'use strict';
  const map = document.getElementById('visualMap');
  if (!map || map.dataset.canEdit !== '1') return;
  const status = document.getElementById('mapStatus');
  let drag = null;
  const clamp = (v, min, max) => Math.max(min, Math.min(max, v));
  const point = (event) => {
    const r = map.getBoundingClientRect();
    return {x: 100 * (event.clientX - r.left) / r.width, y: 100 * (event.clientY - r.top) / r.height};
  };
  const moveOnScreen = (node,x,y) => {
    node.style.left=x+'%'; node.style.top=y+'%';
  };
  map.addEventListener('pointerdown', e => {
    if (e.target.closest('a,button,input')) return;
    const el = e.target.closest('.draggable');
    if (!el || !map.contains(el)) return;
    const p = point(e);
    drag = {el, id:el.dataset.id, kind:el.dataset.kind, x:Number(el.dataset.x), y:Number(el.dataset.y), start:p, lastX:Number(el.dataset.x), lastY:Number(el.dataset.y)};
    el.setPointerCapture(e.pointerId);
    el.classList.add('moving');
    status.textContent='Presúvanie…';
    e.preventDefault();
  });
  map.addEventListener('pointermove',e => {
    if (!drag) return;
    const p=point(e), w=Number(drag.el.dataset.w),h=Number(drag.el.dataset.h);
    drag.lastX=clamp(Math.round(drag.x+p.x-drag.start.x),0,100-w);
    drag.lastY=clamp(Math.round(drag.y+p.y-drag.start.y),0,100-h);
    moveOnScreen(drag.el,drag.lastX,drag.lastY);
  });
  map.addEventListener('pointerup',async e => {
    if (!drag) return;
    const current=drag; drag=null;
    current.el.classList.remove('moving');
    if (current.lastX===current.x && current.lastY===current.y) {status.textContent='Bez zmeny';return;}
    status.textContent='Ukladám polohu…';
    const form=new URLSearchParams({_csrf:map.dataset.csrf,kind:current.kind,id:current.id,x:String(current.lastX),y:String(current.lastY)});
    try {
      const response=await fetch(map.dataset.moveUrl,{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:form.toString(),credentials:'same-origin'});
      const data=await response.json();
      if (!response.ok || !data.ok) throw new Error(data.error||'Ukladanie zlyhalo');
      current.el.dataset.x=String(data.x); current.el.dataset.y=String(data.y);
      status.textContent='Poloha uložená. '+(current.kind==='object'?'Obnov mapu pre aktualizáciu pozícií v regáli.':'');
      if (current.kind==='object') window.location.reload();
    } catch (error) {
      moveOnScreen(current.el,current.x,current.y);
      status.textContent='Chyba: '+error.message;
    }
  });
  map.addEventListener('pointercancel',() => {
    if(!drag) return;
    moveOnScreen(drag.el,drag.x,drag.y);
    drag.el.classList.remove('moving');
    drag=null;
    status.textContent='Presun zrušený';
  });
})();
