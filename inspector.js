(()=>{"use strict";
 const setup=window.__AFX_PREVIEW;if(!setup)return;
 let mode=true,selected=null,overlay=document.createElement("div");
 Object.assign(overlay.style,{position:"fixed",pointerEvents:"none",zIndex:"2147483647",border:"2px solid #4ef0bd",boxShadow:"0 0 0 2px #0a433677",display:"none",borderRadius:"3px"});
 document.documentElement.appendChild(overlay);
 const describe=e=>{const c=getComputedStyle(e),r=e.getBoundingClientRect();return {
 id:setup.id,file:setup.file,static:setup.static,sha256:setup.sha256,ref:e.getAttribute("data-afx-ref"),tag:e.tagName.toLowerCase(),idAttr:e.id||"",className:typeof e.className==="string"?e.className:"",text:e.children.length===0?(e.textContent||"").slice(0,10000):"",style:e.getAttribute("style")||"",href:e.getAttribute("href")||"",src:e.getAttribute("src")||"",prev:e.previousElementSibling?.getAttribute("data-afx-ref")||null,next:e.nextElementSibling?.getAttribute("data-afx-ref")||null,computed:{color:c.color,backgroundColor:c.backgroundColor,fontSize:c.fontSize,padding:c.padding,margin:c.margin,width:c.width,height:c.height,display:c.display},rect:{x:r.x,y:r.y,width:r.width,height:r.height}}};
 function outline(e){if(!e||e===overlay){overlay.style.display="none";return}const r=e.getBoundingClientRect();Object.assign(overlay.style,{display:"block",left:r.left+"px",top:r.top+"px",width:r.width+"px",height:r.height+"px"});}
 document.addEventListener("pointermove",e=>{if(mode)outline(e.target)},true);
 document.addEventListener("click",e=>{if(!mode)return;e.preventDefault();e.stopImmediatePropagation();selected=e.target;outline(selected);window.__AFX_NATIVE_SELECTION={type:"afx-selection",nonce:Date.now(),...describe(selected)};if(parent!==window)parent.postMessage(window.__AFX_NATIVE_SELECTION,"*")},true);
 window.__AFX_SET_INSPECT=enabled=>{mode=!!enabled;if(!mode)overlay.style.display="none"}; window.addEventListener("message",e=>{if(e.source!==parent||e.data?.id!==setup.id)return;if(e.data.type==="afx-inspect"){mode=!!e.data.enabled;if(!mode)overlay.style.display="none"}});
 document.addEventListener("scroll",()=>{if(mode&&selected)outline(selected)},true);
 parent.postMessage({type:"afx-ready",id:setup.id,static:setup.static,file:setup.file},"*");
})();
