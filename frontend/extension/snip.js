// The snipping tool. background.js runs this function inside the page, so it can't use anything defined outside it.
// It shows a frozen picture of the tab, lets the user drag a box on it, and sends back only what is inside the box.

export async function selectArea(image) {
  const MIN_SIZE = 12; // smaller boxes are accidental clicks
  const NO_BOX = { left: -9, top: -9, width: 1, height: 1 }; // just off the page, so its shadow dims everything

  const bytes = Uint8Array.from(atob(image.split(",")[1]), (c) => c.charCodeAt(0));
  const picture = await createImageBitmap(new Blob([bytes], { type: "image/png" }));

  // A modal dialog sits above everything on the page. The closed shadow root keeps the picture hidden from the page's own scripts.
  const dialog = document.createElement("dialog");
  dialog.style.cssText = "all: initial; display: block; position: fixed; inset: 0; width: 100vw; height: 100vh;";
  const host = document.createElement("div");
  host.style.cssText = "all: initial; display: block; position: relative; width: 100%; height: 100%; overflow: hidden; cursor: crosshair; touch-action: none; user-select: none;";
  dialog.append(host);

  const canvas = document.createElement("canvas");
  canvas.width = picture.width;
  canvas.height = picture.height;
  canvas.style.cssText = "display: block; width: 100%; height: 100%;";
  canvas.getContext("2d").drawImage(picture, 0, 0);

  const box = document.createElement("div"); // its huge shadow dims everything outside it
  box.style.cssText = "position: absolute; outline: 2px solid #fff; box-shadow: 0 0 0 200vmax rgba(0, 0, 0, .5);";

  const hint = document.createElement("p");
  hint.textContent = "Drag a box around the text you want checked. Press Esc to cancel.";
  hint.style.cssText = "position: absolute; top: 16px; left: 50%; transform: translateX(-50%); margin: 0; padding: 10px 16px; border-radius: 8px; background: #141414; color: #fff; font: 15px/1.4 system-ui, sans-serif; pointer-events: none;";

  host.attachShadow({ mode: "closed" }).append(canvas, box, hint);

  const finish = (msg) => {
    if (!dialog.isConnected) return;
    chrome.runtime.onMessage.removeListener(onMessage);
    dialog.remove();
    chrome.runtime.sendMessage({ to: "background", ...msg });
  };
  const cancel = () => finish({ type: "snipCancelled" });
  const onMessage = (msg) => { if (msg.type === "cancelSnip") cancel(); }; // Cancel or Esc in the side panel
  chrome.runtime.onMessage.addListener(onMessage);
  dialog.onclose = cancel; // Esc on the page

  let from = null;
  const area = (e) => {
    const x = Math.min(Math.max(e.clientX, 0), host.clientWidth);
    const y = Math.min(Math.max(e.clientY, 0), host.clientHeight);
    return { left: Math.min(x, from.x), top: Math.min(y, from.y), width: Math.abs(x - from.x), height: Math.abs(y - from.y) };
  };
  const show = (a) => { for (const side of ["left", "top", "width", "height"]) box.style[side] = `${a[side]}px`; };
  show(NO_BOX);

  host.onpointerdown = (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    from = { x: e.clientX, y: e.clientY };
    host.setPointerCapture(e.pointerId);
    hint.style.display = "none";
  };
  host.onpointermove = (e) => { if (from) show(area(e)); };
  host.onpointerup = (e) => {
    if (!from) return;
    const a = area(e);
    from = null;
    if (a.width < MIN_SIZE || a.height < MIN_SIZE) return show(NO_BOX);

    const scaleX = canvas.width / host.clientWidth, scaleY = canvas.height / host.clientHeight; // picture pixels per page pixel
    const cut = document.createElement("canvas");
    cut.width = Math.round(a.width * scaleX);
    cut.height = Math.round(a.height * scaleY);
    cut.getContext("2d").drawImage(canvas, a.left * scaleX, a.top * scaleY, cut.width, cut.height, 0, 0, cut.width, cut.height);
    finish({ type: "snipped", image: cut.toDataURL("image/jpeg", 0.95) });
  };

  document.documentElement.append(dialog);
  dialog.showModal();
}
