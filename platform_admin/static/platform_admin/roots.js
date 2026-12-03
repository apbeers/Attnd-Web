/* Platform → Architecture → Roots 3D (docs/system/platform-graph.md → Roots): the connection graph as a root system,
   drawn with WebGL 1 and no libraries. The positions come precomputed (platform_admin/graph_roots.py); this file only
   draws, picks (by colour id) and lights paths. The edges go to the GPU in a few big buffers, rebuilt only when a
   filter, the theme, the diff or the picked node changes.
   Reduced motion: no growth, no sap, no camera flights; the picture is drawn only when something changes.
   No WebGL: the 2D Trace link (the template's fallback) stays. */
(function () {
  'use strict';
  const root = document.querySelector('[data-roots]');
  if (!root) return;
  const canvas = root.querySelector('[data-roots-canvas]');
  const stage = root.querySelector('[data-roots-stage]');
  const statusEl = root.querySelector('[data-roots-status]');
  const labelsEl = root.querySelector('[data-roots-labels]');
  const tipEl = root.querySelector('[data-roots-tip]');
  const panel = root.querySelector('[data-roots-panel]');
  const panelBody = root.querySelector('[data-roots-panel-body]');
  const fallbackEl = root.querySelector('[data-roots-fallback]');
  const calm = window.matchMedia('(prefers-reduced-motion: reduce)');
  const darkQuery = window.matchMedia('(prefers-color-scheme: dark)');
  const DEPTH = 4;
  const say = (text) => { if (statusEl) statusEl.textContent = text; };

  const gl = canvas.getContext('webgl', { antialias: true, alpha: false, premultipliedAlpha: false });
  if (!gl) {
    stage.hidden = true;
    fallbackEl.hidden = false;
    return;
  }
  fallbackEl.hidden = true;

  // ---------------------------------------------------------------- matrices (column-major, like GL)
  function perspective(fovy, aspect, near, far) {
    const f = 1 / Math.tan(fovy / 2), nf = 1 / (near - far);
    return [f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) * nf, -1, 0, 0, 2 * far * near * nf, 0];
  }
  function lookAt(eye, at, up) {
    let zx = eye[0] - at[0], zy = eye[1] - at[1], zz = eye[2] - at[2];
    let l = Math.hypot(zx, zy, zz) || 1; zx /= l; zy /= l; zz /= l;
    let xx = up[1] * zz - up[2] * zy, xy = up[2] * zx - up[0] * zz, xz = up[0] * zy - up[1] * zx;
    l = Math.hypot(xx, xy, xz) || 1; xx /= l; xy /= l; xz /= l;
    const yx = zy * xz - zz * xy, yy = zz * xx - zx * xz, yz = zx * xy - zy * xx;
    return [xx, yx, zx, 0, xy, yy, zy, 0, xz, yz, zz, 0,
      -(xx * eye[0] + xy * eye[1] + xz * eye[2]), -(yx * eye[0] + yy * eye[1] + yz * eye[2]),
      -(zx * eye[0] + zy * eye[1] + zz * eye[2]), 1];
  }
  function mul(a, b) {
    const o = new Array(16);
    for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) {
      o[c * 4 + r] = a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3];
    }
    return o;
  }

  // ---------------------------------------------------------------- shaders
  const LINE_VS = `
    attribute vec3 aPos; attribute vec3 aOther; attribute float aEnd; attribute float aBirth;
    attribute vec4 aColor; attribute float aFlow;
    uniform mat4 uMVP; uniform float uGrow; uniform float uAlpha;
    varying vec4 vColor; varying float vFlow;
    void main() {
      float g = clamp((uGrow - aBirth) * 7.0, 0.0, 1.0);
      vec3 p = aEnd > 0.5 ? mix(aOther, aPos, g) : aPos;
      gl_Position = uMVP * vec4(p, 1.0);
      vColor = vec4(aColor.rgb, aColor.a * uAlpha * step(0.0001, g));
      vFlow = aFlow;
    }`;
  const LINE_FS = `
    precision mediump float;
    uniform float uTime; uniform float uSap;
    varying vec4 vColor; varying float vFlow;
    void main() {
      float a = vColor.a;
      if (uSap > 0.5) {
        float w = fract(vFlow - uTime);
        a *= 0.35 + 0.65 * smoothstep(0.55, 1.0, w);
      }
      gl_FragColor = vec4(vColor.rgb, a);
    }`;
  const POINT_VS = `
    attribute vec3 aPos; attribute float aSize; attribute vec4 aColor; attribute float aBirth;
    uniform mat4 uMVP; uniform float uGrow; uniform float uScale; uniform float uMin;
    varying vec4 vColor;
    void main() {
      float g = clamp((uGrow - aBirth) * 7.0, 0.0, 1.0);
      vec4 p = uMVP * vec4(aPos, 1.0);
      gl_Position = p;
      gl_PointSize = aSize > 0.0 ? max(uMin, aSize * uScale / p.w) * g : 0.0;
      vColor = aColor;
    }`;
  const POINT_FS = `
    precision mediump float;
    uniform float uPick;
    varying vec4 vColor;
    void main() {
      vec2 c = gl_PointCoord * 2.0 - 1.0;
      float d = dot(c, c);
      if (d > 1.0) discard;
      if (uPick > 0.5) { gl_FragColor = vColor; return; }
      float rim = smoothstep(1.0, 0.72, d);
      float light = 0.78 + 0.32 * (1.0 - d);
      gl_FragColor = vec4(vColor.rgb * light, vColor.a * rim);
    }`;
  function program(vs, fs) {
    const p = gl.createProgram();
    for (const [type, src] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
      const s = gl.createShader(type);
      gl.shaderSource(s, src);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
      gl.attachShader(p, s);
    }
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
    const info = { p, a: {}, u: {} };
    for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_ATTRIBUTES); i++) {
      const n = gl.getActiveAttrib(p, i).name; info.a[n] = gl.getAttribLocation(p, n);
    }
    for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) {
      const n = gl.getActiveUniform(p, i).name; info.u[n] = gl.getUniformLocation(p, n);
    }
    return info;
  }
  // The still part of the picture (connections, strands, points) is drawn into a texture and reused while only the
  // sap moves, so a picked node costs one textured quad and its own paths per frame.
  const BLIT_VS = `attribute vec2 aXY; varying vec2 vUV;
    void main() { vUV = aXY * 0.5 + 0.5; gl_Position = vec4(aXY, 0.0, 1.0); }`;
  const BLIT_FS = `precision mediump float; uniform sampler2D uTex; varying vec2 vUV;
    void main() { gl_FragColor = texture2D(uTex, vUV); }`;
  let LINES, POINTS, BLIT;
  try {
    LINES = program(LINE_VS, LINE_FS);
    POINTS = program(POINT_VS, POINT_FS);
    BLIT = program(BLIT_VS, BLIT_FS);
  } catch (err) {
    stage.hidden = true;
    fallbackEl.hidden = false;
    return;
  }

  // ---------------------------------------------------------------- colours from the theme tokens
  const probe = document.createElement('canvas');
  probe.width = probe.height = 1;
  const pctx = probe.getContext('2d', { willReadFrequently: true });
  function rgb(cssValue, fallback) {
    pctx.clearRect(0, 0, 1, 1);
    pctx.fillStyle = fallback || '#888';
    pctx.fillStyle = (cssValue || '').trim() || fallback || '#888';
    pctx.fillRect(0, 0, 1, 1);
    const d = pctx.getImageData(0, 0, 1, 1).data;
    return [d[0] / 255, d[1] / 255, d[2] / 255];
  }
  let colors = {};
  function readColors() {
    const cs = getComputedStyle(root);
    const names = ['server', 'api', 'db', 'ios', 'android', 'docs', 'external', 'up', 'down', 'added', 'removed', 'bg',
      'edge', 'picked'];
    colors = {};
    for (const n of names) colors[n] = rgb(cs.getPropertyValue('--roots-' + n));
  }

  // ---------------------------------------------------------------- data
  let G = null;            // the payload
  let N = 0, E = 0;
  let pos, birth, kindOf, filterOf, parentOf, eFrom, eTo, eKind;
  let outStart, outList, inStart, inList;  // CSR adjacency (edge indexes)
  const state = {
    filters: new Set(), edgeKinds: new Set(), picked: -1, hover: -1, up: new Map(), down: new Map(), walked: [],
    diff: null, ghosts: [], showEdges: true,
  };

  function csr(keys) {
    const start = new Int32Array(N + 1);
    for (let i = 0; i < E; i++) start[keys[i] + 1]++;
    for (let i = 0; i < N; i++) start[i + 1] += start[i];
    const fill = start.slice(0, N);
    const list = new Int32Array(E);
    for (let i = 0; i < E; i++) list[fill[keys[i]]++] = i;
    return [start, list];
  }

  function nodeVisible(i) { return state.filters.has(filterOf[i]); }
  function edgeVisible(e) {
    return state.edgeKinds.has(eKind[e]) && nodeVisible(eFrom[e]) && nodeVisible(eTo[e]);
  }

  // ---------------------------------------------------------------- GPU buffers
  function buffer(data) {
    const b = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, b);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    return b;
  }
  // A line set: interleaved [pos3, other3, end1, birth1, color4, flow1] = 13 floats per vertex.
  const STRIDE = 13;
  class Lines {
    constructor() { this.buf = gl.createBuffer(); this.count = 0; this.data = new Float32Array(0); this.n = 0; }
    begin(maxSegments) {
      if (this.data.length < maxSegments * 2 * STRIDE) this.data = new Float32Array(maxSegments * 2 * STRIDE);
      this.n = 0;
    }
    seg(ax, ay, az, bx, by, bz, birthV, c, alpha, f0, f1) {
      const d = this.data;
      let o = this.n * STRIDE;
      d[o] = ax; d[o + 1] = ay; d[o + 2] = az; d[o + 3] = ax; d[o + 4] = ay; d[o + 5] = az; d[o + 6] = 0; d[o + 7] = birthV;
      d[o + 8] = c[0]; d[o + 9] = c[1]; d[o + 10] = c[2]; d[o + 11] = alpha; d[o + 12] = f0;
      o += STRIDE;
      d[o] = bx; d[o + 1] = by; d[o + 2] = bz; d[o + 3] = ax; d[o + 4] = ay; d[o + 5] = az; d[o + 6] = 1; d[o + 7] = birthV;
      d[o + 8] = c[0]; d[o + 9] = c[1]; d[o + 10] = c[2]; d[o + 11] = alpha; d[o + 12] = f1;
      this.n += 2;
    }
    // A curve from a to b through a control point, as `steps` segments that grow in one after another.
    curve(a, b, ctrl, b0, b1, c, alpha, steps, flowScale) {
      let px = a[0], py = a[1], pz = a[2];
      for (let s = 1; s <= steps; s++) {
        const t = s / steps, u = 1 - t;
        const x = u * u * a[0] + 2 * u * t * ctrl[0] + t * t * b[0];
        const y = u * u * a[1] + 2 * u * t * ctrl[1] + t * t * b[1];
        const z = u * u * a[2] + 2 * u * t * ctrl[2] + t * t * b[2];
        const bt = b0 + (b1 - b0) * ((s - 1) / steps);
        this.seg(px, py, pz, x, y, z, bt, c, alpha, (s - 1) / steps * flowScale, t * flowScale);
        px = x; py = y; pz = z;
      }
    }
    upload() {
      gl.bindBuffer(gl.ARRAY_BUFFER, this.buf);
      gl.bufferData(gl.ARRAY_BUFFER, this.data.subarray(0, this.n * STRIDE), gl.DYNAMIC_DRAW);
      this.count = this.n;
    }
    draw(alpha, sap) {
      if (!this.count) return;
      const P = LINES;
      gl.bindBuffer(gl.ARRAY_BUFFER, this.buf);
      const F = 4 * STRIDE;
      const at = (name, size, off) => {
        const loc = P.a[name];
        if (loc === undefined || loc < 0) return;
        gl.enableVertexAttribArray(loc);
        gl.vertexAttribPointer(loc, size, gl.FLOAT, false, F, off * 4);
      };
      at('aPos', 3, 0); at('aOther', 3, 3); at('aEnd', 1, 6); at('aBirth', 1, 7); at('aColor', 4, 8); at('aFlow', 1, 12);
      gl.uniform1f(P.u.uAlpha, alpha);
      gl.uniform1f(P.u.uSap, sap ? 1 : 0);
      gl.drawArrays(gl.LINES, 0, this.count);
    }
  }
  const strands = new Lines(), links = new Lines(), lit = new Lines(), diffLines = new Lines();
  let version = 0;  // bumped whenever a buffer changes: the cached scene is redrawn
  let pointBuf = { pos: null, birth: null, size: null, color: null, pick: null };
  let ghostBuf = null;

  function tone(i) { return colors[G.filters[filterOf[i]].id] || colors.server; }
  function xyz(i) { return [pos[3 * i], pos[3 * i + 1], pos[3 * i + 2]]; }

  function buildStrands() {
    version++;
    strands.begin(N * 10 + 64);
    // The trunk: a bundle of vertical strands round the axis.
    const bark = colors.api;
    for (let k = 0; k < 36; k++) {
      const a = (k / 36) * Math.PI * 2, r = 6 + (k % 4) * 3;
      const x = Math.cos(a) * r, z = Math.sin(a) * r;
      strands.curve([x * 2.6, -70, z * 2.6], [x * 0.8, 95, z * 0.8], [x, 10, z], 0, 0.05, bark, 0.8, 6, 1);
    }
    for (let i = 0; i < N; i++) {
      if (!nodeVisible(i)) continue;
      const f = G.filters[filterOf[i]].id;
      if (f === 'docs' || f === 'external') continue;
      const p = parentOf[i];
      const b = xyz(i);
      const c = tone(i);
      const isDiffDim = state.diff && !state.diff.added.has(i) && !state.diff.flagged.has(i);
      const alpha = isDiffDim ? 0.12 : 0.5;
      if (f === 'api') {  // the trunk's own nodes: a short twig in to the axis
        strands.seg(b[0] * 0.25, b[1], b[2] * 0.25, b[0], b[1], b[2], birth[i], c, alpha, 0, 1);
        continue;
      }
      let a;
      if (p >= 0 && nodeVisible(p)) a = xyz(p);
      else {
        const up = b[1] > 0;
        const ang = Math.atan2(b[2], b[0]);
        a = [Math.cos(ang) * 18, up ? 70 : -20, Math.sin(ang) * 18];
      }
      // Roots bend outward first, then down; the canopy rises, then spreads.
      const ctrl = b[1] < a[1]
        ? [b[0] * 0.85 + a[0] * 0.15, a[1] - (a[1] - b[1]) * 0.15, b[2] * 0.85 + a[2] * 0.15]
        : [a[0] * 0.8 + b[0] * 0.2, b[1] - (b[1] - a[1]) * 0.1, a[2] * 0.8 + b[2] * 0.2];
      const b0 = p >= 0 ? birth[p] : Math.max(0, birth[i] - 0.12);
      strands.curve(a, b, ctrl, b0, birth[i], c, alpha, 7, 1);
    }
    strands.upload();
  }

  function buildLinks() {
    version++;
    links.begin(E + 1);
    if (state.showEdges) {
      const c = colors.edge;
      const docs = G.edge_kinds.indexOf('described_by');
      for (let e = 0; e < E; e++) {
        if (!edgeVisible(e)) continue;
        const a = eFrom[e], b = eTo[e];
        // docs edges converge on a few docs: fainter, or they hide the rest
        const alpha = (state.diff ? 0.02 : 0.045) * (eKind[e] === docs ? 0.35 : 1);
        links.seg(pos[3 * a], pos[3 * a + 1], pos[3 * a + 2], pos[3 * b], pos[3 * b + 1], pos[3 * b + 2],
          Math.max(birth[a], birth[b]), c, alpha, 0, 1);
      }
    }
    links.upload();
  }

  function buildPoints() {
    version++;
    const size = new Float32Array(N), color = new Float32Array(N * 4);
    for (let i = 0; i < N; i++) {
      const f = G.filters[filterOf[i]].id;
      let s = { api: 5, server: 4, db: 3, ios: 4.5, android: 4.5, docs: 3.5, external: 7 }[f] || 4;
      const k = G.kinds[kindOf[i]].id;
      if (k === 'db:table' || k === 'api:endpoint' || k.endsWith(':page')) s *= 1.6;
      if (k === 'db:column') s *= 0.8;
      let c = tone(i), a = 1;
      if (state.diff) {
        if (state.diff.added.has(i)) { c = colors.added; s *= 1.8; }
        else if (state.diff.flagged.has(i)) { c = colors.removed; s *= 1.8; }
        else a = 0.22;
      }
      if (state.picked >= 0) {
        if (i === state.picked) { s *= 2.6; c = colors.picked; a = 1; }
        else if (state.up.has(i)) { s *= 1.7; c = colors.up; a = 1; }
        else if (state.down.has(i)) { s *= 1.7; c = colors.down; a = 1; }
        else a = Math.min(a, 0.3);
      }
      size[i] = nodeVisible(i) ? s : 0;
      color.set([c[0], c[1], c[2], a], i * 4);
    }
    gl.bindBuffer(gl.ARRAY_BUFFER, pointBuf.size); gl.bufferData(gl.ARRAY_BUFFER, size, gl.DYNAMIC_DRAW);
    gl.bindBuffer(gl.ARRAY_BUFFER, pointBuf.color); gl.bufferData(gl.ARRAY_BUFFER, color, gl.DYNAMIC_DRAW);
  }

  // The picked node's paths (the 2D Trace's walk: graph.trace in platform_admin/graph.py), drawn as arcs whose
  // "sap" flows the way the data does.
  const FLOW = {};
  const CONTROL = new Set();
  function walk(start) {
    const up = new Map(), down = new Map(), walked = new Map();
    for (const dir of ['up', 'down']) {
      const seen = new Set([start]);
      const control = new Set();
      let frontier = [start];
      const levels = dir === 'up' ? up : down;
      for (let level = 1; level <= DEPTH && frontier.length; level++) {
        const found = [];
        for (const nid of frontier) {
          const visit = (e, other, fwdStep) => {
            const flow = FLOW[eKind[e]];
            if (!flow || !state.edgeKinds.has(eKind[e]) || !nodeVisible(other)) return;
            if ((flow === 'fwd') !== fwdStep) return;
            if (control.has(nid) && !CONTROL.has(eKind[e])) return;
            walked.set(e, dir);
            if (!seen.has(other)) {
              seen.add(other);
              found.push(other);
              const k = G.edge_kinds[eKind[e]];
              if (k === 'writes' || k === 'reads' || control.has(nid)) control.add(other);
            }
          };
          // downstream: forward along fwd edges (from → to), backward along rev edges; upstream the other way
          for (let x = outStart[nid]; x < outStart[nid + 1]; x++) {
            const e = outList[x];
            visit(e, eTo[e], dir === 'down');
          }
          for (let x = inStart[nid]; x < inStart[nid + 1]; x++) {
            const e = inList[x];
            visit(e, eFrom[e], dir === 'up');
          }
        }
        const kept = found.slice(0, 160);
        for (const o of kept) levels.set(o, level);
        frontier = kept;
      }
    }
    return { up, down, walked };
  }

  function buildLit() {
    lit.begin(state.walked.length * 10 + 1);
    const keep = new Set([state.picked, ...state.up.keys(), ...state.down.keys()]);
    for (const [e, dir] of state.walked) {
      const a = eFrom[e], b = eTo[e];
      if (!keep.has(a) || !keep.has(b)) continue;
      // the data flows from `src` to `dst`
      const fwd = FLOW[eKind[e]] === 'fwd';
      const src = fwd ? a : b, dst = fwd ? b : a;
      const pa = xyz(src), pb = xyz(dst);
      const mid = [(pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2 + 18, (pa[2] + pb[2]) / 2];
      const len = Math.hypot(pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]);
      lit.curve(pa, pb, mid, 0, 0, dir === 'up' ? colors.up : colors.down, 0.95, 9, Math.max(1, len / 60));
    }
    lit.upload();
  }

  function buildDiff() {
    version++;
    diffLines.begin(1);
    ghostBuf = null;
    if (!state.diff) { diffLines.upload(); return; }
    const d = state.diff;
    diffLines.begin(d.edgesAdded.length + d.edgesRemoved.length + 1);
    const at = (id) => (d.index.has(id) ? xyz(d.index.get(id)) : d.ghostPos.get(id));
    for (const [list, c] of [[d.edgesAdded, colors.added], [d.edgesRemoved, colors.removed]]) {
      for (const [a, b] of list) {
        const pa = at(a), pb = at(b);
        if (pa && pb) diffLines.seg(pa[0], pa[1], pa[2], pb[0], pb[1], pb[2], 0, c, 0.8, 0, 1);
      }
    }
    diffLines.upload();
    if (d.ghosts.length) {
      const p = new Float32Array(d.ghosts.length * 3);
      d.ghosts.forEach((g, i) => p.set(g.pos, i * 3));
      ghostBuf = { pos: buffer(p), count: d.ghosts.length };
    }
  }

  // ---------------------------------------------------------------- camera
  const cam = { target: [0, -30, 0], yaw: 0.65, pitch: 0.14, dist: 1500 };
  let mvp = null, view = null, proj = null, W = 1, H = 1, dpr = 1;
  function eye() {
    const c = Math.cos(cam.pitch);
    return [cam.target[0] + cam.dist * c * Math.sin(cam.yaw), cam.target[1] + cam.dist * Math.sin(cam.pitch),
      cam.target[2] + cam.dist * c * Math.cos(cam.yaw)];
  }
  function updateMatrices() {
    proj = perspective(0.78, W / H, Math.max(1, cam.dist * 0.02), cam.dist * 8 + 3000);
    view = lookAt(eye(), cam.target, [0, 1, 0]);
    mvp = mul(proj, view);
  }
  function project(p) {
    const m = mvp;
    const x = m[0] * p[0] + m[4] * p[1] + m[8] * p[2] + m[12];
    const y = m[1] * p[0] + m[5] * p[1] + m[9] * p[2] + m[13];
    const w = m[3] * p[0] + m[7] * p[1] + m[11] * p[2] + m[15];
    if (w <= 0) return null;
    return [(x / w * 0.5 + 0.5) * W / dpr, (1 - (y / w * 0.5 + 0.5)) * H / dpr, w];
  }
  function home() {
    cam.target = [0, -30, 0]; cam.yaw = 0.65; cam.pitch = 0.14;
    cam.dist = (window.attndScreen && window.attndScreen.is('phone')) ? 2100 : 1500;
  }
  let flight = null;
  function flyTo(i) {
    const to = { target: xyz(i), dist: Math.min(cam.dist, 560) };
    if (calm.matches) { cam.target = to.target; cam.dist = to.dist; return dirty(); }
    flight = { t0: performance.now(), from: { target: cam.target.slice(), dist: cam.dist }, to };
    dirty();
  }

  // ---------------------------------------------------------------- drawing
  let grow = 0, growStart = 0, frameQueued = false, needs = true;
  const fps = { frames: 0, since: performance.now(), value: 0 };
  function dirty() {
    needs = true;
    if (!frameQueued) { frameQueued = true; requestAnimationFrame(frame); }
  }
  function animating() {
    return !calm.matches && (grow < 1.2 || flight || state.picked >= 0 || state.diff);
  }
  function resize() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    const r = canvas.getBoundingClientRect();
    const w = Math.max(1, Math.round(r.width * dpr)), h = Math.max(1, Math.round(r.height * dpr));
    if (w !== canvas.width || h !== canvas.height) { canvas.width = w; canvas.height = h; pickTarget = null; }
    W = w; H = h;
    dirty();
  }
  function bindPoints(P, colorBuf) {
    const bind = (name, buf, size) => {
      const loc = P.a[name];
      if (loc === undefined || loc < 0) return;
      gl.bindBuffer(gl.ARRAY_BUFFER, buf);
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, size, gl.FLOAT, false, 0, 0);
    };
    bind('aPos', pointBuf.pos, 3); bind('aBirth', pointBuf.birth, 1); bind('aSize', pointBuf.size, 1);
    bind('aColor', colorBuf, 4);
  }
  function disableAll() { for (let i = 0; i < 8; i++) gl.disableVertexAttribArray(i); }
  function frame(now) {
    frameQueued = false;
    if (!G) return;
    if (!calm.matches && grow < 1.2) grow = Math.min(1.2, (now - growStart) / 2600);
    if (flight) {
      const t = Math.min(1, (now - flight.t0) / 700), k = t * t * (3 - 2 * t);
      for (let j = 0; j < 3; j++) cam.target[j] = flight.from.target[j] + (flight.to.target[j] - flight.from.target[j]) * k;
      cam.dist = flight.from.dist + (flight.to.dist - flight.from.dist) * k;
      if (t >= 1) flight = null;
    }
    updateMatrices();
    const g = calm.matches ? 2 : grow;
    const key = [version, W, H, g].concat(mvp.map((v) => v.toFixed(5))).join(',');
    const scene = ensureScene();
    if (key !== sceneKey) {
      gl.bindFramebuffer(gl.FRAMEBUFFER, scene.fb);
      drawStill(g);
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      sceneKey = key;
    }
    gl.viewport(0, 0, W, H);
    gl.disable(gl.BLEND);
    gl.useProgram(BLIT.p);
    disableAll();
    gl.bindBuffer(gl.ARRAY_BUFFER, quad);
    gl.enableVertexAttribArray(BLIT.a.aXY);
    gl.vertexAttribPointer(BLIT.a.aXY, 2, gl.FLOAT, false, 0, 0);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, scene.tex);
    gl.uniform1i(BLIT.u.uTex, 0);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    if (lit.count) {
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
      gl.useProgram(LINES.p);
      disableAll();
      gl.uniformMatrix4fv(LINES.u.uMVP, false, new Float32Array(mvp));
      gl.uniform1f(LINES.u.uGrow, g);
      gl.uniform1f(LINES.u.uTime, (now / 1400) % 1000);
      lit.draw(1, !calm.matches);
    }
    placeLabels();
    if (pickWanted) doPick();
    fps.frames++;
    if (now - fps.since > 1000) {
      fps.value = Math.round(fps.frames * 1000 / (now - fps.since));
      fps.frames = 0; fps.since = now;
      root.dataset.fps = String(fps.value);
    }
    needs = false;
    if (animating()) { frameQueued = true; requestAnimationFrame(frame); }
  }

  let sceneTarget = null, sceneKey = '';
  const quad = buffer(new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]));
  function ensureScene() {
    if (sceneTarget && sceneTarget.w === W && sceneTarget.h === H) return sceneTarget;
    const tex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, W, H, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST],
      [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    const fb = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    sceneTarget = { fb, tex, w: W, h: H };
    sceneKey = '';
    return sceneTarget;
  }

  function drawStill(g) {
    const bg = colors.bg;
    gl.viewport(0, 0, W, H);
    gl.clearColor(bg[0], bg[1], bg[2], 1);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
    gl.disable(gl.DEPTH_TEST);
    const sel = state.picked >= 0;
    gl.useProgram(LINES.p);
    disableAll();
    gl.uniformMatrix4fv(LINES.u.uMVP, false, new Float32Array(mvp));
    gl.uniform1f(LINES.u.uGrow, g);
    gl.uniform1f(LINES.u.uTime, 0);
    links.draw(sel ? 0.4 : 1, false);
    strands.draw(sel ? 0.35 : 1, false);
    diffLines.draw(1, false);
    gl.useProgram(POINTS.p);
    disableAll();
    gl.uniformMatrix4fv(POINTS.u.uMVP, false, new Float32Array(mvp));
    gl.uniform1f(POINTS.u.uGrow, g);
    gl.uniform1f(POINTS.u.uScale, H * 0.9);
    gl.uniform1f(POINTS.u.uMin, 1.5 * dpr);
    gl.uniform1f(POINTS.u.uPick, 0);
    bindPoints(POINTS, pointBuf.color);
    gl.drawArrays(gl.POINTS, 0, N);
    if (ghostBuf) {
      disableAll();
      const loc = POINTS.a.aPos;
      gl.bindBuffer(gl.ARRAY_BUFFER, ghostBuf.pos);
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, 3, gl.FLOAT, false, 0, 0);
      gl.vertexAttrib1f(POINTS.a.aSize, 9);
      gl.vertexAttrib1f(POINTS.a.aBirth, 0);
      gl.vertexAttrib4f(POINTS.a.aColor, colors.removed[0], colors.removed[1], colors.removed[2], 0.9);
      gl.drawArrays(gl.POINTS, 0, ghostBuf.count);
    }
  }

  // ---------------------------------------------------------------- picking by colour id
  let pickTarget = null, pickWanted = false, pickAt = null, pickCb = null;
  function ensurePickTarget() {
    if (pickTarget) return pickTarget;
    const tex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, W, H, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    const depth = gl.createRenderbuffer();
    gl.bindRenderbuffer(gl.RENDERBUFFER, depth);
    gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT16, W, H);
    const fb = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, depth);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    pickTarget = { fb };
    return pickTarget;
  }
  function requestPick(x, y, cb) {
    pickAt = [x, y]; pickCb = cb; pickWanted = true; dirty();
  }
  function doPick() {
    pickWanted = false;
    const t = ensurePickTarget();
    gl.bindFramebuffer(gl.FRAMEBUFFER, t.fb);
    gl.viewport(0, 0, W, H);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.disable(gl.BLEND);
    gl.enable(gl.DEPTH_TEST);
    gl.useProgram(POINTS.p);
    disableAll();
    gl.uniform1f(POINTS.u.uPick, 1);
    gl.uniform1f(POINTS.u.uMin, 9 * dpr);
    bindPoints(POINTS, pointBuf.pick);
    gl.drawArrays(gl.POINTS, 0, N);
    const px = new Uint8Array(4);
    const x = Math.round(pickAt[0] * dpr), y = H - Math.round(pickAt[1] * dpr) - 1;
    gl.readPixels(Math.max(0, Math.min(W - 1, x)), Math.max(0, Math.min(H - 1, y)), 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.disable(gl.DEPTH_TEST);
    const id = px[0] + px[1] * 256 + px[2] * 65536 - 1;
    const cb = pickCb; pickCb = null;
    if (cb) cb(id >= 0 && id < N ? id : -1);
  }

  // ---------------------------------------------------------------- labels and the tooltip
  const labelPool = [];
  function placeLabels() {
    if (!labelsEl) return;
    const want = [];
    if (state.picked >= 0) {
      want.push(state.picked);
      const near = [...state.up.entries(), ...state.down.entries()].filter(([, lv]) => lv === 1).map(([i]) => i);
      want.push(...near.slice(0, 24));
    }
    let used = 0;
    for (const i of want) {
      const p = project(xyz(i));
      if (!p) continue;
      let el = labelPool[used];
      if (!el) { el = document.createElement('span'); el.className = 'roots__label'; labelsEl.appendChild(el); labelPool.push(el); }
      el.textContent = G.nodes.label[i] || G.nodes.id[i];
      el.classList.toggle('is-picked', i === state.picked);
      el.style.setProperty('--x', p[0].toFixed(1) + 'px');
      el.style.setProperty('--y', p[1].toFixed(1) + 'px');
      el.hidden = false;
      used++;
    }
    for (let k = used; k < labelPool.length; k++) labelPool[k].hidden = true;
    if (tipEl) {
      if (state.hover >= 0 && state.hover !== state.picked) {
        const p = project(xyz(state.hover));
        if (p) {
          tipEl.textContent = `${G.nodes.label[state.hover]} · ${G.kinds[kindOf[state.hover]].label}`;
          tipEl.style.setProperty('--x', p[0].toFixed(1) + 'px');
          tipEl.style.setProperty('--y', p[1].toFixed(1) + 'px');
          tipEl.hidden = false;
        }
      } else tipEl.hidden = true;
    }
  }

  // ---------------------------------------------------------------- selection and the side panel
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function linkTo(href, text) { const a = el('a', '', text); a.href = href; return a; }
  function codeUrl(i) {
    const repo = ['', 'web', 'ios', 'android'][G.nodes.repo[i]] || '';
    const path = G.nodes.path[i];
    if (!repo || !path || !G.repo_urls[repo]) return '';
    return G.repo_urls[repo] + path + (G.nodes.line[i] ? '#L' + G.nodes.line[i] : '');
  }
  function docUrl(i) {
    const doc = G.nodes.doc[i];
    if (!doc) return '';
    return (G.repo_urls[G.nodes.doc_repo[i] || 'web'] || G.repo_urls.web) + doc;
  }
  function select(i, opts) {
    opts = opts || {};
    state.picked = i;
    if (i < 0) {
      state.up = new Map(); state.down = new Map(); state.walked = [];
      panel.hidden = true;
      history.replaceState(null, '', location.pathname + location.search + (state.diff ? '#diff=' + state.diff.ref : ''));
    } else {
      const w = walk(i);
      state.up = w.up; state.down = w.down; state.walked = [...w.walked.entries()];
      showPanel(i);
      const hash = '#node=' + encodeURIComponent(G.nodes.id[i]) + (state.diff ? '&diff=' + state.diff.ref : '');
      history.replaceState(null, '', location.pathname + location.search + hash);
      if (opts.fly) flyTo(i);
    }
    buildPoints();
    buildLit();
    dirty();
  }
  function showPanel(i) {
    panelBody.replaceChildren();
    const id = G.nodes.id[i];
    const kind = G.kinds[kindOf[i]];
    const head = el('div', 'cluster');
    head.append(el('h2', 'title-4 grow', G.nodes.label[i] || id), el('span', 'badge', kind.label));
    panelBody.append(head, el('p', 'small mono muted roots-panel__id', id));
    if (G.nodes.summary[i]) panelBody.append(el('p', 'small', G.nodes.summary[i]));
    const links = el('div', 'cluster small');
    links.append(linkTo(root.dataset.trace + '?node=' + encodeURIComponent(id), 'Trace (2D)'));
    const code = codeUrl(i);
    if (code) links.append(linkTo(code, 'Code on GitHub'));
    const doc = docUrl(i);
    if (doc) links.append(linkTo(doc, 'Doc: ' + G.nodes.doc[i]));
    const shot = G.shots[String(i)];
    if (shot) {
      const anchor = shot[2] ? '#hs-' + shot[2].replace(/[^\w-]/g, '-') : '';
      links.append(linkTo(`${root.dataset.screens}?app=${encodeURIComponent(shot[0])}&screen=${encodeURIComponent(shot[1])}${anchor}`,
        'Screenshot' + (shot[2] ? ' (' + shot[2] + ')' : '')));
    }
    panelBody.append(links);
    const counts = el('p', 'small muted', `${state.up.size} upstream · ${state.down.size} downstream (${DEPTH} levels)`);
    panelBody.append(counts);
    for (const [title, map] of [['Where its data comes from', state.up], ['Where it goes', state.down]]) {
      const first = [...map.entries()].filter(([, lv]) => lv === 1).map(([n]) => n).slice(0, 10);
      if (!first.length) continue;
      panelBody.append(el('h3', 'eyebrow', title));
      const list = el('ul', 'roots-panel__list');
      for (const n of first) {
        const li = el('li');
        const b = el('button', 'roots-panel__node', G.nodes.label[n] || G.nodes.id[n]);
        b.type = 'button';
        b.title = G.nodes.id[n];
        b.addEventListener('click', () => select(n, { fly: true }));
        li.append(b, el('span', 'small muted', ' ' + G.kinds[kindOf[n]].label));
        list.append(li);
      }
      panelBody.append(list);
    }
    if (state.diff) {
      const flags = state.diff.flags.filter((f) => f.node === id);
      for (const f of flags) panelBody.append(el('p', 'notice notice--error small', f.text));
      if (state.diff.added.has(i)) panelBody.append(el('p', 'notice notice--success small', 'Added since ' + state.diff.fromLabel));
    }
    if (root.dataset.usage && /^api:(field|endpoint|push):/.test(id)) {
      const box = el('div', 'stack stack--tight roots-usage');
      box.append(el('h3', 'eyebrow', 'Who still reads it (last 30 days)'), el('p', 'small muted', 'Loading…'));
      panelBody.append(box);
      fetch(root.dataset.usage + '?node=' + encodeURIComponent(id), { credentials: 'same-origin' })
        .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
        .then((u) => {
          if (state.picked !== i) return;
          box.replaceChildren(el('h3', 'eyebrow', 'Who still reads it (last 30 days)'));
          if (u.error) { box.append(el('p', 'small muted', u.error)); return; }
          for (const app of Object.values(u.apps || {})) {
            box.append(el('p', 'small', `${app.label}: ${app.versions}; ${app.devices} device${app.devices === 1 ? '' : 's'}, ` +
              `${app.requests} request${app.requests === 1 ? '' : 's'}${u.route ? ' to ' + u.route : ''}`));
          }
          box.append(el('p', 'notice notice--compact small ' + (u.safe ? 'notice--success' : u.safe === false ? 'notice--error' : 'notice--warning'), u.verdict));
        })
        .catch(() => { box.replaceChildren(el('p', 'small muted', 'Usage could not be loaded.')); });
    }
    panel.hidden = false;
  }

  // ---------------------------------------------------------------- input: orbit, pan, zoom (mouse, touch, keys)
  const pointers = new Map();
  let drag = null, moved = 0, lastPinch = 0, hoverTimer = 0;
  function zoom(f) { cam.dist = Math.min(4200, Math.max(40, cam.dist * f)); flight = null; dirty(); }
  function pan(dx, dy) {
    const s = cam.dist * 0.0013;
    const cy = Math.cos(cam.yaw), sy = Math.sin(cam.yaw);
    cam.target[0] -= cy * dx * s; cam.target[2] += sy * dx * s; cam.target[1] += dy * s;
    flight = null; dirty();
  }
  function orbit(dx, dy) {
    cam.yaw -= dx * 0.006;
    cam.pitch = Math.max(-1.45, Math.min(1.45, cam.pitch + dy * 0.005));
    flight = null; dirty();
  }
  function local(ev) { const r = canvas.getBoundingClientRect(); return [ev.clientX - r.left, ev.clientY - r.top]; }
  canvas.addEventListener('pointerdown', (ev) => {
    canvas.setPointerCapture(ev.pointerId);
    pointers.set(ev.pointerId, local(ev));
    moved = 0;
    drag = { pan: ev.button === 2 || ev.shiftKey || ev.ctrlKey || ev.metaKey };
    canvas.classList.add('is-dragging');
  });
  canvas.addEventListener('pointermove', (ev) => {
    const p = local(ev);
    if (!pointers.has(ev.pointerId)) {
      if (ev.pointerType === 'mouse' && !hoverTimer) {
        hoverTimer = requestAnimationFrame(() => {
          hoverTimer = 0;
          requestPick(p[0], p[1], (i) => {
            if (i !== state.hover) { state.hover = i; canvas.style.cursor = i >= 0 ? 'pointer' : ''; dirty(); }
          });
        });
      }
      return;
    }
    const prev = pointers.get(ev.pointerId);
    pointers.set(ev.pointerId, p);
    const dx = p[0] - prev[0], dy = p[1] - prev[1];
    moved += Math.abs(dx) + Math.abs(dy);
    if (pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      const d = Math.hypot(a[0] - b[0], a[1] - b[1]);
      if (lastPinch) zoom(lastPinch / d);
      lastPinch = d;
      pan(dx / 2, dy / 2);
    } else if (drag && drag.pan) pan(dx, dy);
    else orbit(dx, dy);
  });
  function release(ev) {
    const p = pointers.get(ev.pointerId);
    pointers.delete(ev.pointerId);
    if (pointers.size < 2) lastPinch = 0;
    if (!pointers.size) { canvas.classList.remove('is-dragging'); drag = null; }
    if (ev.type === 'pointerup' && p && moved < 6 && !pointers.size) requestPick(p[0], p[1], (i) => select(i));
  }
  canvas.addEventListener('pointerup', release);
  canvas.addEventListener('pointercancel', release);
  canvas.addEventListener('pointerleave', () => { if (state.hover >= 0) { state.hover = -1; dirty(); } });
  canvas.addEventListener('contextmenu', (ev) => ev.preventDefault());
  canvas.addEventListener('wheel', (ev) => { ev.preventDefault(); zoom(Math.exp(ev.deltaY * 0.0012)); }, { passive: false });
  canvas.addEventListener('keydown', (ev) => {
    const step = ev.shiftKey ? 40 : 18;
    const keys = {
      ArrowLeft: () => (ev.shiftKey ? pan(-step, 0) : orbit(-step, 0)),
      ArrowRight: () => (ev.shiftKey ? pan(step, 0) : orbit(step, 0)),
      ArrowUp: () => (ev.shiftKey ? pan(0, step) : orbit(0, -step)),
      ArrowDown: () => (ev.shiftKey ? pan(0, -step) : orbit(0, step)),
      '+': () => zoom(0.85), '=': () => zoom(0.85), '-': () => zoom(1.18), _: () => zoom(1.18),
      0: () => { home(); dirty(); },
      f: () => { if (state.picked >= 0) flyTo(state.picked); },
      Escape: () => select(-1),
    };
    const fn = keys[ev.key];
    if (fn) { ev.preventDefault(); fn(); }
  });
  for (const b of root.querySelectorAll('[data-roots-zoom]')) {
    b.addEventListener('click', () => {
      const z = b.dataset.rootsZoom;
      if (z === 'in') zoom(0.8); else if (z === 'out') zoom(1.25); else { home(); dirty(); }
    });
  }
  const replay = root.querySelector('[data-roots-replay]');
  if (replay) replay.addEventListener('click', () => { grow = 0; growStart = performance.now(); dirty(); });

  // ---------------------------------------------------------------- search that flies to a node
  const searchForm = root.querySelector('[data-roots-search]');
  const searchInput = searchForm.querySelector('input');
  const results = root.querySelector('[data-roots-results]');
  let lower = null;
  function matches(q) {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    if (!words.length) return [];
    if (!lower) lower = G.nodes.id.map((id, i) => (id + ' ' + G.nodes.label[i]).toLowerCase());
    const hits = [];
    for (let i = 0; i < N; i++) {
      const t = lower[i];
      if (words.every((w) => t.includes(w))) hits.push(i);
    }
    const exact = (i) => (G.nodes.id[i].toLowerCase().endsWith(':' + q.toLowerCase()) || G.nodes.label[i].toLowerCase() === q.toLowerCase() ? 0 : 1);
    hits.sort((a, b) => exact(a) - exact(b) || G.nodes.id[a].length - G.nodes.id[b].length);
    return hits.slice(0, 8);
  }
  function showResults() {
    results.replaceChildren();
    const hits = matches(searchInput.value);
    for (const i of hits) {
      const b = el('button', 'roots-results__item');
      b.type = 'button';
      b.append(el('span', '', G.nodes.label[i] || G.nodes.id[i]), el('span', 'small muted', ' ' + G.kinds[kindOf[i]].label));
      b.addEventListener('click', () => { results.hidden = true; ensureVisible(i); select(i, { fly: true }); });
      results.append(b);
    }
    results.hidden = !hits.length;
  }
  function ensureVisible(i) {
    if (!nodeVisible(i)) {
      state.filters.add(filterOf[i]);
      const box = root.querySelector(`[data-roots-filter="${G.filters[filterOf[i]].id}"]`);
      if (box) box.checked = true;
      rebuild();
    }
  }
  searchInput.addEventListener('input', showResults);
  searchInput.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape') { results.hidden = true; return; }
    if (ev.key !== 'Enter') return;
    ev.preventDefault();
    const hits = matches(searchInput.value);
    results.hidden = true;
    if (hits.length) { ensureVisible(hits[0]); select(hits[0], { fly: true }); } else say('Nothing matches “' + searchInput.value + '”.');
  });

  // ---------------------------------------------------------------- filters
  function rebuild() {
    buildStrands(); buildLinks(); buildPoints();
    if (state.picked >= 0) {
      const w = walk(state.picked);
      state.up = w.up; state.down = w.down; state.walked = [...w.walked.entries()];
      buildPoints();
    }
    buildLit(); buildDiff(); dirty();
  }
  for (const box of root.querySelectorAll('[data-roots-filter]')) {
    box.addEventListener('change', () => {
      const idx = G.filters.findIndex((f) => f.id === box.dataset.rootsFilter);
      if (box.checked) state.filters.add(idx); else state.filters.delete(idx);
      if (state.picked >= 0 && !nodeVisible(state.picked)) select(-1);
      rebuild();
    });
  }
  for (const box of root.querySelectorAll('[data-roots-edge]')) {
    box.addEventListener('change', () => {
      const idx = G.edge_kinds.indexOf(box.dataset.rootsEdge);
      if (box.checked) state.edgeKinds.add(idx); else state.edgeKinds.delete(idx);
      rebuild();
    });
  }
  const edgesToggle = root.querySelector('[data-roots-links]');
  if (edgesToggle) edgesToggle.addEventListener('change', () => { state.showEdges = edgesToggle.checked; buildLinks(); dirty(); });

  // ---------------------------------------------------------------- the diff overlay
  const diffToggle = root.querySelector('[data-roots-diff]');
  const diffFrom = root.querySelector('[data-roots-diff-from]');
  const diffNote = root.querySelector('[data-roots-diff-note]');
  function loadDiff(ref) {
    diffNote.textContent = 'Loading the changes…';
    diffNote.hidden = false;
    return fetch(root.dataset.changes + (ref ? '?from=' + encodeURIComponent(ref) : ''), { credentials: 'same-origin' })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((d) => {
        if (diffFrom && d.releases && diffFrom.options.length <= 1) {
          for (const rel of d.releases) {
            const o = document.createElement('option');
            o.value = rel.id; o.textContent = rel.label;
            diffFrom.append(o);
          }
        }
        if (d.error) { diffNote.textContent = d.error; state.diff = null; rebuild(); return; }
        if (diffFrom) diffFrom.value = d.from.ref;
        const index = new Map(G.nodes.id.map((id, i) => [id, i]));
        const ghostPos = new Map();
        const ghosts = [];
        d.removed.forEach((r, k) => {
          const near = index.has(r.near) ? xyz(index.get(r.near)) : [520, -260 - (k % 20) * 6, (k % 7) * 8];
          const a = (k * 2.399) % (Math.PI * 2);
          const p = [near[0] + Math.cos(a) * 14, near[1] - 10, near[2] + Math.sin(a) * 14];
          ghostPos.set(r.id, p);
          ghosts.push({ id: r.id, pos: p });
        });
        state.diff = {
          ref: d.from.ref, fromLabel: d.from.label, index, ghostPos, ghosts, flags: d.flags,
          added: new Set(d.added.filter((x) => index.has(x)).map((x) => index.get(x))),
          flagged: new Set(d.flagged.filter((x) => index.has(x)).map((x) => index.get(x))),
          edgesAdded: d.edges_added, edgesRemoved: d.edges_removed,
        };
        const c = d.counts;
        diffNote.textContent = `Since ${d.from.label}: +${c.nodes_added} / −${c.nodes_removed} nodes, ` +
          `+${c.edges_added} / −${c.edges_removed} edges, ${c.flags} flag${c.flags === 1 ? '' : 's'} (red).`;
        rebuild();
        if (state.picked >= 0) showPanel(state.picked);
      })
      .catch(() => { diffNote.textContent = 'The changes could not be loaded.'; });
  }
  if (diffToggle) {
    diffToggle.addEventListener('change', () => {
      if (diffToggle.checked) loadDiff(diffFrom && diffFrom.value);
      else { state.diff = null; diffNote.hidden = true; rebuild(); }
      const id = state.picked >= 0 ? '#node=' + encodeURIComponent(G.nodes.id[state.picked]) : '';
      history.replaceState(null, '', location.pathname + location.search + id + (diffToggle.checked ? (id ? '&' : '#') + 'diff=' : ''));
    });
  }
  if (diffFrom) diffFrom.addEventListener('change', () => { if (diffToggle.checked) loadDiff(diffFrom.value); });

  // ---------------------------------------------------------------- the theme
  function retheme() {
    readColors();
    if (G) rebuild();
  }
  darkQuery.addEventListener('change', retheme);
  new MutationObserver(retheme).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  calm.addEventListener('change', () => { grow = calm.matches ? 2 : grow; dirty(); });
  const close = root.querySelector('[data-roots-close]');
  if (close) close.addEventListener('click', () => select(-1));
  new ResizeObserver(resize).observe(canvas);

  // ---------------------------------------------------------------- load
  function parseHash() {
    const out = {};
    for (const part of location.hash.replace(/^#/, '').split('&')) {
      const [k, v] = part.split('=');
      if (k) out[k] = decodeURIComponent(v || '');
    }
    return out;
  }
  const t0 = performance.now();
  readColors();
  say('Loading the graph…');
  fetch(root.dataset.src, { credentials: 'same-origin' })
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
    .then((data) => {
      const tFetch = performance.now();
      G = data;
      N = G.nodes.id.length;
      pos = new Float32Array(G.nodes.xyz);
      birth = new Float32Array(N);
      for (let i = 0; i < N; i++) birth[i] = G.nodes.birth[i] / 100;
      kindOf = Int32Array.from(G.nodes.kind);
      filterOf = new Int32Array(N);
      for (let i = 0; i < N; i++) filterOf[i] = G.kinds[kindOf[i]].filter;
      parentOf = Int32Array.from(G.nodes.parent);
      E = G.edges.length / 3;
      eFrom = new Int32Array(E); eTo = new Int32Array(E); eKind = new Int32Array(E);
      for (let e = 0; e < E; e++) { eFrom[e] = G.edges[3 * e]; eTo[e] = G.edges[3 * e + 1]; eKind[e] = G.edges[3 * e + 2]; }
      [outStart, outList] = csr(eFrom);
      [inStart, inList] = csr(eTo);
      G.flow.forEach((f, k) => { FLOW[k] = f; });
      for (const k of G.control) CONTROL.add(k);
      for (const box of root.querySelectorAll('[data-roots-filter]')) {
        if (box.checked) state.filters.add(G.filters.findIndex((f) => f.id === box.dataset.rootsFilter));
      }
      for (const box of root.querySelectorAll('[data-roots-edge]')) {
        if (box.checked) state.edgeKinds.add(G.edge_kinds.indexOf(box.dataset.rootsEdge));
      }
      pointBuf.pos = buffer(pos);
      pointBuf.birth = buffer(birth);
      pointBuf.size = gl.createBuffer();
      pointBuf.color = gl.createBuffer();
      const pick = new Float32Array(N * 4);
      for (let i = 0; i < N; i++) {
        const id = i + 1;
        pick.set([(id & 255) / 255, ((id >> 8) & 255) / 255, ((id >> 16) & 255) / 255, 1], i * 4);
      }
      pointBuf.pick = buffer(pick);
      home();
      resize();
      rebuild();
      growStart = performance.now();
      grow = calm.matches ? 2 : 0;
      const ms = Math.round(performance.now() - t0);
      root.dataset.loadMs = String(ms);
      root.dataset.fetchMs = String(Math.round(tFetch - t0));
      say(`${N.toLocaleString()} nodes · ${E.toLocaleString()} edges · ready in ${ms} ms. Drag to orbit, ` +
        'right-drag or Shift to pan, scroll or pinch to zoom; arrow keys, + and − on the canvas.');
      const h = parseHash();
      if (h.diff !== undefined && diffToggle) { diffToggle.checked = true; loadDiff(h.diff); }
      if (h.node) {
        const i = G.nodes.id.indexOf(h.node);
        if (i >= 0) { ensureVisible(i); select(i, { fly: true }); } else say('No node ' + h.node + ' in this graph.');
      }
      root.dataset.ready = '1';
      dirty();
    })
    .catch((err) => {
      say('The graph could not be loaded (' + err.message + '). The 2D Trace still works.');
      stage.hidden = true;
      fallbackEl.hidden = false;
    });
  window.addEventListener('hashchange', () => {
    if (!G) return;
    const h = parseHash();
    if (h.node && h.node !== G.nodes.id[state.picked]) {
      const i = G.nodes.id.indexOf(h.node);
      if (i >= 0) { ensureVisible(i); select(i, { fly: true }); }
    }
  });
}());
