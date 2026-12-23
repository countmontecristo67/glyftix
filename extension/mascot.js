// Artwork and poses adapted from the supplied glyftix-octopus SVG animations.
(() => {
  if (globalThis.glyftixMascot) return;
  const scenes = {
    idle: [4.0, true],
    blink: [0.24, false],
    hover: [0.6, false],
    look: [3.0, true],
    typing: [2.4, true],
    sleep: [5.0, true],
    wake: [1.1, false],
    press: [0.32, false],
    hello: [1.5, false],
    scan: [2.0, true],
    detected: [0.9, false],
    safe: [1.15, false],
    mask: [1.6, false],
    block: [0.85, false],
    document: [2.6, true],
    vision: [2.2, true],
    restore: [1.45, false],
    offline: [1.7, false],
    drag: [2.0, false],
    snap: [0.65, false],
    enter: [0.8, false],
    attach: [1.2, false],
    hide: [0.9, false],
    spin: [1.65, false],
    polish: [1.8, false],
    coffee: [3.6, false],
    dizzy: [2.3, false],
    night: [2.1, false],
  };
  const purple = "#616cc6",
    navy = "#1b205b",
    white = "#fcfcff",
    amber = "#ed9b13";
  const clamp = (x) => Math.max(0, Math.min(1, x));
  function ease(x) {
    x = clamp(x);
    return x * x * (3 - 2 * x);
  }
  const circle = (x, y, r, c) =>
    `<circle cx="${x}" cy="${y}" r="${r}" fill="${c}"/>`;
  const path = (d, c, w = 0) =>
    `<path d="${d}" fill="${w ? "none" : c}" stroke="${c}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"/>`;
  const group = (transform, art, opacity = 1) =>
    `<g transform="${transform}" opacity="${opacity}">${art}</g>`;
  const at = (x, y, art, s = 1, a = 0) =>
    group(`translate(${x} ${y}) rotate(${a}) scale(${s})`, art);
  const star = path(
    "M0 -10 Q1 -1 9 0 Q1 1 0 10 Q-1 1 -9 0 Q-1 -1 0 -10",
    amber,
  );
  const sheet =
    path("M-25 -33H10L25 -18V33H-25Z", white) +
    path("M-25 -33H10L25 -18V33H-25Z", navy, 4) +
    path("M10 -33V-18H25Z", navy);
  const rows = (color = navy) =>
    [-9, 3, 15].map((y) => path("M-15 " + y + "h29", color, 5)).join("");
  const shield = path("M0 -39L35 -25V-5Q35 28 0 43Q-35 28 -35 -5V-25Z", navy);

  function draw(name, t, id, state) {
    const E = (a, b) => ease((t - a) / (b - a)),
      pulse = (a, b, c, d) => E(a, b) - E(c, d);
    const blink = (a) => pulse(a, a + 0.09, a + 0.13, a + 0.24);
    const phase = (2 * Math.PI * t) / scenes[name][0],
      { sin, cos, PI } = Math;
    let x = 128,
      y = 0,
      tilt = 0,
      dx = 8,
      dy = -3,
      lid = 0,
      wide = 1,
      pupil = 1,
      scale = 1,
      sy = 1,
      face = 1,
      eyeX = 0;
    let left = [-55, 193],
      right = [55, 193],
      spread = 0,
      front = "",
      back = "",
      grip = "",
      near = false;
    function hold(u, v, art, s = 1, a = 0) {
      front += at(u, v, art, s, a);
      right = [u - 22 * s, v + 19 * s];
      grip = circle(...right, 14, purple);
    }
    const gaze = (u, v) => {
      const k = 15 / Math.max(15, Math.hypot(u, v - 112));
      dx = u * k;
      dy = (v - 112) * k;
    };
    switch (name) {
      case "idle":
        y = -3.6 * pulse(0, 1.8, 1.8, 3.7);
        spread = 4 * pulse(0.1, 1.9, 1.9, 3.8);
        break;
      case "blink":
        lid = blink(0);
        break;
      case "hover":
        dx -= 20 * E(0, 0.22);
        dy -= 5 * E(0, 0.22);
        tilt = -5 * E(0.1, 0.55);
        y = -7 * E(0.12, 0.6);
        left = [-55 - 23 * E(0.2, 0.6), 193 - 38 * E(0.2, 0.6)];
        break;
      case "look":
        [dx, dy] = state.look || [14 * cos(phase), 10 * sin(phase)];
        tilt = state.look ? dx * 0.25 : 3 * cos(phase - 0.3);
        break;
      case "press":
        sy =
          1 - 0.09 * E(0, 0.12) + 0.12 * E(0.12, 0.24) - 0.03 * E(0.24, 0.32);
        scale = 1 + (1 - sy) * 0.55;
        spread = (1 - sy) * 60;
        break;
      case "hello": {
        const up = pulse(0, 0.3, 1.1, 1.5),
          swing = sin(4 * PI * E(0.16, 1.28)) * (1 - (0.5 * t) / 1.5);
        right = [55 + up * (28 + 13 * swing), 193 - up * (65 + 14 * swing)];
        dx = 0;
        dy = 0;
        front = group(
          "",
          path("M83 94l7 -13M94 101l12 -8", navy, 6),
          pulse(0.24, 0.36, 0.48, 0.62) + pulse(0.81, 0.9, 1, 1.1),
        );
        break;
      }
      case "typing": {
        x = 99;
        dx = -6 + 20 * (E(0, 1) - E(1, 1.2) + E(1.2, 2.2) - E(2.2, 2.4));
        dy = 12 + 3 * pulse(1, 1.2, 2.2, 2.4);
        left = [
          4,
          178 + 9 * (pulse(0, 0.23, 0.23, 0.48) + pulse(1.55, 1.8, 1.8, 2.1)),
        ];
        right = [44, 178 + 9 * pulse(0.78, 1, 1, 1.28)];
        near = true;
        front =
          path("M-16 193H44L60 134H134L115 206H-16Z", navy) +
          path("M82 160l-9 9 9 9M96 160l9 9 -9 9", white, 6);
        break;
      }
      case "sleep":
      case "wake": {
        const sleep = name === "sleep",
          amount = sleep ? 1 : 1 - E(0, 0.72);
        lid = sleep
          ? 0.5 + 0.5 * E(0, 1)
          : 1 - 0.5 * E(0, 0.3) - 0.5 * E(0.32, 0.68) + blink(0.76);
        y = amount * (9 + 2 * sin(phase));
        tilt = 5 * amount;
        const lift = 65 * pulse(0.12, 0.55, 0.55, 1.1);
        left = [-55 - lift * 0.45, 193 - lift];
        right = [-left[0], left[1]];
        for (let i = 0; i < 2; i++) {
          const z = sleep ? ((t + i * 2.5) % 5) / 5 : 0.65 + t;
          front += group(
            "",
            at(
              79 + 21 * z,
              109 - 78 * z,
              path("M-6 -7H6L-6 7H6", navy, 4),
              0.6 + z,
            ),
            ease(z * 5) * ease((1 - z) * 4),
          );
        }
        break;
      }
      case "scan":
      case "detected": {
        x = 92;
        const hit = name === "detected",
          u = hit ? 82 : 82 + 15 * (2 * E(0, 0.8) - 2 * E(0.95, 1.8) - 1),
          v = hit ? 143 : 143 + 13 * pulse(0.75, 1, 1.75, 2);
        const lines =
          rows() +
          group("", path("M-15 -9h29", amber, 5), hit ? E(0.1, 0.34) : 0);
        hold(82, 152, sheet + lines);
        gaze(u, v);
        left = [u - 35, v + 35];
        near = true;
        front +=
          path(`M${u} ${v}l-39 39`, navy, 10) +
          circle(u, v, 22, white) +
          `<clipPath id="lens${id}">${circle(u, v, 21, white)}</clipPath><g clip-path="url(#lens${id})">${at(u + (82 - u) * 1.45, v + (152 - v) * 1.45, lines, 1.45)}</g>` +
          `<circle cx="${u}" cy="${v}" r="22" fill="none" stroke="${navy}" stroke-width="6"/>`;
        grip += circle(...left, 13, purple);
        if (hit) {
          pupil = 1 - 0.36 * pulse(0, 0.2, 0.3, 0.68);
          wide = 1 + 0.09 * E(0, 0.25);
          y = -9 * pulse(0, 0.31, 0.31, 0.8);
          front += at(
            94,
            89,
            path("M0 -13V1", amber, 7) + circle(0, 12, 4, amber),
            E(0.18, 0.46),
          );
        }
        break;
      }
      case "safe": {
        const k = E(0, 0.43);
        x -= 31 * k;
        lid = blink(0.82);
        tilt = 6 * pulse(0.68, 0.89, 0.89, 1.15);
        hold(
          40 + 51 * k,
          158 - 42 * k,
          sheet +
            `<path d="M-15 1L-5 12L15 -9" fill="none" stroke="#159c79" stroke-width="8" stroke-linecap="round" stroke-linejoin="round" pathLength="1" stroke-dasharray="1" stroke-dashoffset="${1 - E(0.42, 0.85)}"/>`,
          k,
          55 - 44 * k,
        );
        break;
      }
      case "block": {
        const k = E(0, 0.26),
          impact = pulse(0.26, 0.39, 0.39, 0.74);
        x -= 32 * k + 5 * impact;
        hold(
          87 - 8 * impact,
          152,
          shield +
            at(
              0,
              0,
              circle(0, 0, 22, "#ee5355") + path("M-12 0H12", white, 7),
              1 + 0.08 * pulse(0.35, 0.52, 0.52, 0.77),
            ),
          1.18 * k,
          -9 * impact,
        );
        grip = "";
        break;
      }
      case "mask":
      case "restore":
      case "document":
      case "vision": {
        x = 94;
        let art = sheet + rows(),
          angle = 0;
        if (name === "mask") {
          art = sheet + rows("#b2b6cb");
          for (let i = 0; i < 3; i++)
            art += `<rect x="-18" y="${-13 + 12 * i}" width="${36 * E(i * 0.32, 0.31 + i * 0.32)}" height="8" fill="${purple}"/>`;
          left = [29, 181];
          near = true;
          front = at(
            33,
            178,
            shield + circle(0, -5, 9, white) + path("M0 0v12", white, 8),
            0.64 * E(1, 1.44),
          );
        }
        if (name === "restore") {
          const flip = E(0.14, 0.89);
          art = group(
            "scale(" + Math.abs(cos(PI * flip)) + " 1)",
            sheet + (flip < 0.5 ? path("M-15 0h30", purple, 10) : rows()),
          );
          front = at(
            100,
            92,
            path("M-10 0v-10a10 10 0 0 1 20 0", navy, 5) +
              path("M-15 0H15V21H-15Z", navy),
            E(0.88, 1.21),
          );
          dx = 13 - 10 * sin(PI * flip);
        } else if (name === "vision") {
          const line = -25 * cos(phase);
          art =
            path("M-34 -27H34V27H-34Z", white) +
            circle(14, -12, 7, amber) +
            path("M-31 22L-7 -10L30 22Z", purple) +
            `<clipPath id="frame${id}"><rect x="-34" y="-27" width="68" height="54"/></clipPath><g clip-path="url(#frame${id})">${path("M-39 " + line + "h78", "#00cfb0", 5)}</g>` +
            path("M-34 -27H34V27H-34Z", navy, 5);
          dy = 4 + line * 0.33;
        } else if (name === "document") {
          const flip = E(1.35, 2.34),
            bend = sin(PI * flip);
          art =
            at(5, -5, sheet + rows()) +
            group(
              `translate(${-35 * bend} ${-12 * bend}) skewY(${12 * bend})`,
              art,
              1 - E(1.95, 2.32) + E(2.32, 2.6),
            );
          left = [49 - 35 * bend, 183 - 62 * pulse(1, 1.35, 2.04, 2.55)];
          near = true;
          grip = "";
          dy = 1 + 11 * pulse(0, 1.34, 1.5, 2.52);
        } else dy = 7;
        hold(82, 153, art);
        if (name === "document") grip += circle(...left, 12, purple);
        break;
      }
      case "attach": {
        const k = E(0, 0.78),
          lift = E(0.78, 1.2);
        x = 150;
        const u = -120 + 39 * k + 14 * lift,
          v = 157 - 31 * lift;
        gaze(u, v);
        front = at(u, v, sheet + rows(), k, -14 + 6 * lift);
        left = [-55 - 12 * k + 16 * lift, 193 - 18 * k - 31 * lift];
        grip = circle(...left, 14, purple);
        break;
      }
      case "offline": {
        const k = E(0, 0.5),
          reach = 41 * pulse(0.15, 0.64, 0.9, 1.65);
        dy = -14 * k;
        tilt = -7 * k;
        left = [-55 - reach, 193 - reach];
        right = [-left[0], left[1]];
        front = at(
          57,
          44,
          path(
            "M-6 -7h-12a8 8 0 0 0 0 16h10M6 -7h12a8 8 0 0 1 0 16h-10M0 -12v-7M0 12v7",
            navy,
            5,
          ),
          k,
          -32,
        );
        break;
      }
      case "drag": {
        const pos = (q) => 33 * ease(q / 0.76) - 47 * ease((q - 1.08) / 0.92);
        if (state.speed == null) {
          x += pos(t);
          y = -26 * E(0.55, 1.37);
        }
        tilt = state.speed ?? pos(t) - pos(t - 0.1);
        spread = tilt * 0.6;
        break;
      }
      case "snap":
        x += 8 * pulse(0, 0.38, 0.38, 0.65) - 4 * pulse(0.38, 0.5, 0.5, 0.65);
        right[0] -= 8 * E(0.25, 0.55);
        break;
      case "enter":
        y = 210 - 102 * E(0, 0.28) - 125 * E(0.31, 0.6) + 17 * E(0.6, 0.8);
        spread = 9 * pulse(0.4, 0.61, 0.61, 0.8);
        dx -= 14 * pulse(0.1, 0.25, 0.58, 0.8);
        break;
      case "hide": {
        const k = E(0, 0.8);
        x += 145 * k;
        eyeX = -45 * k;
        dx -= 20 * k;
        dy += 7 * pulse(0.55, 0.74, 0.74, 0.9);
        left[0] += 69 * E(0.62, 0.9);
        scale = 1;
        right[0] += 25 * k;
        spread = -12 * k;
        break;
      }
      case "spin": {
        const a = 2 * PI * E(0.2, 1.32);
        face = Math.max(0, cos(a));
        eyeX = 56 * sin(a);
        sy = 1 - 0.07 * pulse(0, 0.17, 0.17, 0.4);
        spread = 9 * sin(2 * a) + 5 * pulse(1.23, 1.4, 1.4, 1.65);
        lid = blink(1.38);
        break;
      }
      case "polish": {
        lid = pulse(0.1, 0.32, 1.25, 1.55);
        const k = pulse(0.24, 0.53, 1.11, 1.43);
        right = [
          55 - 19 * k - 49 * pulse(0.54, 0.82, 0.82, 1.12),
          193 - 66 * k,
        ];
        near = true;
        grip = at(40, 78, star, pulse(1.43, 1.56, 1.56, 1.8));
        break;
      }
      case "coffee": {
        const k = pulse(0, 0.72, 2.78, 3.6),
          hug = pulse(1.36, 1.98, 2.34, 2.84);
        x -= 29 * k;
        lid = 0.68 * hug;
        let cup =
          path("M-23 -7C-57 -21 -52 17 -20 11", navy, 6) +
          path("M-24 -14H24V6Q23 27 0 27Q-24 27 -24 6Z", white) +
          path("M-24 -14H24V6Q23 27 0 27Q-24 27 -24 6Z", navy, 5);
        for (let i = 0; i < 2; i++) {
          const z = (t + i * 0.5) % 1;
          cup += group(
            "translate(" + (i * 16 - 8) + " " + (-21 - z * 27) + ")",
            path("M0 0q-6 -6 0 -12t0 -12", purple, 4),
            sin(PI * z),
          );
        }
        hold(93 - 27 * hug, 161 - 13 * hug, cup, k);
        right = [55 + 7 * k - 27 * hug, 193 - 31 * k - 13 * hug];
        grip = circle(...right, 13, purple);
        break;
      }
      case "dizzy": {
        const a = 4 * PI * E(0, 1.88),
          k = pulse(0, 0.2, 1.74, 2.05);
        dx = 14 * cos(a) * k;
        dy = 12 * sin(a) * k;
        tilt = 6 * sin(a - 0.4) * k;
        lid = blink(1.96);
        for (const side of [-1, 1])
          front += at(
            side * 47 * cos(a / 4),
            36 + side * 13 * sin(a / 4),
            star,
            k,
          );
        break;
      }
      case "night":
        lid = 0.58 * E(1.2, 2.1);
        right = [
          55 + 11 * pulse(0.5, 0.95, 1.18, 1.7),
          193 - 111 * pulse(0.5, 0.95, 1.18, 1.7),
        ];
        near = true;
        break;
    }

    // Each tentacle follows a cubic spine, tapering from the skirt to a rounded tip.
    function tentacle(root, bend, curl, tip, radius, shade = false) {
      const points = [];
      for (let i = 0; i <= 26; i++) {
        const q = i / 26,
          p = 1 - q;
        points.push(
          root.map(
            (v, j) =>
              p ** 3 * v +
              3 * p * p * q * bend[j] +
              3 * p * q * q * curl[j] +
              q ** 3 * tip[j],
          ),
        );
      }
      const sides = [[], []];
      points.forEach(([u, v], i) => {
        const before = points[Math.max(0, i - 1)],
          after = points[Math.min(26, i + 1)];
        const angle = Math.atan2(after[1] - before[1], after[0] - before[0]);
        const width = radius + (23 - radius) * (1 - ease(i / 26));
        for (const side of [0, 1]) {
          const w = side ? width : -width;
          sides[side].push([
            Math.round((u - w * sin(angle)) * 10) / 10,
            Math.round((v + w * cos(angle)) * 10) / 10,
          ]);
        }
      });
      const outline =
        "M" + sides[0].join("L") + "L" + sides[1].reverse().join("L") + "Z";
      const shadow = shade
        ? path("M" + points.slice(11).join("L"), "#505bb2", 2 * radius + 5)
        : "";
      return shadow + path(outline, purple) + circle(...tip, radius, purple);
    }
    const flow =
      sin(phase) *
      ([
        "idle",
        "sleep",
        "look",
        "scan",
        "typing",
        "vision",
        "document",
      ].includes(name)
        ? 3
        : 0);
    const mantle = path(
      "M0 43 C46 42 79 72 79 111 C79 150 45 172 29 179 Q0 188 -29 179 C-48 172 -79 149 -79 113 C-79 75 -44 43 0 43Z",
      purple,
    );
    function fan(s) {
      const drift = flow + s * spread;
      return tentacle(
        [s * 11, 151],
        [s * 9, 176],
        [s * 12 + drift, 209],
        [s * 23 + drift, 207 - s * flow],
        16,
      );
    }
    function outer(s, [u, v]) {
      const rest = clamp((v - 160) / 33) * clamp((s * u - 30) / 25);
      const lift = clamp((193 - v) / 55);
      const end = [
        u + rest * (s * (15 + spread) + flow),
        v + rest * (2 + s * flow),
      ];
      const curl = [
        end[0] - s * (12 * rest + 6),
        end[1] + rest * 12 + lift * 21,
      ];
      return tentacle(
        [s * 29, 145],
        [s * (54 + lift * 9), 176 + lift * 11],
        curl,
        end,
        15,
        near && rest < 0.2,
      );
    }
    const tendrils = outer(-1, left) + outer(1, right);
    const body = group(
      `translate(0 221) scale(${scale} ${sy}) translate(0 -221)`,
      fan(-1) + fan(1) + (near ? "" : tendrils) + mantle,
    );
    const edge = -44 + 77 * lid;
    const eye =
      `<clipPath id="eye${id}">${circle(0, 0, 36, white)}</clipPath>
 <g clip-path="url(#eye${id})">${circle(0, 0, 36, white)}
 ${at(dx, dy, circle(0, 0, 18, navy) + circle(11, -10, 5.4, white), pupil)}
 ${path("M-42 -45H42V" + edge + "q-42 14 -84 0Z", purple)}</g>` +
      group("", path("M-26 20Q0 33 26 20", navy, 4), ease((lid - 0.83) / 0.17));
    let hat = "";
    if (name === "night" || state.hat) {
      const fall =
        name === "night" ? E(0, 0.72) : name === "wake" ? 1 - E(0.05, 0.69) : 1;
      const wobble =
        name === "night" ? sin(4 * PI * E(0.63, 1.98)) * (1 - E(0.65, 2)) : 0;
      hat = at(
        0,
        67 - 36 * (1 - fall),
        path("M-51 0Q-16 -75 60 -34Q32 -42 50 0Z", navy) +
          path("M-51 0Q0 -21 50 0", "#bfc9ff", 12) +
          circle(60 + 9 * wobble, -33, 10, "#bfc9ff"),
        fall,
      );
    }
    const head = group(
      `rotate(${tilt} 0 154)`,
      group(
        `translate(${8 + eyeX} ${111 + 95 * (1 - sy)}) scale(${face * wide * 1.075} ${wide * 1.075})`,
        eye,
      ) + hat,
    );
    return at(x, y, back + body + head + (near ? tendrils : "") + front + grip);
  }

  // The drawing above only emits these five SVG primitives. Reuse matching
  // nodes across frames without HTML parsing sinks on Trusted Types sites.
  const ns = "http://www.w3.org/2000/svg";
  function paint(svg, drawing) {
    const stack = [{ element: svg, index: 0 }];
    function trim() {
      const { element, index } = stack.pop();
      while (element.childElementCount > index)
        element.lastElementChild.remove();
    }
    for (const [, close, tag, attrs, leaf] of drawing.matchAll(
      /<(\/?)(g|circle|rect|path|clipPath)\b([^>]*?)(\/?)>/g,
    )) {
      if (close) {
        trim();
        continue;
      }
      const parent = stack.at(-1);
      let el = parent.element.children[parent.index++];
      if (el?.localName !== tag) {
        const next = document.createElementNS(ns, tag);
        if (el) el.replaceWith(next);
        else parent.element.append(next);
        el = next;
      }
      const keys = new Set();
      for (const [, key, value] of attrs.matchAll(/([\w-]+)="([^"]*)"/g)) {
        keys.add(key);
        if (el.getAttribute(key) !== value) el.setAttribute(key, value);
      }
      if (el.attributes.length > keys.size)
        for (const key of el.getAttributeNames())
          if (!keys.has(key)) el.removeAttribute(key);
      if (!leaf) stack.push({ element: el, index: 0 });
    }
    trim();
  }
  globalThis.glyftixMascot = (host, badge, art, panel) => {
    const svg = document.createElementNS(ns, "svg");
    if (!badge) {
      svg.style.display = "block";
      svg.style.width = "100%";
      art.replaceChildren();
    }
    svg.setAttribute("viewBox", "0 0 256 256");
    svg.setAttribute("aria-hidden", "true");
    art.append(svg);
    const reduced = matchMedia("(prefers-reduced-motion: reduce)");
    const events = new AbortController();
    const on = (el, type, fn) =>
      el.addEventListener(type, fn, { signal: events.signal, passive: true });
    const state = {};
    let observer,
      frame,
      started,
      active,
      timer,
      scanTimer,
      blinkTimer,
      napTimer,
      restTimer,
      uploadTimer;
    let connected = false,
      base = "idle",
      upload = "",
      collapsed = false,
      lastRestore = -Infinity;
    let lastActivity = 0,
      drag,
      anchor,
      skipClick = false,
      hover = false,
      clicks = [],
      angle,
      turn = 0,
      circleStart = 0,
      cooldown = 0;
    const critical = () => ["block", "offline", "detected"].includes(base);
    const resting = () => canPlay() && !drag;
    function render(t) {
      paint(svg, draw(active, t, 1, state));
    }
    function stop() {
      cancelAnimationFrame(frame);
      clearTimeout(timer);
    }
    function play(name, after, force = false) {
      if (!connected || (!force && active === name)) return;
      stop();
      active = name;

      started = performance.now();
      state.hat =
        name === "night" || (state.hat && ["sleep", "wake"].includes(name));
      svg.dataset.scene = name;
      const [seconds, loop] = scenes[name];
      if (reduced.matches) {
        render(loop ? seconds * 0.4 : seconds);
        if (after) timer = setTimeout(after, seconds * 1000);
        return;
      }
      let lastFrame = -Infinity;
      function tick(now) {
        if (!globalThis.chrome?.runtime?.id) {
          destroy();
          return;
        }
        if (document.hidden || !host.isConnected) return;
        const elapsed = Math.max(0, (now - started) / 1000);
        const finished = !loop && elapsed >= seconds;
        if (
          finished ||
          now - lastFrame >= (name === "idle" || name === "sleep" ? 80 : 32)
        ) {
          lastFrame = now;
          let t = loop ? elapsed % seconds : Math.min(seconds, elapsed);
          if (name === "sleep" && elapsed >= seconds) t += seconds;
          render(t);
        }
        if (!finished) frame = requestAnimationFrame(tick);
        else after?.();
      }
      tick(started);
    }
    function resume() {
      if (critical()) return play(base);
      if (upload) return play(upload);
      if (base !== "idle") return play(base);
      if (collapsed) return play("hide");
      if (drag?.moved) return play("drag");
      play(hover ? "hover" : "idle");
    }
    function rest() {
      clearTimeout(napTimer);
      clearTimeout(restTimer);
      if (!badge || !connected || document.hidden || reduced.matches) return;
      restTimer = setTimeout(() => {
        if (resting() && active === "idle")
          play(Math.random() < 0.5 ? "coffee" : "polish", resume);
      }, 45000);
      napTimer = setTimeout(() => {
        if (!resting() || !panel.hidden || hover) return;
        const hour = new Date().getHours();
        if (hour >= 22 || hour < 6) play("night", () => play("sleep"));
        else play("sleep");
      }, 90000);
    }
    function blink() {
      clearTimeout(blinkTimer);
      if (!badge || !connected || document.hidden || reduced.matches) return;
      blinkTimer = setTimeout(
        () => {
          if (resting() && active === "idle") play("blink", resume);
          blink();
        },
        4000 + Math.random() * 4000,
      );
    }
    on(window, "keydown", () => {
      if (badge && resting()) wake();
    });
    function wake() {
      if (active === "sleep" || active === "night") play("wake", resume);
      if (performance.now() - lastActivity > 500) {
        lastActivity = performance.now();
        rest();
      }
    }
    function status(name) {
      clearTimeout(scanTimer);
      if (name === "typing") scanTimer = setTimeout(() => status("scan"), 250);
      const was = base;
      base = name;
      if (name !== "idle") collapsed = false;
      if (!connected) return;
      if (
        name === "idle" &&
        was === "idle" &&
        ["enter", "hello"].includes(active)
      )
        return;
      if (name === "idle" && ["sleep", "night"].includes(active)) {
        wake();
        return;
      }
      if (name === "safe" || name === "mask") {
        base = "idle";
        if (!upload) {
          if (name === "mask" && !reduced.matches)
            play("detected", () => play("mask", resume));
          else play(name, resume, true);
        }
      } else resume();
      rest();
    }
    function file(name) {
      clearTimeout(uploadTimer);
      upload = name;
      if (upload) collapsed = false;
      if (critical()) {
        upload = "";
        return;
      }
      if (name === "vision" || name === "document") {
        play("attach", undefined, true);
        uploadTimer = setTimeout(resume, 450);
      } else if (name) {
        play(name, undefined, true);
        uploadTimer = setTimeout(
          () => file(""),
          Math.max(2400, scenes[name][0] * 1000),
        );
      } else resume();
    }
    function restored() {
      if (!resting() || performance.now() - lastRestore < 1800) return;
      lastRestore = performance.now();
      play("restore", resume);
    }
    function greet() {
      if (resting() && !reduced.matches) play("hello", resume, true);
    }
    function mount() {
      if (connected) return;
      connected = true;
      rest();
      blink();
      if (resting() && !reduced.matches)
        play("enter", () => play("hello", resume));
      else resume();
    }
    function pause() {
      connected = false;
      stop();
      active = null;
      clearTimeout(scanTimer);
      clearTimeout(napTimer);
      clearTimeout(restTimer);
      clearTimeout(blinkTimer);
      drag = null;
      hover = false;
    }
    function destroy() {
      pause();
      clearTimeout(uploadTimer);
      events.abort();
      observer?.disconnect();
    }
    on(document, "visibilitychange", () => {
      if (!badge) {
        if (document.hidden) stop();
        else play(active, undefined, true);
        return;
      }
      if (document.hidden) {
        stop();
        clearTimeout(napTimer);
        clearTimeout(restTimer);
        clearTimeout(blinkTimer);
      } else if (connected) {
        active = null;
        resume();
        rest();
        blink();
      }
    });
    on(reduced, "change", () => {
      if (!badge) {
        play(active, undefined, true);
        return;
      }
      active = null;
      resume();
      rest();
      blink();
    });
    // Popup and document pages share the artwork, without pointer tracking.
    if (!badge) {
      connected = true;
      const show = (name) => {
        clearTimeout(restTimer);
        if (!Object.hasOwn(scenes, name)) return;
        if (name === "typing") {
          play(name);
          restTimer = setTimeout(() => show("idle"), 650);
        } else if (["hello", "mask", "safe", "restore"].includes(name)) {
          play(name, () => show("idle"), true);
        } else play(name);
      };
      show("hello");
      return show;
    }
    on(badge, "pointerenter", () => {
      hover = true;
      wake();
      if (resting() && ["idle", "look", "blink", "hello"].includes(active))
        play("hover");
    });
    on(badge, "pointerleave", () => {
      hover = false;
      if (active === "hover") resume();
    });
    on(badge, "pointerdown", (e) => {
      if (!e.isPrimary || e.button !== 0) return;
      skipClick = false;
      const r = badge.getBoundingClientRect();
      drag = {
        id: e.pointerId,
        x: e.clientX,
        y: e.clientY,
        left: r.left,
        top: r.top,
        prev: e.clientX,
      };
      badge.setPointerCapture(e.pointerId);
      if (base === "idle" && !upload && !collapsed) play("press", resume, true);
    });
    // Position the badge independently of the size of the expanded panel.
    function place(left, top) {
      const w = badge.offsetWidth,
        h = badge.offsetHeight;
      const x = Math.max(0, Math.min(innerWidth - w, left));
      const y = Math.max(0, Math.min(innerHeight - h, top));
      const right = x + w / 2 > innerWidth / 2,
        bottom = y + h / 2 > innerHeight / 2;
      const set = (key, v) =>
        host.style.setProperty("--gx-" + key, v, "important");
      set("left", right ? "auto" : x + "px");
      set("right", right ? innerWidth - x - w + "px" : "auto");
      set("top", bottom ? "auto" : y + "px");
      set("bottom", bottom ? innerHeight - y - h + "px" : "auto");
      badge.style.float = right ? "right" : "left";
      panel.style.maxWidth =
        Math.max(0, (right ? x + w : innerWidth - x) - 6) + "px";
      panel.style.maxHeight =
        Math.max(0, (bottom ? y : innerHeight - y - h) - 16) + "px";
      if (bottom && panel.nextSibling !== badge) badge.before(panel);
      if (!bottom && badge.nextSibling !== panel) badge.after(panel);
      panel.style.clear = "both";
      panel.style.margin = bottom ? "0 0 10px" : "10px 0 0";
    }
    function dock() {
      if (!anchor) return;
      const w = innerWidth - badge.offsetWidth,
        h = innerHeight - badge.offsetHeight;
      const [side, u, v] = anchor;
      place(
        side === 0 ? 16 : side === 1 ? w - 16 : u * w,
        side === 2 ? 16 : side === 3 ? h - 16 : v * h,
      );
    }
    observer = new ResizeObserver(() => {
      if (!drag) dock();
    });
    observer.observe(badge);
    on(window, "resize", dock);
    on(window, "pointermove", (e) => {
      if (!connected || document.hidden) return;
      if (drag && drag.id === e.pointerId) {
        const dx = e.clientX - drag.x,
          dy = e.clientY - drag.y;
        if (!drag.moved && Math.hypot(dx, dy) < 5) return;
        drag.moved = true;
        place(drag.left + dx, drag.top + dy);
        state.speed = Math.max(-10, Math.min(10, e.clientX - drag.prev));
        drag.prev = e.clientX;
        if (canPlay()) {
          if (active !== "drag") play("drag");
          else if (!reduced.matches) render(0);
        }
        return;
      }
      if (!resting() || reduced.matches) return;
      wake();
      if (!["look", "idle", "blink", "hover"].includes(active)) return;
      const r = art.getBoundingClientRect();
      const x = e.clientX - r.left - r.width / 2,
        y = e.clientY - r.top - r.height * 0.44;
      const distance = Math.hypot(x, y);
      if (distance > 310) {
        if (active === "look") resume();
        return;
      }
      if (distance > 14) {
        const now = performance.now(),
          a = Math.atan2(y, x);
        if (now - circleStart > 3000) {
          angle = a;
          turn = 0;
          circleStart = now;
        }
        const change = a - (angle ?? a);
        angle = a;
        turn += Math.atan2(Math.sin(change), Math.cos(change));
        if (Math.abs(turn) >= Math.PI * 4 && now > cooldown) {
          turn = 0;
          cooldown = now + 30000;
          play("dizzy", resume);
          return;
        }
      }
      if (hover) return;
      const k = 15 / Math.max(15, distance);
      state.look = [x * k, y * k];
      play("look");
    });
    function canPlay() {
      return base === "idle" && !upload && !collapsed;
    }
    function release(e) {
      if (!drag || drag.id !== e.pointerId) return;
      const moved = drag.moved;
      drag = null;
      if (!moved) return;
      skipClick = true;
      const r = badge.getBoundingClientRect();
      const w = innerWidth - r.width,
        h = innerHeight - r.height;
      const gaps = [r.left, w - r.left, r.top, h - r.top];
      anchor = [
        gaps.indexOf(Math.min(...gaps)),
        r.left / (w || 1),
        r.top / (h || 1),
      ];
      dock();
      if (resting()) play("snap", resume);
    }
    for (const event of ["pointerup", "pointercancel", "lostpointercapture"])
      on(badge, event, release);
    function click(e) {
      if (skipClick && e.detail) {
        skipClick = false;
        return false;
      }
      if (collapsed) {
        collapsed = false;
        resume();
        return false;
      }
      if (resting() && !reduced.matches) {
        const now = performance.now();
        clicks = clicks.filter((t) => now - t < 1600);
        clicks.push(now);
        if (clicks.length >= 5) {
          clicks = [];
          play("spin", resume);
          return false;
        }
      }
      return true;
    }
    function hide() {
      if (resting()) {
        collapsed = true;
        resume();
      }
    }
    return { status, mount, pause, click, hide, file, restored, greet };
  };
})();
