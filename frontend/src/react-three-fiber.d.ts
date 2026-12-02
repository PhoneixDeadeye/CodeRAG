import type { ThreeElements } from '@react-three/fiber';

declare module 'react' {
  namespace JSX {
    // This empty extension is required to merge React's intrinsic JSX elements
    // with React Three Fiber's mesh and geometry element types.
    // eslint-disable-next-line @typescript-eslint/no-empty-object-type
    interface IntrinsicElements extends ThreeElements {}
  }
}
