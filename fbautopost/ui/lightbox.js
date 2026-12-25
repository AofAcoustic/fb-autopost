// Click any picture in the app to open it in a popup. Zoom follows the cursor; click the empty
// area, the X or press Esc to close. Runs in the page itself, so opening it needs no rerun.
const CLICK_ZOOM = 2.5, MAX_ZOOM = 4;

const CSS = `
[data-testid="stImage"] img {cursor: zoom-in}
[data-testid="stFullScreenFrame"]:has([data-testid="stImage"]) [data-testid="stElementToolbar"] {display: none}
#fb-lightbox {position: fixed; inset: 0; z-index: 1000010; display: flex; align-items: center; justify-content: center;
  overflow: hidden; background: rgba(25,18,28,.88); cursor: pointer; animation: fb-lb-in .15s ease-out; touch-action: none}
#fb-lightbox img {width: auto; height: auto; max-width: 94vw; max-height: 92vh; border-radius: 10px; cursor: zoom-in;
  user-select: none; will-change: transform; transition: transform .16s ease-out}
#fb-lightbox.zoomed img {cursor: zoom-out}
#fb-lightbox button {position: absolute; top: 18px; right: 22px; z-index: 1; width: 46px; height: 46px; border: 0;
  border-radius: 50%; background: #fff; color: #2B2230; font-size: 22px; line-height: 1; cursor: pointer;
  box-shadow: 0 2px 10px rgba(0,0,0,.4)}
#fb-lightbox button:hover {background: #E0457B; color: #fff}
#fb-lightbox .tip {position: absolute; bottom: 12px; left: 50%; transform: translateX(-50%); padding: 5px 14px;
  border-radius: 99px; background: rgba(0,0,0,.6); color: #fff; font-size: 13px; white-space: nowrap; pointer-events: none}
#fb-lightbox.zoomed .tip {display: none}
@keyframes fb-lb-in {from {opacity: 0}}
@media (prefers-reduced-motion: reduce) {#fb-lightbox, #fb-lightbox img {animation: none; transition: none}}`;

let close = () => {};

function open(src) {
  close();
  const box = document.createElement("div");
  box.id = "fb-lightbox";
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-modal", "true");
  box.setAttribute("aria-label", "ดูภาพ");
  const img = document.createElement("img");
  img.src = src;
  img.draggable = false;
  const x = document.createElement("button");
  x.type = "button";
  x.textContent = "✕";
  x.setAttribute("aria-label", "ปิด");
  const tip = document.createElement("div");
  tip.className = "tip";
  tip.textContent = "คลิกภาพหรือหมุนล้อเมาส์เพื่อซูม · คลิกที่ว่างเพื่อปิด";
  box.append(img, x, tip);

  let zoom = 1;
  // The point under the cursor, measured on the unzoomed picture, stays the centre of the zoom:
  // moving the cursor across the picture therefore pans over all of it.
  const aim = (e) => {
    const w = img.offsetWidth, h = img.offsetHeight;
    if (!w || !h) return;
    const pct = (v) => Math.min(100, Math.max(0, v * 100));
    img.style.transformOrigin =
      `${pct((e.clientX - (innerWidth - w) / 2) / w)}% ${pct((e.clientY - (innerHeight - h) / 2) / h)}%`;
  };
  const setZoom = (z) => {
    zoom = Math.min(MAX_ZOOM, Math.max(1, z));
    img.style.transform = zoom > 1 ? `scale(${zoom})` : "";
    box.classList.toggle("zoomed", zoom > 1);
  };
  const before = document.activeElement;
  const onKey = (e) => {
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
    else if (e.key === "Tab") { e.preventDefault(); x.focus(); }
  };
  close = () => {
    document.removeEventListener("keydown", onKey, true);
    box.remove();
    close = () => {};
    before?.focus?.({preventScroll: true});
  };

  box.addEventListener("pointermove", aim);
  box.addEventListener("wheel", (e) => {
    e.preventDefault();
    aim(e);
    setZoom(zoom * Math.exp(-Math.max(-120, Math.min(120, e.deltaY)) * 0.002));
  }, {passive: false});
  box.addEventListener("click", (e) => {
    if (e.target !== img) return close();
    aim(e);
    setZoom(zoom > 1 ? 1 : CLICK_ZOOM);
  });
  document.addEventListener("keydown", onKey, true);
  document.body.append(box);
  x.focus({preventScroll: true});
}

export default function () {
  const style = document.createElement("style");
  style.textContent = CSS;
  document.head.append(style);
  const onClick = (e) => {
    const img = e.target.closest?.('[data-testid="stImage"] img');
    if (img) open(img.currentSrc || img.src);
  };
  // the filter preview lives in an iframe and asks for the popup by message
  const onMessage = (e) => {
    const src = e.data?.fbLightbox;
    if (typeof src === "string" && src.startsWith("data:image/jpeg;base64,")) open(src);
  };
  document.addEventListener("click", onClick);
  window.addEventListener("message", onMessage);
  return () => {
    document.removeEventListener("click", onClick);
    window.removeEventListener("message", onMessage);
    style.remove();
    close();
  };
}
