"use strict";

// Tests sans navigateur, sans réseau ni données réelles. Exécuter avec node --test atlas/test_atlas.cjs.
const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const html = fs.readFileSync(path.join(__dirname, "index.html"), "utf8");
const source = html.match(/<script id="core">([\s\S]*?)<\/script>/)[1];
const {decode, compare, sample, distance, museum} =
  vm.runInNewContext(source + "\n({decode,compare,sample,distance,museum})", {});

function archive(time, x, points) {
  return {
    carte_id: 777, source: "archive", sauvegarde: {horodatage: time}, pas_mm: 50,
    fenetre_archive: {axes:"[x][y]", origine_mm:[x, -50], pas_mm:50, dimensions_xy:[4, 2]},
    grilles_archive: {pieces:[[0,1],[2,2],[2,3],[3,0]]},
    obstacles_xy_code: points, cases_obstacles: points.length
  };
}

test("Indexation [x][y], origine négative et limites de case", () => {
  const g = decode({carte_id:777, plan:{
    axes:"pixel[x][y]", origine_mm:[-150, 200], pas_mm:50,
    pixel:[[1, 2], [3, 4], [5, 255]]
  }}).rooms;
  assert.equal(sample(g, [-150, 200]), 1);
  assert.equal(sample(g, [-100, 200]), 3);
  assert.equal(sample(g, [-125, 275]), 2);
  assert.equal(sample(g, [-1, 299]), 255);
  assert.equal(sample(g, [0, 299]), undefined);
  assert.equal(sample(g, [-151, 200]), undefined);
  assert.equal(distance([-1000, 0], [2000, -4000]), 5000);
});

test("Le résultat de la démo est identique quel que soit l’ordre des fichiers", () => {
  const [plan, a, b] = museum();
  assert.equal(sample(plan.rooms, [0, 0]), 3);
  const diff = compare(b,a);
  assert.equal(diff.a, a);
  assert.equal(diff.b, b);
  assert.equal(diff.added.length, 5);
  assert.equal(diff.removed.length, 3);
  assert.equal(diff.changed.length, 1);
  assert.equal(diff.same.length, 5);
  assert.equal(diff.changed[0][2], 4);
  assert.equal(diff.changed[0][3], 1);
});

test("Fenêtres décalées, hors champ exclu, doublon identique compté une fois", () => {
  const a = decode(archive(1, -100, [[-75,-25,1], [-25,25,4], [25,25,7], [25,25,7]]));
  const b = decode(archive(2, -50, [[125,25,3], [-25,25,8], [75,-25,6]]));
  const diff = compare(a,b);
  assert.equal(diff.bounds.x, -50);
  assert.equal(diff.bounds.right, 100);
  assert.equal(diff.removed.length, 1);
  assert.equal(diff.removed[0][0], 25);
  assert.equal(diff.added.length, 1);
  assert.equal(diff.added[0][0], 75);
  assert.equal(diff.changed.length, 1);
  assert.equal(diff.changed[0][0], -25);
});

test("Archive sans grille affichable seule, absence de couche distincte d’une liste vide", () => {
  const raw = archive(1, 0, [[25,-25,7]]);
  const a = decode({...raw, fenetre_archive:null, grilles_archive:null});
  assert.equal(a.bounds.x, 0);
  assert.equal(a.bounds.y, -50);
  assert.throws(() => compare(a,decode(archive(2,0,[]))), /fenêtres/);
  assert.throws(() => decode({...raw, obstacles_xy_code:null}), /obstacles/);
  assert.equal(compare(decode(raw),decode(archive(2,0,[]))).removed.length, 1);
});

test("Refuser les paires ambiguës, décalées hors grille ou incompatibles", () => {
  const a = decode(archive(1, 0, []));
  assert.throws(() => compare(a,a), /horodatage/);
  assert.throws(() => compare(a,decode({...archive(2,0,[]),carte_id:888})), /différentes/);
  assert.throws(() => compare(a,decode(archive(2,200,[]))), /recouvrent/);
  assert.throws(() => decode(archive(2,1,[])), /incompatibles/);
  assert.throws(() => decode(archive(2,0,[[0,-25,1]])), /obstacles/);
  assert.throws(() => compare(a,decode(archive(2,0,[[25,-25,1],[25,-25,2]]))), /codes différents/);
  assert.throws(() => decode({...archive(2,0,[]),origine_locale_indices:[0,0]}), /Origines/);
  assert.throws(() => decode({...archive(2,0,[]),cases_obstacles:1}), /obstacles/);
});

test("Refuser une grille irrégulière ou la réponse MCP seule", () => {
  assert.throws(() => decode({grilles_json:"export.json"}), /réponse/);
  assert.throws(() => decode({couches_json:"export.json"}), /réponse/);
  assert.throws(() => decode({...archive(1,0,[]),grilles_archive:{pieces:[[1,2],[1]]}}), /Grille/);
  assert.throws(() => decode({carte_id:777,plan:{pixel:[[1]]}}), /axes/);
});
