import { render } from "solid-js/web";
import { createSignal, createResource, For, Show } from "solid-js";
function App() {
  const [shows] = createResource(() => fetch("/api/tour?delay=300").then(r => r.json()));
  const [n, setN] = createSignal({});
  return <div><Show when={shows()} fallback={<p>Cargando…</p>}><For each={shows()}>{s =>
    <div class="show"><span>{s.city}</span> <span>{s.date}</span>
      <i class="minus" onClick={() => setN(v => ({ ...v, [s.id]: (v[s.id] || 0) - 1 }))}>−</i>
      <em>{n()[s.id] || 0} boletas</em>
      <i class="plus" onClick={() => { setN(v => ({ ...v, [s.id]: (v[s.id] || 0) + 1 })); window.__did = s.id; }}>+</i></div>}</For></Show></div>;
}
render(() => <App />, document.getElementById("root"));
