import { AllCommunityModule, createGrid, ModuleRegistry } from "ag-grid-community";
ModuleRegistry.registerModules([AllCommunityModule]);
const rows = Array.from({ length: 5000 }, (_, i) => ({ city: i === 60 ? "Bogotá" : `Ciudad ${i}`, date: `día ${i}`, seats: i }));
createGrid(document.getElementById("root"), { rowData: rows, columnDefs: [
  { field: "city", headerName: "Ciudad", filter: true }, { field: "date", headerName: "Fecha" }, { field: "seats", headerName: "Sillas" }] });
