"use client";

import { useState } from "react";
import type { CadenceDay } from "@/lib/dashboardData";

type CadenceChartProps = {
  days: CadenceDay[];
};

export function CadenceChart({ days }: CadenceChartProps) {
  const [hoveredIndex, setHoveredIndex] = useState<number | null>(null);

  const maxTotal = Math.max(
    2,
    ...days.map((d) => d.mirroredCount + d.autoCount),
  );
  const viewWidth = 672;
  const viewHeight = 260;
  const padLeft = 28;
  const padRight = 12;
  const padTop = 16;
  const padBottom = 28;
  const plotWidth = viewWidth - padLeft - padRight;
  const plotHeight = viewHeight - padTop - padBottom;

  const slotWidth = plotWidth / Math.max(1, days.length);
  const barWidth = Math.min(26, Math.max(12, Math.floor(slotWidth * 0.56)));

  const gridLevels = [0, 1, maxTotal];
  const hoveredDay = hoveredIndex !== null ? days[hoveredIndex] : null;

  return (
    <section className="panel" aria-label="14-day publishing cadence">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">14-day publishing cadence</h2>
          <span className="panel-subtitle">
            Daily 09:00 + 17:00 IST runs split by topic source
          </span>
        </div>
        <div className="chart-header-right">
          <span className="legend-item">
            <span className="dot dot-accent" />
            Instagram sync
          </span>
          <span className="legend-item">
            <span className="dot dot-muted" />
            Auto topic
          </span>
        </div>
      </div>

      <div className="chart-hover-strip">
        {hoveredDay ? (
          <>
            <span className="mono">
              {hoveredDay.label} — {hoveredDay.mirroredCount + hoveredDay.autoCount}{" "}
              {hoveredDay.mirroredCount + hoveredDay.autoCount === 1 ? "run" : "runs"} (
              {hoveredDay.publishedCount} published)
            </span>
            <span style={{ color: "var(--text-muted)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              {hoveredDay.topTopic || "No topic recorded"}
            </span>
          </>
        ) : (
          <span style={{ color: "var(--text-muted)" }}>
            Hover a day bar to inspect topic output
          </span>
        )}
      </div>

      <svg
        viewBox={`0 0 ${viewWidth} ${viewHeight}`}
        className="chart-svg"
        role="img"
        aria-label="14-day Facebook publishing cadence chart"
      >
        {gridLevels.map((level) => {
          const y = padTop + plotHeight - (level / maxTotal) * plotHeight;
          return (
            <g key={level}>
              <line
                x1={padLeft}
                x2={viewWidth - padRight}
                y1={y}
                y2={y}
                stroke="rgba(237, 237, 237, 0.08)"
                strokeWidth={1}
              />
              <text
                x={padLeft - 8}
                y={y + 4}
                textAnchor="end"
                fill="#85858b"
                fontSize={11}
                fontFamily="var(--font-mono), monospace"
              >
                {level}
              </text>
            </g>
          );
        })}

        {days.map((day, idx) => {
          const total = day.mirroredCount + day.autoCount;
          const xCenter = padLeft + slotWidth * idx + slotWidth / 2;
          const x = xCenter - barWidth / 2;
          const autoHeight = (day.autoCount / maxTotal) * plotHeight;
          const mirroredHeight = (day.mirroredCount / maxTotal) * plotHeight;
          const baseY = padTop + plotHeight;
          const isActive = hoveredIndex === idx;
          const showLabel = idx === 0 || idx === 6 || idx === days.length - 1 || idx % 3 === 0;

          return (
            <g
              key={day.isoDate}
              onMouseEnter={() => setHoveredIndex(idx)}
              onMouseLeave={() => setHoveredIndex(null)}
              style={{ cursor: "default" }}
            >
              <rect
                x={padLeft + slotWidth * idx}
                y={padTop}
                width={slotWidth}
                height={plotHeight + padBottom}
                fill={isActive ? "rgba(237, 237, 237, 0.03)" : "transparent"}
                rx={4}
              />

              {total === 0 ? (
                <rect
                  x={x}
                  y={baseY - 2}
                  width={barWidth}
                  height={2}
                  rx={1}
                  fill="rgba(237, 237, 237, 0.12)"
                />
              ) : (
                <>
                  {day.autoCount > 0 && (
                    <rect
                      x={x}
                      y={baseY - autoHeight}
                      width={barWidth}
                      height={Math.max(4, autoHeight)}
                      rx={day.mirroredCount > 0 ? 0 : 4}
                      fill={isActive ? "#71717a" : "#525258"}
                    />
                  )}
                  {day.mirroredCount > 0 && (
                    <rect
                      x={x}
                      y={baseY - autoHeight - mirroredHeight}
                      width={barWidth}
                      height={Math.max(4, mirroredHeight)}
                      rx={4}
                      fill={isActive ? "#60a5fa" : "#3b82f6"}
                    />
                  )}
                </>
              )}

              {showLabel && (
                <text
                  x={xCenter}
                  y={viewHeight - 6}
                  textAnchor="middle"
                  fill={isActive ? "#ededed" : "#85858b"}
                  fontSize={11}
                  fontFamily="var(--font-mono), monospace"
                >
                  {day.label}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </section>
  );
}
