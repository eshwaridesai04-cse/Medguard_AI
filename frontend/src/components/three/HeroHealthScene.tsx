import { useEffect, useRef, useState } from 'react';
import { useReducedMotion } from 'framer-motion';
import { Activity, ShieldCheck, Sparkles } from 'lucide-react';
import * as THREE from 'three';

/**
 * Interactive Three.js 3D healthcare emblem for the MedGuard AI Landing Hero.
 * Features a glowing emerald medical cross, rotating faceted protective shield prism,
 * dual telemetry orbits, and floating molecular spheres. Automatically switches to
 * an elegant architectural fallback if WebGL is unsupported or blocked.
 */
export function HeroHealthScene() {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const reducedMotion = useReducedMotion();
  const [webglReady, setWebglReady] = useState(true);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    let renderer: THREE.WebGLRenderer | null = null;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        powerPreference: 'high-performance',
      });
    } catch {
      setWebglReady(false);
      return;
    }

    if (!renderer.getContext()) {
      renderer.dispose();
      setWebglReady(false);
      return;
    }

    const width = el.clientWidth || 460;
    const height = el.clientHeight || 420;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    el.innerHTML = '';
    el.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(42, width / height, 0.1, 100);
    camera.position.set(0, 0.15, 6.2);

    // Studio healthcare lighting
    const ambient = new THREE.AmbientLight(0xdcefe8, 0.9);
    scene.add(ambient);

    const keyLight = new THREE.DirectionalLight(0x6ee7b7, 1.9);
    keyLight.position.set(4, 5, 5);
    scene.add(keyLight);

    const rimLight = new THREE.PointLight(0xa9c8bc, 2.2, 16);
    rimLight.position.set(-4, -2.5, 3);
    scene.add(rimLight);

    const group = new THREE.Group();
    scene.add(group);

    // Central luminous 3D Medical Cross
    const crossGroup = new THREE.Group();
    const crossMat = new THREE.MeshPhysicalMaterial({
      color: 0x176b58,
      emissive: 0x0b3a30,
      emissiveIntensity: 0.45,
      metalness: 0.25,
      roughness: 0.18,
      clearcoat: 0.85,
      clearcoatRoughness: 0.12,
    });
    const armV = new THREE.Mesh(new THREE.BoxGeometry(0.62, 1.85, 0.44), crossMat);
    const armH = new THREE.Mesh(new THREE.BoxGeometry(1.85, 0.62, 0.44), crossMat);
    crossGroup.add(armV, armH);
    group.add(crossGroup);

    // Protective Wireframe Shield Cage (Octahedral Crystal)
    const cageGeo = new THREE.IcosahedronGeometry(1.72, 0);
    const cageWire = new THREE.WireframeGeometry(cageGeo);
    const cageMat = new THREE.LineBasicMaterial({
      color: 0xa9c8bc,
      transparent: true,
      opacity: 0.46,
    });
    const cage = new THREE.LineSegments(cageWire, cageMat);
    group.add(cage);

    // Outer Translucent Glass Halo
    const glassMat = new THREE.MeshPhysicalMaterial({
      color: 0xdcefe8,
      transparent: true,
      opacity: 0.12,
      roughness: 0.12,
      metalness: 0.05,
    });
    const haloSphere = new THREE.Mesh(new THREE.IcosahedronGeometry(1.7, 0), glassMat);
    group.add(haloSphere);

    // Dual Telemetry Orbit Rings
    const ringMat1 = new THREE.MeshBasicMaterial({
      color: 0x5eead4,
      transparent: true,
      opacity: 0.42,
    });
    const ring1 = new THREE.Mesh(new THREE.TorusGeometry(2.22, 0.02, 14, 96), ringMat1);
    ring1.rotation.x = Math.PI * 0.36;
    ring1.rotation.y = Math.PI * 0.12;
    group.add(ring1);

    const ringMat2 = new THREE.MeshBasicMaterial({
      color: 0xf4f1e8,
      transparent: true,
      opacity: 0.28,
    });
    const ring2 = new THREE.Mesh(new THREE.TorusGeometry(2.55, 0.015, 12, 96), ringMat2);
    ring2.rotation.x = -Math.PI * 0.28;
    ring2.rotation.z = Math.PI * 0.18;
    group.add(ring2);

    // Floating Molecular Wellness Spheres
    const orbs: Array<{ mesh: THREE.Mesh; radius: number; speed: number; offset: number; yAmp: number }> = [];
    const orbColors = [0xdcefe8, 0x34d399, 0xa9c8bc, 0xf4f1e8, 0x2dd4bf, 0x6ee7b7];
    const orbGeometries: THREE.BufferGeometry[] = [];
    const orbMaterials: THREE.Material[] = [];

    orbColors.forEach((hex, idx) => {
      const geo = new THREE.SphereGeometry(idx % 2 === 0 ? 0.13 : 0.09, 20, 20);
      const mat = new THREE.MeshStandardMaterial({
        color: hex,
        emissive: hex,
        emissiveIntensity: 0.3,
        roughness: 0.2,
        metalness: 0.15,
      });
      orbGeometries.push(geo);
      orbMaterials.push(mat);
      const mesh = new THREE.Mesh(geo, mat);
      scene.add(mesh);
      orbs.push({
        mesh,
        radius: 2.15 + (idx % 3) * 0.32,
        speed: 0.45 + idx * 0.11,
        offset: (idx * Math.PI) / 3,
        yAmp: 0.35 + (idx % 2) * 0.22,
      });
    });

    // Pointer parallax
    const targetRot = { x: 0, y: 0 };
    const onPointerMove = (evt: PointerEvent) => {
      const rect = el.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const nx = ((evt.clientX - rect.left) / rect.width - 0.5) * 2;
      const ny = ((evt.clientY - rect.top) / rect.height - 0.5) * 2;
      targetRot.y = nx * 0.35;
      targetRot.x = ny * 0.25;
    };
    el.addEventListener('pointermove', onPointerMove);

    const onResize = () => {
      if (!renderer) return;
      const w = el.clientWidth || 460;
      const h = el.clientHeight || 420;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    };
    window.addEventListener('resize', onResize);

    let rafId = 0;
    const clock = new THREE.Clock();

    const animate = () => {
      const t = clock.getElapsedTime();
      const speedFactor = reducedMotion ? 0 : 1;

      group.rotation.y += ((targetRot.y + t * 0.24 * speedFactor) - group.rotation.y) * 0.05;
      group.rotation.x += ((targetRot.x + Math.sin(t * 0.7) * 0.08 * speedFactor) - group.rotation.x) * 0.05;

      crossGroup.rotation.y = Math.sin(t * 0.65) * 0.22 * speedFactor;
      crossGroup.position.y = Math.sin(t * 1.4) * 0.09 * speedFactor;
      cage.rotation.y = -t * 0.16 * speedFactor;
      cage.rotation.z = t * 0.09 * speedFactor;
      ring1.rotation.z = t * 0.28 * speedFactor;
      ring2.rotation.y = -t * 0.22 * speedFactor;

      orbs.forEach((o) => {
        const angle = o.offset + t * o.speed * speedFactor;
        o.mesh.position.set(
          Math.cos(angle) * o.radius,
          Math.sin(angle * 1.3) * o.yAmp,
          Math.sin(angle) * o.radius * 0.55,
        );
      });

      renderer?.render(scene, camera);
      if (!reducedMotion) {
        rafId = requestAnimationFrame(animate);
      }
    };

    animate();

    return () => {
      cancelAnimationFrame(rafId);
      el.removeEventListener('pointermove', onPointerMove);
      window.removeEventListener('resize', onResize);

      armV.geometry.dispose();
      armH.geometry.dispose();
      crossMat.dispose();
      cageGeo.dispose();
      cageWire.dispose();
      cageMat.dispose();
      haloSphere.geometry.dispose();
      glassMat.dispose();
      ring1.geometry.dispose();
      ringMat1.dispose();
      ring2.geometry.dispose();
      ringMat2.dispose();
      orbGeometries.forEach((g) => g.dispose());
      orbMaterials.forEach((m) => m.dispose());

      renderer?.dispose();
      if (renderer?.domElement.parentNode === el) {
        el.removeChild(renderer.domElement);
      }
    };
  }, [reducedMotion]);

  if (!webglReady) {
    return (
      <div
        className="mg-glass-dark mg-float-slow"
        style={{
          height: 400,
          display: 'grid',
          placeItems: 'center',
          padding: 28,
          position: 'relative',
          overflow: 'hidden',
        }}
      >
        <div style={{ textAlign: 'center' }}>
          <div
            className="mg-heartbeat"
            style={{
              width: 88,
              height: 88,
              borderRadius: 24,
              background: 'linear-gradient(135deg, #176B58 0%, #164F48 100%)',
              display: 'grid',
              placeItems: 'center',
              margin: '0 auto 18px',
              boxShadow: '0 0 42px rgba(23, 107, 88, 0.55)',
            }}
          >
            <ShieldCheck size={42} color="#DCEFE8" />
          </div>
          <div style={{ fontWeight: 700, fontSize: '1.15rem', color: '#F4F1E8' }}>MedGuard Integrity Core</div>
          <div style={{ color: '#A9C8BC', fontSize: '0.88rem', marginTop: 6 }}>
            AES-256-GCM · RLS Protected · EN / KN / HI
          </div>
        </div>
      </div>
    );
  }

  return (
    <div style={{ position: 'relative', width: '100%', height: 420 }}>
      <div
        ref={containerRef}
        aria-label="Interactive 3D MedGuard AI healthcare shield visualization"
        style={{
          width: '100%',
          height: '100%',
          cursor: 'grab',
          borderRadius: 24,
          background:
            'radial-gradient(circle at 50% 48%, rgba(23, 107, 88, 0.28) 0%, rgba(16, 44, 53, 0.1) 62%, transparent 78%)',
        }}
      />

      {/* Floating translucent medical telemetry badges anchored in 3D space */}
      <div
        className="mg-glass-dark mg-float-slow"
        style={{
          position: 'absolute',
          top: 18,
          left: 14,
          padding: '9px 13px',
          display: 'flex',
          alignItems: 'center',
          gap: 8,
          color: '#DCEFE8',
          fontSize: '0.78rem',
          fontWeight: 600,
          pointerEvents: 'none',
        }}
      >
        <ShieldCheck size={15} color="#6EE7B7" /> AES-256-GCM Vault
      </div>

      <div
        className="mg-glass-dark"
        style={{
          position: 'absolute',
          bottom: 22,
          right: 12,
          padding: '9px 13px',
          display: 'flex',
          alignItems: 'center',
          gap: 8,
          color: '#F4F1E8',
          fontSize: '0.78rem',
          fontWeight: 600,
          pointerEvents: 'none',
        }}
      >
        <Activity size={15} className="mg-heartbeat" color="#6EE7B7" /> Report Verification & Trends
        <Sparkles size={13} color="#A9C8BC" />
      </div>
    </div>
  );
}
