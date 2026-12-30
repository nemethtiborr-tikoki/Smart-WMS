(() => {
 const video=document.getElementById('camera');
 if(!video) return;
 const msg=document.getElementById('scanMessage');
 const startsHidden=video.hidden;
 let stream=null, active=false;
 const stop=()=>{active=false;if(stream)stream.getTracks().forEach(x=>x.stop());stream=null;video.srcObject=null;video.hidden=startsHidden;};
 // Scans once and hands the value to the callback.
 const scan=async onValue=>{
  if(active)return;
  if(!('BarcodeDetector' in window)){msg.textContent='Tento prehliadač nepodporuje BarcodeDetector. Použi Bluetooth/USB čítačku alebo ručný vstup.';return;}
  try {
   const detector=new BarcodeDetector({formats:['qr_code','code_128','ean_13','ean_8']});
   active=true;
   stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:'environment'},audio:false});
   video.srcObject=stream;video.hidden=false;await video.play();
   const step=async()=>{
    if(!active)return;
    try{const items=await detector.detect(video);if(items.length){stop();onValue(items[0].rawValue);return;}}
    catch(e){msg.textContent='Skenovanie: '+e.message;}
    requestAnimationFrame(step);
   };requestAnimationFrame(step);
  }catch(e){msg.textContent='Kameru sa nepodarilo spustiť: '+e.message;stop();}
 };
 const start=document.getElementById('startScan');
 if(start) start.addEventListener('click',()=>scan(v=>{window.location.href='/lookup?q='+encodeURIComponent(v);}));
 document.querySelectorAll('.scan-btn').forEach(btn=>btn.addEventListener('click',()=>scan(v=>{
  const input=document.getElementById(btn.dataset.input);input.value=v;input.form.requestSubmit();
 })));
 window.addEventListener('pagehide',stop);
})();
