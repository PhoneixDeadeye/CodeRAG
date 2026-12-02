/**
 * A zero-JavaScript decorative background.
 *
 * The previous WebGL particle scene downloaded nearly 1 MB and could fail on
 * low-power devices. The application shell is more reliable with CSS-only
 * layers; interactive 3D views remain available where they provide product
 * value rather than decorating every page.
 */
const ThreeBackground = () => (
  <div
    aria-hidden="true"
    className="absolute inset-0 z-0 pointer-events-none overflow-hidden bg-[#050505]"
  >
    <div className="absolute -top-1/3 left-1/4 h-[42rem] w-[42rem] rounded-full bg-indigo-500/10 blur-3xl" />
    <div className="absolute -bottom-1/3 -right-1/4 h-[36rem] w-[36rem] rounded-full bg-cyan-500/10 blur-3xl" />
    <div className="absolute inset-0 bg-[linear-gradient(rgba(255,255,255,0.025)_1px,transparent_1px),linear-gradient(90deg,rgba(255,255,255,0.025)_1px,transparent_1px)] bg-[size:3rem_3rem]" />
  </div>
)

export default ThreeBackground
