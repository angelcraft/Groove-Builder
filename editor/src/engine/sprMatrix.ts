// PR #10 f60e5f5: native column-major 4x3 affine matrices.
export type SprMatrix = readonly number[];
export const SPR_IDENTITY: SprMatrix = [1,0,0,0,1,0,0,0,1,0,0,0];

function validate(matrix: SprMatrix) {
  if (matrix.length !== 12 || !matrix.every(Number.isFinite))
    throw Error('Expected twelve finite SPR matrix coefficients');
}

export function sprPartMatrix(transform: readonly number[]): SprMatrix {
  if (transform.length !== 5 || !transform.every(Number.isFinite))
    throw Error('Invalid SPR part transform');
  const [sx, sy, angle, x, y] = transform;
  const c = Math.cos(angle), s = Math.sin(angle);
  return [c*sx,s*sx,0,-s*sy,c*sy,0,0,0,1,x,y,0];
}

// Native 0x4F1470(A, B) returns B*A, applying A first.
export function sprMultiply(a: SprMatrix, b: SprMatrix): SprMatrix {
  validate(a); validate(b);
  const result = new Array<number>(12);
  for (let column = 0; column < 4; column++) {
    for (let row = 0; row < 3; row++) {
      result[column*3+row] =
        b[row]*a[column*3] + b[3+row]*a[column*3+1] +
        b[6+row]*a[column*3+2] + (column === 3 ? b[9+row] : 0);
    }
  }
  return result;
}

export interface SprWorldChain {
  managerRoot: SprMatrix;
  object128: SprMatrix;
  object130: SprMatrix;
  localObject: SprMatrix;
  object138: SprMatrix;
  object88: SprMatrix;
}

export function sprWorldMatrix(chain: SprWorldChain): SprMatrix {
  // 0x4F6EE0 order. Values must come from the runtime object trace.
  const outerToInner = [chain.managerRoot, chain.object128, chain.object130,
    chain.localObject, chain.object138, chain.object88];
  let world: SprMatrix = SPR_IDENTITY;
  for (const local of outerToInner) world = sprMultiply(local, world);
  return world;
}

export function sprWorldVertices(rect: readonly number[], part: SprMatrix, world: SprMatrix) {
  if (rect.length !== 4 || !rect.every(Number.isFinite) || rect[2] <= 0 || rect[3] <= 0)
    throw Error('Invalid SPR rectangle');
  const matrix = sprMultiply(part, world);
  const halfW = rect[2]/2, halfH = rect[3]/2;
  return [[-halfW,-halfH],[halfW,-halfH],[halfW,halfH],[-halfW,halfH]].map(([x,y]) => [
    matrix[0]*x + matrix[3]*y + matrix[9],
    matrix[1]*x + matrix[4]*y + matrix[10],
    matrix[2]*x + matrix[5]*y + matrix[11],
  ]);
}
