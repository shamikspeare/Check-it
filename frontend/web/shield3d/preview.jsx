import { createRoot } from "react-dom/client";
import Shield3D from "./Shield3D.jsx";
import picture from "../shield.webp";

// ?over shows it on top of the hero picture, tilted as on the homepage, where the painted shield is.
const over = new URLSearchParams(location.search).has("over");

createRoot(document.getElementById("root")).render(over ? (
  <div style={{ position: "relative", width: "min(90vw, 860px)" }}>
    <img src={picture} alt="" style={{ display: "block", width: "100%", rotate: "7deg" }} />
    <Shield3D style={{ position: "absolute", left: "-14.5%", top: "3.5%", width: "72%" }} />
  </div>
) : <Shield3D style={{ width: "min(96vw, 96vh)" }} />);
