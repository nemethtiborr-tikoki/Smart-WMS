(() => {
 const btn=document.getElementById('startScan');
 if(!btn) return;
 let stream=null, active=false;
 btn.addEventListener('click',async()=>{
  const msg=document.getElementById('scanMessage');
  const video=document.getElementById('camera');
  if(!('BarcodeDetector' in window)){msg.textContent='Tento prehliadač nepodporuje BarcodeDetector. Použi Bluetooth/USB čítačku alebo ručný vstup.';return;}
  try {
   const detector=new BarcodeDetector({formats:['qr_code','code_128','ean_13','ean_8']});
   stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:'environment'},audio:false});
   video.srcObject=stream;await video.play();active=true;btn.disabled=true;
   const step=async()=>{
    if(!active)return;
    try{const items=await detector.detect(video);if(items.length){active=false;stream.getTracks().forEach(x=>x.stop());const value=items[0].rawValue;window.location.href='/lookup?q='+encodeURIComponent(value);return;}}
    catch(e){msg.textContent='Skenovanie: '+e.message;}
    requestAnimationFrame(step);
   };requestAnimationFrame(step);
  }catch(e){msg.textContent='Kameru sa nepodarilo spustiť: '+e.message;if(stream)stream.getTracks().forEach(x=>x.stop());}
 });
 window.addEventListener('pagehide',()=>{active=false;if(stream)stream.getTracks().forEach(x=>x.stop());});
})();
