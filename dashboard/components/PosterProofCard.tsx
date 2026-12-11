"use client";

import { ArrowUpRight } from "lucide-react";
import {
  formatIstTimestamp,
  formatPillarName,
  type PostRecord,
} from "@/lib/dashboardData";

type PosterProofCardProps = {
  post: PostRecord | null;
};

const THEME_ACCENTS: Record<string, { bar: string; surface: string }> = {
  coral_pop: { bar: "#ff5c5c", surface: "#171416" },
  lime_spark: { bar: "#b8ff3b", surface: "#131712" },
  electric_sky: { bar: "#38bdf8", surface: "#11161c" },
  violet_hype: { bar: "#a855f7", surface: "#16131c" },
  emerald_editorial: { bar: "#34d399", surface: "#101715" },
};

export function PosterProofCard({ post }: PosterProofCardProps) {
  const themeStyle =
    (post?.theme && THEME_ACCENTS[post.theme]) || {
      bar: "#3b82f6",
      surface: "#121417",
    };

  if (!post) {
    return (
      <section className="panel proof-shell" aria-label="Latest press proof">
        <div className="panel-header" style={{ marginBottom: 0 }}>
          <div>
            <h2 className="panel-title">Latest press proof</h2>
            <span className="panel-subtitle">Single 1080x1350 editorial poster</span>
          </div>
        </div>
        <div className="poster-frame" style={{ backgroundColor: themeStyle.surface }}>
          <div className="poster-top">
            <span className="poster-pillar-bar">
              <span className="poster-swatch" style={{ backgroundColor: themeStyle.bar }} />
              JayWorks
            </span>
            <span className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
              1080x1350
            </span>
          </div>
          <div>
            <p className="poster-headline" style={{ color: "var(--text-secondary)" }}>
              No Facebook poster recorded yet
            </p>
            <div className="poster-divider" style={{ backgroundColor: themeStyle.bar }} />
          </div>
          <div className="poster-meta-row">
            <span>Awaiting first run</span>
            <span className="mono">17:00 IST</span>
          </div>
        </div>
      </section>
    );
  }

  return (
    <section className="panel proof-shell" aria-label="Latest press proof">
      <div className="panel-header" style={{ marginBottom: 0 }}>
        <div>
          <h2 className="panel-title">Latest press proof</h2>
          <span className="panel-subtitle">
            {post.mirroredFromInstagram ? "Mirrored from Instagram" : "Auto-generated topic"}
          </span>
        </div>
        <span className="mono" style={{ fontSize: 12, color: "var(--text-muted)" }}>
          {post.theme || "editorial"}
        </span>
      </div>

      <div className="poster-frame" style={{ backgroundColor: themeStyle.surface }}>
        <div className="poster-top">
          <span className="poster-pillar-bar">
            <span className="poster-swatch" style={{ backgroundColor: themeStyle.bar }} />
            {formatPillarName(post.pillar)}
          </span>
          <span className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
            1080x1350
          </span>
        </div>

        <div>
          <h3 className="poster-headline">{post.topic}</h3>
          <div className="poster-divider" style={{ backgroundColor: themeStyle.bar }} />
          <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
            {post.externalId ? (
              <span className="mono">Post {post.externalId}</span>
            ) : (
              <span>Generated package</span>
            )}
          </div>
        </div>

        <div className="poster-meta-row">
          <span>JayWorks</span>
          <span className="mono">{formatIstTimestamp(post.updatedAt || post.generatedAt)}</span>
        </div>
      </div>

      <div className="proof-footer">
        <span className="status-inline">
          <span
            className={`dot ${
              post.status === "submitted" || post.status === "succeeded"
                ? "dot-positive"
                : post.status === "failed"
                  ? "dot-negative"
                  : "dot-warning"
            }`}
          />
          {post.status === "submitted"
            ? "Published via Graph API"
            : post.status === "succeeded"
              ? "Verified on Page"
              : post.status}
        </span>

        {post.permalink ? (
          <a
            href={post.permalink}
            target="_blank"
            rel="noreferrer"
            className="text-link"
          >
            Open on Facebook
            <ArrowUpRight size={16} strokeWidth={1.5} />
          </a>
        ) : post.runUrl ? (
          <a
            href={post.runUrl}
            target="_blank"
            rel="noreferrer"
            className="text-link"
          >
            Inspect run
            <ArrowUpRight size={16} strokeWidth={1.5} />
          </a>
        ) : null}
      </div>
    </section>
  );
}
