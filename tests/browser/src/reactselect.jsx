import { useState } from "react";
import { createRoot } from "react-dom/client";
import Select from "react-select";
const cities = ["Bogotá", "Medellín", "Lima", "Quito", "Santiago", "Buenos Aires"].map(c => ({ value: c, label: c }));
function App() {
  const [v, setV] = useState(null);
  return <div style={{ width: 320, padding: 20 }}><p>¿Dónde quieres verlos?</p>
    <Select options={cities} value={v} placeholder="Elige una ciudad" onChange={x => { setV(x); window.__did = x.value; }} />
    <p>{v ? `Mostrando fechas en ${v.label}` : ""}</p></div>;
}
createRoot(document.getElementById("root")).render(<App />);
