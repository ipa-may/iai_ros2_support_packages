// 3D preview of the generated package: base_link and link_1 meshes, collision boxes and frames,
// in the ROS convention (Z up). Units are metres, as in the URDF.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

function meshFrom(tris, color) {
  const geom = new THREE.BufferGeometry();
  geom.setAttribute('position', new THREE.BufferAttribute(tris, 3));
  geom.computeVertexNormals();
  return new THREE.Mesh(geom, new THREE.MeshStandardMaterial({ color, roughness: 0.6, metalness: 0.1 }));
}

function boxesFrom(boxes, color) {
  const group = new THREE.Group();
  for (const [c, s] of boxes) {
    const edges = new THREE.EdgesGeometry(new THREE.BoxGeometry(s[0], s[1], s[2]));
    const line = new THREE.LineSegments(edges, new THREE.LineBasicMaterial({ color }));
    line.position.set(c[0], c[1], c[2]);
    group.add(line);
  }
  return group;
}

export class Viewer {
  constructor(el) {
    this.el = el;
    this.renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
    this.renderer.setPixelRatio(window.devicePixelRatio);
    el.appendChild(this.renderer.domElement);

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x30343b);
    this.scene.add(new THREE.HemisphereLight(0xffffff, 0x444444, 1.6));
    const sun = new THREE.DirectionalLight(0xffffff, 1.8);
    sun.position.set(1, -2, 3);
    this.scene.add(sun);

    this.camera = new THREE.PerspectiveCamera(40, 1, 0.001, 50);
    this.camera.up.set(0, 0, 1);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.addEventListener('change', () => this.render());

    this.root = new THREE.Group();
    this.scene.add(this.root);
    new ResizeObserver(() => this.resize()).observe(el);
    this.resize();
  }

  show({ base, slider, baseBoxes, sliderBoxes, flangeZ }) {
    this.root.clear();
    this.base = meshFrom(base, 0xeeeeee);       // material_iai_white
    this.root.add(this.base);
    this.link1 = new THREE.Group();             // moves with joint_1 along +X
    this.link1.add(meshFrom(slider, 0x8a8f96)); // material_iai_grey
    this.root.add(this.link1);

    this.boxes = [boxesFrom(baseBoxes, 0xff9800), boxesFrom(sliderBoxes, 0xffd54f)];
    this.root.add(this.boxes[0]);
    this.link1.add(this.boxes[1]);

    const size = new THREE.Box3().setFromObject(this.base).getSize(new THREE.Vector3());
    const axis = Math.max(0.03, Math.min(0.08, size.x / 4));
    const tool0 = new THREE.AxesHelper(axis);
    tool0.position.set(0, 0, flangeZ);          // tool0: same orientation as link_1
    this.frames = [new THREE.AxesHelper(axis), tool0];
    this.root.add(this.frames[0]);
    this.link1.add(tool0);
    for (const f of this.frames) {
      f.material.depthTest = false;
      f.renderOrder = 1;
    }

    // look at the actuator from the front left, a little above
    const bounds = new THREE.Box3().setFromObject(this.root);
    const centre = bounds.getCenter(new THREE.Vector3());
    const radius = bounds.getSize(new THREE.Vector3()).length() / 2;
    const dist = radius / Math.sin(THREE.MathUtils.degToRad(this.camera.fov / 2)) * 0.75;
    this.camera.position.copy(centre).add(new THREE.Vector3(-0.45, -0.8, 0.45).normalize().multiplyScalar(dist));
    this.controls.target.copy(centre);
    this.controls.update();
    this.render();
  }

  setJoint(q) {
    if (this.link1) this.link1.position.x = q;
    this.render();
  }

  setBoxes(on) {
    for (const b of this.boxes || []) b.visible = on;
    this.render();
  }

  setFrames(on) {
    for (const f of this.frames || []) f.visible = on;
    this.render();
  }

  resize() {
    const w = this.el.clientWidth;
    const h = this.el.clientHeight;
    if (!w || !h) return;
    this.renderer.setSize(w, h);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.render();
  }

  render() {
    this.renderer.render(this.scene, this.camera);
  }
}
