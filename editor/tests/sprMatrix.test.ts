import test from 'node:test';
import assert from 'node:assert/strict';
import {SPR_IDENTITY, sprPartMatrix, sprMultiply, sprWorldMatrix, sprWorldVertices} from '../src/engine/sprMatrix.ts';

test('native B*A applies translation before rotation', () => {
  const translation = sprPartMatrix([1,1,0,10,0]);
  const rotation = sprPartMatrix([1,1,Math.PI/2,0,0]);
  const m = sprMultiply(translation, rotation);
  assert.ok(Math.abs(m[9]) < 1e-12);
  assert.ok(Math.abs(m[10]-10) < 1e-12);
});

test('world chain preserves outer transforms and centered quad', () => {
  const world = sprWorldMatrix({managerRoot:sprPartMatrix([1,1,0,100,50]),
    object128:sprPartMatrix([2,2,0,0,0]),object130:SPR_IDENTITY,
    localObject:sprPartMatrix([1,1,0,3,4]),object138:SPR_IDENTITY,object88:SPR_IDENTITY});
  const points = sprWorldVertices([0,0,10,20],sprPartMatrix([1,1,0,1,2]),world);
  assert.deepEqual(points[0],[98,42,0]);
  assert.deepEqual(points[2],[118,82,0]);
});

test('invalid matrices and nonfinite input are rejected', () => {
  assert.throws(()=>sprMultiply([],SPR_IDENTITY));
  assert.throws(()=>sprPartMatrix([1,1,NaN,0,0]));
});
