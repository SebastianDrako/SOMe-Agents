// Material UI: the options of a select and the dialog are rendered elsewhere in the document (portals).
import { useState } from "react";
import { createRoot } from "react-dom/client";
import { Button, Dialog, DialogActions, DialogContent, DialogTitle, FormControl, InputLabel, MenuItem, Select, Switch, FormControlLabel } from "@mui/material";
function App() {
  const [c, setC] = useState(""), [o, setO] = useState(false), [vip, setVip] = useState(false);
  return <div style={{ padding: 20 }}>
    <FormControl style={{ width: 200 }}><InputLabel id="l">Ciudad</InputLabel>
      <Select labelId="l" label="Ciudad" value={c} onChange={e => setC(e.target.value)}>
        {["Bogotá", "Lima", "Quito"].map(x => <MenuItem key={x} value={x}>{x}</MenuItem>)}</Select></FormControl>
    <FormControlLabel control={<Switch checked={vip} onChange={e => setVip(e.target.checked)} />} label="Zona VIP" />
    <Button variant="contained" disabled={!c} onClick={() => setO(true)}>Continuar</Button>
    <Dialog open={o} onClose={() => setO(false)}><DialogTitle>Confirmar compra</DialogTitle>
      <DialogContent>Concierto en {c}{vip ? " (VIP)" : ""}</DialogContent>
      <DialogActions><Button onClick={() => setO(false)}>Cancelar</Button>
        <Button onClick={() => { window.__did = c + (vip ? "-vip" : ""); setO(false); }}>Confirmar</Button></DialogActions></Dialog></div>;
}
createRoot(document.getElementById("root")).render(<App />);
