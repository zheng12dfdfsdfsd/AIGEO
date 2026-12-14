interface Point {
  label: string;
  value: number;
}

interface Props {
  title: string;
  unit: string;
  points: Point[];
  tone: "score" | "issues";
  maxValue?: number;
}

const WIDTH = 720;
const HEIGHT = 200;
const PADDING = { top: 16, right: 16, bottom: 28, left: 36 };

export function TrendChart({ title, unit, points, tone, maxValue }: Props) {
  const values = points.map((point) => point.value);
  const max = maxValue ?? Math.max(1, ...values);
  const plotWidth = WIDTH - PADDING.left - PADDING.right;
  const plotHeight = HEIGHT - PADDING.top - PADDING.bottom;
  const stepX = points.length > 1 ? plotWidth / (points.length - 1) : 0;

  const coords = points.map((point, index) => {
    const x = PADDING.left + (points.length > 1 ? index * stepX : plotWidth / 2);
    const y = PADDING.top + plotHeight * (1 - point.value / max);
    return { ...point, x, y };
  });

  const linePoints = coords.map((point) => `${point.x},${point.y}`).join(" ");
  const baseY = PADDING.top + plotHeight;
  const areaPoints =
    coords.length > 1
      ? `${coords[0].x},${baseY} ${linePoints} ${coords[coords.length - 1].x},${baseY}`
      : "";
  const gridLines = [0, 0.5, 1].map((ratio) => ({
    ratio,
    value: Math.round(max * ratio),
  }));

  return (
    <div className="trend-chart">
      <div className="trend-chart-head">
        <h3>{title}</h3>
        <span className="trend-chart-unit">单位：{unit.trim()}</span>
      </div>
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={`${title}折线图`}>
        {gridLines.map((line) => {
          const y = PADDING.top + plotHeight * (1 - line.value / max);
          return (
            <g key={line.ratio}>
              <line
                className="chart-grid"
                x1={PADDING.left}
                x2={WIDTH - PADDING.right}
                y1={y}
                y2={y}
              />
              <text className="chart-axis" x={PADDING.left - 8} y={y + 4} textAnchor="end">
                {line.value}
              </text>
            </g>
          );
        })}
        {areaPoints ? <polygon className={`chart-area-${tone}`} points={areaPoints} /> : null}
        {coords.length > 1 ? (
          <polyline className={`chart-line chart-line-${tone}`} points={linePoints} />
        ) : null}
        {coords.map((point, index) => {
          const showLabel =
            coords.length <= 4 ||
            index === 0 ||
            index === coords.length - 1 ||
            index === Math.floor((coords.length - 1) / 2);
          return (
            <g key={`${point.label}-${point.x}`}>
              <circle className={`chart-dot chart-dot-${tone}`} cx={point.x} cy={point.y} r={3.5}>
                <title>{`${point.label}：${point.value}${unit}`}</title>
              </circle>
              {showLabel ? (
                <text className="chart-axis chart-x" x={point.x} y={HEIGHT - 8} textAnchor="middle">
                  {point.label}
                </text>
              ) : null}
            </g>
          );
        })}
      </svg>
    </div>
  );
}
