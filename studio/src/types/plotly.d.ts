declare module "plotly.js-dist-min" {
  const Plotly: {
    newPlot: (
      root: HTMLElement,
      data: Array<Record<string, unknown>>,
      layout?: Record<string, unknown>,
      config?: Record<string, unknown>
    ) => Promise<unknown>;
    purge: (root: HTMLElement) => void;
    downloadImage: (
      root: HTMLElement,
      opts: { format: string; width: number; height: number; filename: string }
    ) => Promise<string>;
    Plots?: {
      resize: (root: HTMLElement) => void;
    };
  };
  export default Plotly;
}
