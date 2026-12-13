"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  ArrowUpRight,
  BookOpen,
  CalendarClock,
  FileCheck2,
  GitBranch,
  LayoutGrid,
  Menu,
  RefreshCw,
  Search,
  X,
} from "lucide-react";
import { CadenceChart } from "@/components/CadenceChart";
import { PosterProofCard } from "@/components/PosterProofCard";
import {
  fetchDashboardData,
  formatIstTimestamp,
  formatPillarName,
  INSTAGRAM_REPO,
  OWNER_REPO,
  type DashboardData,
  type PostRecord,
  type PostStatus,
} from "@/lib/dashboardData";

type Section = "overview" | "ledger" | "topics" | "workflows";
type StatusFilter = "all" | "published" | "failed" | "unresolved";

const STATUS_LABELS: Record<PostStatus, string> = {
  submitted: "Published",
  succeeded: "Verified",
  failed: "Failed",
  unknown: "Needs check",
  in_progress: "In progress",
  pending: "Pending",
  history_only: "Preview only",
};

function statusDotClass(status: PostStatus): string {
  if (status === "submitted" || status === "succeeded") return "dot-positive";
  if (status === "failed") return "dot-negative";
  if (status === "unknown" || status === "in_progress") return "dot-warning";
  return "dot-muted";
}

function workflowDotClass(conclusion: string | null, status: string): string {
  if (status !== "completed") return "dot-accent";
  if (conclusion === "success") return "dot-positive";
  if (conclusion === "failure") return "dot-negative";
  return "dot-warning";
}

