import * as d3 from "d3";
const data = [["Bogotá", 14000], ["Lima", 9000], ["Quito", 7000]];
const svg = d3.select("#root").append("svg").attr("width", 500).attr("height", 260);
const x = d3.scaleBand(data.map(d => d[0]), [40, 480]).padding(.2), y = d3.scaleLinear([0, 15000], [220, 20]);
svg.append("text").attr("x", 40).attr("y", 14).text("Boletas vendidas por ciudad");
svg.append("g").attr("transform", "translate(0,220)").call(d3.axisBottom(x));
const g = svg.selectAll("g.bar").data(data).join("g").attr("class", "bar").on("click", (_, d) => { window.__did = d[0]; });
g.append("rect").attr("x", d => x(d[0])).attr("y", d => y(d[1])).attr("width", x.bandwidth()).attr("height", d => 220 - y(d[1])).attr("fill", "steelblue");
g.append("text").attr("x", d => x(d[0]) + 30).attr("y", d => y(d[1]) - 4).text(d => d[1]);
