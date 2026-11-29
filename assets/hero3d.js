
import * as THREE from "three";

const canvas = document.getElementById("hero-canvas");
const hero = document.getElementById("hero3d");
const tip = document.getElementById("hero-tip");
const toggle = document.getElementById("hero-toggle");

if (canvas && hero) {
  const data = window.FPLC_3D || [];
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const isMobile = window.matchMedia("(max-width: 760px)").matches;
  let viewRadius = isMobile ? 22 : 16;
  let paused = reduced;
  let hovered = null;
  let renderer;

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 120);
  const clock = new THREE.Clock();
  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();
  const target = { x: 0, y: 0 };
  const bars = [];

  scene.fog = new THREE.FogExp2(0x101010, 0.04);

  try {
    renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" });
  } catch (error) {
    canvas.style.display = "none";
  }

  function size() {
    const width = hero.clientWidth || window.innerWidth;
    const height = hero.clientHeight || 640;
    if (renderer) {
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.setSize(width, height, false);
    }
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    const aspect = width / height;
    viewRadius = aspect < 0.8 ? 22 : aspect < 1.0 ? 19 : 16;
  }

  if (renderer && data.length) {
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    size();

    scene.add(new THREE.AmbientLight(0xffffff, 0.5));
    const key = new THREE.DirectionalLight(0xffffff, 2.0);
    key.position.set(6, 12, 8);
    scene.add(key);
    const rim = new THREE.PointLight(0xD32F2F, 15, 28, 2);
    rim.position.set(-7, 5, 6);
    scene.add(rim);

    const floor = new THREE.Mesh(
      new THREE.PlaneGeometry(80, 80),
      new THREE.MeshStandardMaterial({ color: 0x0a0a0a, roughness: 1, metalness: 0 })
    );
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = -0.03;
    scene.add(floor);

    const grid = new THREE.GridHelper(60, 60, 0x3a3a3a, 0x1e1e1e);
    grid.material.transparent = true;
    grid.material.opacity = 0.55;
    scene.add(grid);

    const maxLots = Math.max(...data.map((item) => item.lots || 1), 1);
    data.forEach((item, index) => {
      const height = 1.4 + Math.sqrt((item.lots || 1) / maxLots) * 4.8;
      const geometry = new THREE.BoxGeometry(1.2, height, 1.2);
      const color = new THREE.Color(item.color || "#E8E4DB");
      const material = new THREE.MeshStandardMaterial({
        color, emissive: color, emissiveIntensity: 0.08, roughness: 0.55, metalness: 0.12,
      });
      const mesh = new THREE.Mesh(geometry, material);
      const x = (index - (data.length - 1) / 2) * 2.4;
      mesh.position.set(x, height / 2, 0);
      mesh.userData = { id: item.id, name: item.name, median: item.median, height, baseX: x, phase: index * 1.7, grow: 0 };
      const edges = new THREE.LineSegments(
        new THREE.EdgesGeometry(geometry),
        new THREE.LineBasicMaterial({ color: color.clone().offsetHSL(0, 0, 0.35), transparent: true, opacity: 0.45 })
      );
      mesh.add(edges);
      scene.add(mesh);
      bars.push(mesh);

      const ring = new THREE.Mesh(
        new THREE.RingGeometry(1.0, 1.22, 56),
        new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.18, side: THREE.DoubleSide })
      );
      ring.rotation.x = -Math.PI / 2;
      ring.position.set(x, 0.015, 0);
      scene.add(ring);
    });

    const core = new THREE.Mesh(
      new THREE.IcosahedronGeometry(2.5, 1),
      new THREE.MeshBasicMaterial({ color: 0xD32F2F, wireframe: true, transparent: true, opacity: 0.10 })
    );
    core.position.set(0, 6.4, -2.5);
    scene.add(core);

    const count = isMobile ? 160 : 360;
    const positions = new Float32Array(count * 3);
    for (let i = 0; i < count; i += 1) {
      positions[i * 3] = (Math.random() - 0.5) * 36;
      positions[i * 3 + 1] = Math.random() * 13;
      positions[i * 3 + 2] = (Math.random() - 0.5) * 22;
    }
    const particleGeometry = new THREE.BufferGeometry();
    particleGeometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    const particles = new THREE.Points(
      particleGeometry,
      new THREE.PointsMaterial({ color: 0xE8E4DB, size: 0.045, transparent: true, opacity: 0.35, blending: THREE.AdditiveBlending, depthWrite: false })
    );
    scene.add(particles);

    function setHover(bar, event) {
      hovered = bar;
      if (!tip) return;
      if (!bar) {
        tip.classList.remove("show");
        canvas.style.cursor = "grab";
        return;
      }
      const rect = hero.getBoundingClientRect();
      tip.textContent = `${bar.userData.name} · ${Math.round(bar.userData.median).toLocaleString("ru-RU")} ₽`;
      tip.style.left = `${event.clientX - rect.left}px`;
      tip.style.top = `${event.clientY - rect.top}px`;
      tip.classList.add("show");
      canvas.style.cursor = "pointer";
    }

    canvas.addEventListener("pointermove", (event) => {
      const rect = canvas.getBoundingClientRect();
      pointer.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
      target.x = pointer.x;
      target.y = pointer.y;
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(bars, false);
      setHover(hits.length ? hits[0].object : null, event);
    });
    canvas.addEventListener("pointerleave", () => { target.x = 0; target.y = 0; setHover(null, {}); });
    canvas.addEventListener("click", () => {
      if (hovered) window.location.href = `c/${hovered.userData.id}/`;
    });

    function renderStatic() {
      bars.forEach((bar) => {
        bar.userData.grow = 1;
        bar.scale.y = 1;
        bar.position.y = bar.userData.height / 2;
      });
      camera.position.set(0, 7.2, viewRadius);
      camera.lookAt(0, 2.4, 0);
      renderer.render(scene, camera);
    }

    function frame() {
      requestAnimationFrame(frame);
      if (paused || document.hidden) return;
      const dt = Math.min(clock.getDelta(), 0.05);
      const t = clock.elapsedTime;
      const angle = Math.sin(t * 0.16) * 0.2;
      const scroll = Math.min(window.scrollY / 700, 1);
      camera.position.x += (Math.sin(angle) * viewRadius + target.x * 1.9 - camera.position.x) * 0.04;
      camera.position.z += (Math.cos(angle) * viewRadius - camera.position.z) * 0.04;
      camera.position.y += (7.2 + target.y * 1.0 + scroll * 2.6 - camera.position.y) * 0.04;
      camera.lookAt(0, 2.3 + scroll * 1.4, 0);

      bars.forEach((bar, index) => {
        const grow = Math.min(1, (bar.userData.grow || 0) + dt * 1.15);
        bar.userData.grow = grow;
        const eased = 1 - Math.pow(1 - grow, 3);
        bar.scale.y = eased;
        bar.position.y = bar.userData.height * eased / 2 + Math.sin(t * 0.7 + bar.userData.phase) * 0.04 * eased;
        bar.rotation.y = Math.sin(t * 0.18 + index) * 0.04;
      });
      particles.rotation.y = t * 0.012;
      core.rotation.y = t * 0.14;
      core.rotation.x = Math.sin(t * 0.18) * 0.15;
      renderer.render(scene, camera);
    }

    if (paused) renderStatic();
    frame();

    if (toggle) {
      toggle.textContent = paused ? "Включить" : "Пауза";
      toggle.setAttribute("aria-pressed", String(paused));
      toggle.addEventListener("click", () => {
        paused = !paused;
        toggle.textContent = paused ? "Включить" : "Пауза";
        toggle.setAttribute("aria-pressed", String(paused));
        if (paused) renderStatic();
      });
    }

    window.addEventListener("resize", () => { size(); if (paused) renderStatic(); });
  }
}
