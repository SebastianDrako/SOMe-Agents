import * as T from "three";
const r = new T.WebGLRenderer(); r.setSize(500, 300); document.getElementById("root").append(r.domElement);
const s = new T.Scene(), c = new T.PerspectiveCamera(60, 5 / 3, .1, 10); c.position.z = 3;
const m = new T.Mesh(new T.BoxGeometry(), new T.MeshNormalMaterial()); s.add(m);
(function f() { m.rotation.y += .02; r.render(s, c); requestAnimationFrame(f); })();
