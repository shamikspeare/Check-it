import { useEffect, useRef } from "react";

/**
 * The 3D shield with lightning, on a transparent square. Give it a width (or a class) and lay it over anything.
 * The shield itself fills about 63% of the square's height; the rest is room for the glow and the bolts.
 * Hovering tilts it and draws a bolt to the pointer; dragging spins it. Only the shield itself catches the pointer.
 * three.js is downloaded separately, after the page has loaded, so it does not hold up the rest of the page.
 */
export default function Shield3D({ className, style }) {
  const box = useRef(null);

  useEffect(() => {
    let remove, gone = false;
    import("./shield-scene.js")
      .then(({ mountShield }) => { if (!gone) remove = mountShield(box.current); })
      .catch((error) => console.warn("The 3D shield could not start:", error)); // no WebGL: the space stays empty
    return () => { gone = true; remove?.(); };
  }, []);

  return <div ref={box} className={className} style={{ position: "relative", aspectRatio: "1", pointerEvents: "none", ...style }} aria-hidden="true" />;
}
