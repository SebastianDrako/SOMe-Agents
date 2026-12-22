import Chart from "chart.js/auto";
new Chart(document.querySelector("canvas"), { type: "bar", data: { labels: ["Bogotá", "Lima"], datasets: [{ label: "Boletas", data: [14000, 9000] }] } });
