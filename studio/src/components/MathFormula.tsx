import katex from "katex";

interface MathFormulaProps {
  formula: string;
  displayMode?: boolean;
  className?: string;
}

export function MathFormula({ formula, displayMode = false, className = "" }: MathFormulaProps) {
  if (!formula) return null;
  const html = katex.renderToString(formula, {
    throwOnError: false,
    displayMode,
  });
  return (
    <span
      className={className}
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}