export function DashboardApp() {
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [section, setSection] = useState<Section>("overview");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const searchInputRef = useRef<HTMLInputElement>(null);

  const loadData = useCallback(async (isManual = false) => {
    if (isManual) setRefreshing(true);
    try {
      const next = await fetchDashboardData();
      setData(next);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void loadData(false);
  }, [loadData]);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (
        event.key === "/" &&
        document.activeElement?.tagName !== "INPUT" &&
        document.activeElement?.tagName !== "TEXTAREA"
      ) {
        event.preventDefault();
        searchInputRef.current?.focus();
      } else if (event.key === "Escape") {
        if (document.activeElement === searchInputRef.current) {
          setSearchQuery("");
          searchInputRef.current?.blur();
        }
        setMobileNavOpen(false);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const filteredPosts = useMemo(() => {
    if (!data) return [];
    const q = searchQuery.trim().toLowerCase();
    return data.posts.filter((post) => {
      if (statusFilter === "published" && post.status !== "submitted" && post.status !== "succeeded") {
        return false;
      }
      if (statusFilter === "failed" && post.status !== "failed") {
        return false;
      }
      if (statusFilter === "unresolved" && post.status !== "unknown" && post.status !== "in_progress") {
        return false;
      }
      if (!q) return true;
      return (
        post.topic.toLowerCase().includes(q) ||
        post.pillar.toLowerCase().includes(q) ||
        (post.externalId || "").toLowerCase().includes(q)
      );
    });
  }, [data, searchQuery, statusFilter]);

  const ledgerPosts = useMemo(
    () => filteredPosts.filter((p) => p.fingerprint !== null),
    [filteredPosts],
  );

  const selectedPost: PostRecord | null = useMemo(() => {
    if (!data) return null;
    if (selectedKey) {
      const match = data.posts.find((p) => p.key === selectedKey);
      if (match) return match;
    }
    return ledgerPosts[0] || data.posts[0] || null;
  }, [data, ledgerPosts, selectedKey]);

  const filteredWorkflows = useMemo(() => {
    if (!data) return [];
    const q = searchQuery.trim().toLowerCase();
    if (!q) return data.workflows;
    return data.workflows.filter(
      (wf) =>
        wf.name.toLowerCase().includes(q) ||
        wf.event.toLowerCase().includes(q) ||
        String(wf.runNumber).includes(q),
    );
  }, [data, searchQuery]);

  const sectionTitle: Record<Section, string> = {
    overview: "Overview",
    ledger: "Post ledger",
    topics: "Topic history",
    workflows: "Workflow runs",
  };

  const navItems: Array<{
    id: Section;
    label: string;
    icon: typeof LayoutGrid;
    count: number | null;
  }> = [
    { id: "overview", label: "Overview", icon: LayoutGrid, count: null },
    {
      id: "ledger",
      label: "Post ledger",
      icon: FileCheck2,
      count: data ? data.counts.published + data.counts.failed + data.counts.unresolved : 0,
    },
    {
      id: "topics",
      label: "Topic history",
      icon: BookOpen,
      count: data ? data.counts.totalTopics : 0,
    },
    {
      id: "workflows",
      label: "Workflow runs",
      icon: Activity,
      count: data ? data.workflows.length : 0,
    },
  ];

  const weeklyDelta = data
    ? data.counts.postsLast7Days - data.counts.postsPrior7Days
    : 0;
  const deltaLabel =
    weeklyDelta > 0
      ? `+${weeklyDelta} vs prior 7 days`
      : weeklyDelta < 0
        ? `${Math.abs(weeklyDelta)} fewer vs prior 7 days`
        : "Same pace as prior 7 days";

  const latestWf = data?.system.latestWorkflow || null;

  return (
    <div className="shell">
      {mobileNavOpen && (
        <div
          className="mobile-backdrop"
          onClick={() => setMobileNavOpen(false)}
          aria-hidden="true"
        />
      )}

      <aside
        className={`sidebar ${mobileNavOpen ? "sidebar-open" : ""}`}
        aria-label="Primary navigation"
      >
        <div className="sidebar-top">
          <div className="brand-row">
            <div className="brand-identity">
              <div className="brand-mark" aria-hidden="true">
                <svg width="14" height="14" viewBox="0 0 14 14" fill="none">
                  <rect
                    x="1.5"
                    y="1.5"
                    width="11"
                    height="11"
                    rx="2"
                    stroke="currentColor"
                    strokeWidth="1.5"
                  />
                  <line
                    x1="4.5"
                    y1="5"
                    x2="9.5"
                    y2="5"
                    stroke="currentColor"
                    strokeWidth="1.5"
                  />
                  <line
                    x1="4.5"
                    y1="8.5"
                    x2="7.5"
                    y2="8.5"
                    stroke="currentColor"
                    strokeWidth="1.5"
                  />
                </svg>
              </div>
              <div>
                <div className="brand-name">JayWorks</div>
                <div className="brand-meta mono">Page {data?.pageId || "967251419812491"}</div>
              </div>
            </div>

            {mobileNavOpen && (
              <button
                type="button"
                className="mobile-menu-btn"
                style={{ display: "inline-flex" }}
                onClick={() => setMobileNavOpen(false)}
                aria-label="Close navigation"
              >
                <X size={16} strokeWidth={1.5} />
              </button>
            )}
          </div>

          <label className="search-box" aria-label="Search posts">
            <span className="search-icon">
              <Search size={16} strokeWidth={1.5} />
            </span>
            <input
              ref={searchInputRef}
              type="search"
              className="search-input"
              placeholder="Search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
            <span className="keycap">/</span>
          </label>

          <div>
            <div className="nav-section">
              <div className="nav-label">Navigation</div>
              <nav className="nav-list">
                {navItems.map((item) => {
                  const Icon = item.icon;
                  const active = section === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      className={`nav-row ${active ? "nav-row-active" : ""}`}
                      onClick={() => {
                        setSection(item.id);
                        setMobileNavOpen(false);
                      }}
                    >
                      <span className="nav-row-left">
                        <span className="nav-icon-slot">
                          <Icon size={16} strokeWidth={1.5} />
                        </span>
                        <span>{item.label}</span>
                      </span>
                      {item.count !== null && (
                        <span className="nav-count">{item.count}</span>
                      )}
                    </button>
                  );
                })}
              </nav>
            </div>

            <div className="nav-section">
              <div className="nav-label">Channels</div>
              <div className="nav-list">
                <a
                  href="https://www.facebook.com/jayworks.in"
                  target="_blank"
                  rel="noreferrer"
                  className="nav-row"
                >
                  <span className="nav-row-left">
                    <span className="nav-icon-slot">
                      <ArrowUpRight size={16} strokeWidth={1.5} />
                    </span>
                    <span>JayWorks Page</span>
                  </span>
                </a>
                <a
                  href={`https://github.com/${INSTAGRAM_REPO}`}
                  target="_blank"
                  rel="noreferrer"
                  className="nav-row"
                >
                  <span className="nav-row-left">
                    <span className="nav-icon-slot">
                      <GitBranch size={16} strokeWidth={1.5} />
                    </span>
                    <span>Instagram source</span>
                  </span>
                </a>
                <a
                  href={`https://github.com/${OWNER_REPO}/actions`}
                  target="_blank"
                  rel="noreferrer"
                  className="nav-row"
                >
                  <span className="nav-row-left">
                    <span className="nav-icon-slot">
                      <CalendarClock size={16} strokeWidth={1.5} />
                    </span>
                    <span>GitHub Actions</span>
                  </span>
                </a>
              </div>
            </div>
          </div>
        </div>

        <div className="sidebar-footer">
          <div className="sidebar-footer-line">Meta Graph API v22.0</div>
          <div className="sidebar-footer-line mono">Daily 09:00 + 17:00 IST</div>
          <div className="sidebar-credit">Styled with unslop by @heydamir</div>
        </div>
      </aside>

      <div className="main-wrap">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="mobile-menu-btn"
              onClick={() => setMobileNavOpen(true)}
              aria-label="Open navigation"
            >
              <Menu size={16} strokeWidth={1.5} />
            </button>
            <h1 className="page-title">{sectionTitle[section]}</h1>
            {data && (
              <span className="sync-stamp mono">
                Synced {formatIstTimestamp(data.checkedAt)}
              </span>
            )}
          </div>

          <div className="topbar-actions">
            <button
              type="button"
              className="btn-secondary"
              onClick={() => void loadData(true)}
              disabled={refreshing}
            >
              <RefreshCw size={16} strokeWidth={1.5} />
              <span>{refreshing ? "Refreshing" : "Refresh"}</span>
            </button>
            <a
              href={`https://github.com/${OWNER_REPO}/actions/workflows/publish-facebook.yml`}
              target="_blank"
              rel="noreferrer"
              className="btn-primary"
            >
              <span>Run workflow</span>
              <ArrowUpRight size={16} strokeWidth={1.5} />
            </a>
          </div>
        </header>

        <main className="content-area desk-enter">
          {data?.system.workflowsNote && (
            <div className="banner-note" role="status">
              <span>{data.system.workflowsNote}</span>
              <a
                href={`https://github.com/${OWNER_REPO}/actions`}
                target="_blank"
                rel="noreferrer"
                className="text-link"
              >
                Open Actions
                <ArrowUpRight size={16} strokeWidth={1.5} />
              </a>
            </div>
          )}

          {loading && !data ? (
            <div className="panel">
              <span style={{ color: "var(--text-secondary)" }}>
                Loading JayWorks publishing ledger and history
              </span>
            </div>
          ) : (
            data && (
              <>
                {section === "overview" && (
                  <>
                    {/* Signature 7-day Broadcast Run Sheet */}
                    <section className="panel" aria-label="Weekly run sheet">
                      <div className="panel-header">
                        <div>
                          <h2 className="panel-title">Weekly run sheet</h2>
                          <span className="panel-subtitle">
                            Triggered daily at 09:00 and 17:00 IST (GitHub cron or cron-job.org)
                          </span>
                        </div>
                        <span className="mono" style={{ fontSize: 12, color: "var(--text-muted)" }}>
                          Sun / Tue / Thu mirror Instagram
                        </span>
                      </div>

                      <div className="runsheet-grid">
                        {data.weeklyRunSheet.map((slot) => (
                          <div
                            key={slot.weekdayIndex}
                            className={`runsheet-slot ${slot.isNextSlot ? "runsheet-slot-next" : ""}`}
                          >
                            <div className="runsheet-day-row">
                              <span className="runsheet-day">{slot.dayShort}</span>
                              <span className="runsheet-time mono">09:00 · 17:00</span>
                            </div>
                            <div className="runsheet-mode">
                              <span
                                className={`dot ${
                                  slot.isNextSlot
                                    ? "dot-accent"
                                    : slot.syncType === "instagram"
                                      ? "dot-positive"
                                      : "dot-muted"
                                }`}
                              />
                              <span>
                                {slot.syncType === "instagram" ? "Instagram sync" : "Auto topic"}
                              </span>
                            </div>
                            <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                              {slot.isNextSlot
                                ? "Next scheduled slot"
                                : slot.lastPost
                                  ? "Published this week"
                                  : "Standby"}
                            </div>
                          </div>
                        ))}
                      </div>
                    </section>

                    {/* 4 Compact Stat Cards (Numbers + Comparisons Only) */}
                    <section className="stats-grid" aria-label="Publishing metrics">
                      <div className="stat-card">
                        <span className="stat-label">Published posts</span>
                        <span className="stat-value">{data.counts.published}</span>
                        <span
                          className={`stat-note ${
                            weeklyDelta > 0
                              ? "stat-note-positive"
                              : weeklyDelta < 0
                                ? "stat-note-negative"
                                : ""
                          }`}
                        >
                          {deltaLabel}
                        </span>
                      </div>

                      <div className="stat-card">
                        <span className="stat-label">Topics archived</span>
                        <span className="stat-value">{data.counts.totalTopics}</span>
                        <span className="stat-note">
                          {data.counts.mirroredTopics} mirrored, {data.counts.autoTopics} auto
                        </span>
                      </div>

                      <div className="stat-card">
                        <span className="stat-label">Ledger health</span>
                        <span className="stat-value">
                          {data.counts.unresolved === 0 ? "Clear" : data.counts.unresolved}
                        </span>
                        <span
                          className={`stat-note ${
                            data.counts.failed > 0 ? "stat-note-negative" : "stat-note-positive"
                          }`}
                        >
                          {data.counts.unresolved} unresolved, {data.counts.failed} failed
                        </span>
                      </div>

                      <div className="stat-card">
                        <span className="stat-label">Last workflow</span>
                        <span className="stat-value">
                          {latestWf ? `#${latestWf.runNumber}` : "—"}
                        </span>
                        <span className="stat-note">
                          {latestWf
                            ? `${latestWf.conclusion || latestWf.status} · ${formatIstTimestamp(latestWf.createdAt)}`
                            : "Actions API unavailable"}
                        </span>
                      </div>
                    </section>

                    {/* Moment 2 (Cadence Chart) + Moment 1 (Poster Proof Card) */}
                    <div className="split-grid">
                      <CadenceChart days={data.cadence14Days} />
                      <PosterProofCard post={data.latestPublished} />
                    </div>

                    {/* Recent Ledger Table + Pillar Breakdown & Instagram Sync */}
                    <div className="split-grid">
                      <section className="panel" aria-label="Recent ledger entries">
                        <div className="panel-header">
                          <div>
                            <h2 className="panel-title">Recent ledger entries</h2>
                            <span className="panel-subtitle">
                              Select a row to inspect Graph API IDs and fingerprint
                            </span>
                          </div>
                          <button
                            type="button"
                            className="text-link"
                            onClick={() => setSection("ledger")}
                          >
                            View all
                          </button>
                        </div>

                        {ledgerPosts.length === 0 ? (
                          <div style={{ color: "var(--text-muted)", padding: "16px 0" }}>
                            No ledger entries match the current filter
                          </div>
                        ) : (
                          <>
                            <div className="table-wrap">
                              <table className="data-table">
                                <thead>
                                  <tr>
                                    <th>Topic</th>
                                    <th>Source</th>
                                    <th>Status</th>
                                    <th>Updated</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {ledgerPosts.slice(0, 6).map((post) => {
                                    const isSelected = selectedPost?.key === post.key;
                                    return (
                                      <tr
                                        key={post.key}
                                        className={`data-row data-row-interactive ${
                                          isSelected ? "data-row-selected" : ""
                                        }`}
                                        onClick={() => setSelectedKey(post.key)}
                                      >
                                        <td className="cell-primary">{post.topic}</td>
                                        <td>
                                          {post.mirroredFromInstagram ? "Instagram" : "Auto"}
                                        </td>
                                        <td>
                                          <span className="status-inline">
                                            <span className={`dot ${statusDotClass(post.status)}`} />
                                            {STATUS_LABELS[post.status]}
                                          </span>
                                        </td>
                                        <td className="mono">
                                          {formatIstTimestamp(post.updatedAt)}
                                        </td>
                                      </tr>
                                    );
                                  })}
                                </tbody>
                              </table>
                            </div>

                            {selectedPost && (
                              <div className="inspector-box" aria-label="Selected post details">
                                <div className="inspector-field">
                                  <span className="inspector-label">Facebook post ID</span>
                                  <span className="inspector-value mono">
                                    {selectedPost.externalId || "—"}
                                  </span>
                                </div>
                                <div className="inspector-field">
                                  <span className="inspector-label">Photo ID</span>
                                  <span className="inspector-value mono">
                                    {selectedPost.photoId || "—"}
                                  </span>
                                </div>
                                <div className="inspector-field">
                                  <span className="inspector-label">SHA-256 fingerprint</span>
                                  <span className="inspector-value mono">
                                    {selectedPost.fingerprint || "—"}
                                  </span>
                                </div>
                                <div className="inspector-field">
                                  <span className="inspector-label">Links</span>
                                  <div style={{ display: "flex", gap: 16, flexWrap: "wrap" }}>
                                    {selectedPost.permalink && (
                                      <a
                                        href={selectedPost.permalink}
                                        target="_blank"
                                        rel="noreferrer"
                                        className="text-link"
                                      >
                                        Post
                                        <ArrowUpRight size={16} strokeWidth={1.5} />
                                      </a>
                                    )}
                                    {selectedPost.runUrl && (
                                      <a
                                        href={selectedPost.runUrl}
                                        target="_blank"
                                        rel="noreferrer"
                                        className="text-link"
                                      >
                                        Workflow run
                                        <ArrowUpRight size={16} strokeWidth={1.5} />
                                      </a>
                                    )}
                                  </div>
                                </div>
                                {selectedPost.error && (
                                  <div
                                    className="inspector-field"
                                    style={{ gridColumn: "1 / -1" }}
                                  >
                                    <span className="inspector-label">Last error</span>
                                    <span
                                      className="inspector-value"
                                      style={{ color: "var(--negative)" }}
                                    >
                                      {selectedPost.error}
                                    </span>
                                  </div>
                                )}
                              </div>
                            )}
                          </>
                        )}
                      </section>

                      <div className="right-stack">
                        <section className="panel" aria-label="Content pillars">
                          <div className="panel-header">
                            <div>
                              <h2 className="panel-title">Content pillars</h2>
                              <span className="panel-subtitle">
                                Share across {data.counts.totalTopics} recorded topics
                              </span>
                            </div>
                          </div>

                          <div className="pillar-list">
                            {data.pillarBreakdown.map((item, idx) => (
                              <div key={item.pillar} className="pillar-item">
                                <div className="pillar-top">
                                  <span style={{ color: "var(--text-primary)" }}>
                                    {item.pillar}
                                  </span>
                                  <span className="mono" style={{ color: "var(--text-muted)" }}>
                                    {item.count} ({item.percent}%)
                                  </span>
                                </div>
                                <div className="pillar-track">
                                  <div
                                    className={`pillar-fill ${idx === 0 ? "" : "pillar-fill-muted"}`}
                                    style={{ width: `${Math.max(6, item.percent)}%` }}
                                  />
                                </div>
                              </div>
                            ))}
                          </div>
                        </section>

                        <section className="panel" aria-label="Instagram source sync">
                          <div className="panel-header" style={{ marginBottom: 12 }}>
                            <div>
                              <h2 className="panel-title">Instagram source sync</h2>
                              <span className="panel-subtitle mono">
                                {data.instagramSync.sourceRepo}
                              </span>
                            </div>
                          </div>

                          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                            <div style={{ fontSize: 13, color: "var(--text-primary)", fontWeight: 500 }}>
                              {data.instagramSync.latestTopic || "Unable to read Instagram history"}
                            </div>
                            <div
                              style={{
                                display: "flex",
                                alignItems: "center",
                                justifyContent: "space-between",
                                fontSize: 12,
                                color: "var(--text-muted)",
                              }}
                            >
                              <span className="status-inline">
                                <span
                                  className={`dot ${
                                    data.instagramSync.alreadyMirrored ? "dot-positive" : "dot-accent"
                                  }`}
                                />
                                {data.instagramSync.alreadyMirrored
                                  ? "Already mirrored on Facebook"
                                  : "Queued for next sync slot"}
                              </span>
                              <span className="mono">
                                {formatIstTimestamp(data.instagramSync.latestGeneratedAt)}
                              </span>
                            </div>
                          </div>
                        </section>
                      </div>
                    </div>
                  </>
                )}

                {section === "ledger" && (
                  <section className="panel" aria-label="Post ledger">
                    <div className="panel-header">
                      <div>
                        <h2 className="panel-title">Post ledger</h2>
                        <span className="panel-subtitle">
                          Idempotent Meta Graph API write checkpoints
                        </span>
                      </div>
                      <div className="filter-bar">
                        {(
                          [
                            ["all", "All"],
                            ["published", "Published"],
                            ["failed", "Failed"],
                            ["unresolved", "Needs check"],
                          ] as const
                        ).map(([id, label]) => (
                          <button
                            key={id}
                            type="button"
                            className={`filter-btn ${statusFilter === id ? "filter-btn-active" : ""}`}
                            onClick={() => setStatusFilter(id)}
                          >
                            {label}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="table-wrap">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Topic</th>
                            <th>Pillar</th>
                            <th>Status</th>
                            <th>Attempts</th>
                            <th>Post ID</th>
                            <th>Updated</th>
                            <th>Link</th>
                          </tr>
                        </thead>
                        <tbody>
                          {ledgerPosts.map((post) => (
                            <tr key={post.key} className="data-row">
                              <td className="cell-primary">{post.topic}</td>
                              <td>{formatPillarName(post.pillar)}</td>
                              <td>
                                <span className="status-inline">
                                  <span className={`dot ${statusDotClass(post.status)}`} />
                                  {STATUS_LABELS[post.status]}
                                </span>
                              </td>
                              <td className="mono">{post.attempts}</td>
                              <td className="mono">{post.externalId || "—"}</td>
                              <td className="mono">{formatIstTimestamp(post.updatedAt)}</td>
                              <td>
                                {post.permalink ? (
                                  <a
                                    href={post.permalink}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="text-link"
                                  >
                                    Facebook
                                    <ArrowUpRight size={16} strokeWidth={1.5} />
                                  </a>
                                ) : (
                                  "—"
                                )}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </section>
                )}

                {section === "topics" && (
                  <section className="panel" aria-label="Topic history">
                    <div className="panel-header">
                      <div>
                        <h2 className="panel-title">Topic history</h2>
                        <span className="panel-subtitle">
                          All generated and mirrored topics deduplicated against duplicates
                        </span>
                      </div>
                      <span className="mono" style={{ fontSize: 12, color: "var(--text-muted)" }}>
                        {filteredPosts.length} topics
                      </span>
                    </div>

                    <div className="table-wrap">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Topic</th>
                            <th>Pillar</th>
                            <th>Source</th>
                            <th>Theme</th>
                            <th>Status</th>
                            <th>Generated</th>
                          </tr>
                        </thead>
                        <tbody>
                          {filteredPosts.map((post) => (
                            <tr key={post.key} className="data-row">
                              <td className="cell-primary">{post.topic}</td>
                              <td>{formatPillarName(post.pillar)}</td>
                              <td>{post.mirroredFromInstagram ? "Instagram" : "Auto"}</td>
                              <td className="mono">{post.theme || "—"}</td>
                              <td>
                                <span className="status-inline">
                                  <span className={`dot ${statusDotClass(post.status)}`} />
                                  {STATUS_LABELS[post.status]}
                                </span>
                              </td>
                              <td className="mono">{formatIstTimestamp(post.generatedAt)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </section>
                )}

                {section === "workflows" && (
                  <section className="panel" aria-label="Workflow runs">
                    <div className="panel-header">
                      <div>
                        <h2 className="panel-title">Workflow runs</h2>
                        <span className="panel-subtitle">
                          Recent GitHub Actions executions for {data.repository}
                        </span>
                      </div>
                      <span className="mono" style={{ fontSize: 12, color: "var(--text-muted)" }}>
                        {filteredWorkflows.length} runs
                      </span>
                    </div>

                    <div className="table-wrap">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Run</th>
                            <th>Workflow</th>
                            <th>Trigger</th>
                            <th>Result</th>
                            <th>Created</th>
                            <th>Logs</th>
                          </tr>
                        </thead>
                        <tbody>
                          {filteredWorkflows.map((wf) => (
                            <tr key={wf.id} className="data-row">
                              <td className="mono cell-primary">#{wf.runNumber}</td>
                              <td className="cell-primary">{wf.name}</td>
                              <td className="mono">{wf.event}</td>
                              <td>
                                <span className="status-inline">
                                  <span
                                    className={`dot ${workflowDotClass(wf.conclusion, wf.status)}`}
                                  />
                                  {wf.conclusion || wf.status}
                                </span>
                              </td>
                              <td className="mono">{formatIstTimestamp(wf.createdAt)}</td>
                              <td>
                                <a
                                  href={wf.url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="text-link"
                                >
                                  Inspect
                                  <ArrowUpRight size={16} strokeWidth={1.5} />
                                </a>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </section>
                )}
              </>
            )
          )}
        </main>
      </div>
    </div>
  );
}
