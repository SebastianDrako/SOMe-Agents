// Production React 19: hashed class names, clickable divs, no roles, no cursor style.
import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
function App() {
  const [shows, setShows] = useState(null), [country, setCountry] = useState(""), [picked, setPicked] = useState("");
  useEffect(() => { fetch("/api/tour?delay=400").then(r => r.json()).then(setShows); }, []);
  if (!shows) return <div className="css-1x2y">…</div>;
  return <div className="css-9az">
    <h2>Fechas</h2>
    <select value={country} onChange={e => setCountry(e.target.value)}>
      <option value="">Todos los países</option>{[...new Set(shows.map(s => s.country))].map(c => <option key={c}>{c}</option>)}
    </select>
    {shows.filter(s => !country || s.country === country).map(s => <div key={s.id} className="css-k3j">
      <div className="css-aa1"><span>{s.city}</span><span>{s.date}</span></div>
      <div className="css-bb2" onClick={() => { window.__did = s.id; setPicked(s.city); }}>Comprar</div>
    </div>)}
    {picked && <div className="css-toast">Elegiste {picked}</div>}
  </div>;
}
createRoot(document.getElementById("root")).render(<App />);
