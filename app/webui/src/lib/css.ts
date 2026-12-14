// Resolve a CSS custom property (light-dark() included) to a concrete colour, for canvas and SVG drawing.
let probe: HTMLElement | null = null;

export function css(v: string): string {
  if (!probe) {
    probe = document.createElement("i");
    probe.style.display = "none";
    document.body.append(probe);
  }
  probe.style.color = `var(${v})`;
  return getComputedStyle(probe).color;
}
