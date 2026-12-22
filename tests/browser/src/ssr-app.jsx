import { useState } from "react";
export const App = () => {
  const [n, setN] = useState(0);
  return <main><h1>Los Ejemplo en Bogotá</h1><p>14 mar 2027 · Movistar Arena</p>
    <button onClick={() => { window.__did = "hydrated"; setN(n + 1); }}>Avisarme</button><p>Avisos: {n}</p></main>;
};
