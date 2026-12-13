export type PostStatus =
  | "submitted"
  | "succeeded"
  | "failed"
  | "unknown"
  | "in_progress"
  | "pending"
  | "history_only";

export type PostRecord = {
  key: string;
  fingerprint: string | null;
  topic: string;
  pillar: string;
  theme: string | null;
  mirroredFromInstagram: boolean;
  status: PostStatus;
  attempts: number;
  generatedAt: string;
  updatedAt: string;
  externalId: string | null;
  photoId: string | null;
  permalink: string | null;
  runUrl: string | null;
  error: string | null;
  sourceUrls: string[];
};

export type CadenceDay = {
  isoDate: string;
  label: string;
  mirroredCount: number;
  autoCount: number;
  publishedCount: number;
  topTopic: string | null;
};

export type PillarShare = {
  pillar: string;
  count: number;
  percent: number;
};

export type RunSheetSlot = {
  weekdayIndex: number; // 0 = Sun .. 6 = Sat
  dayShort: string;
  dayFull: string;
  timeIst: string;
  syncType: "instagram" | "auto";
  isNextSlot: boolean;
  lastPost: PostRecord | null;
};

export type WorkflowRunItem = {
  id: number;
  name: string;
  event: string;
  status: string;
  conclusion: string | null;
  url: string;
  branch: string;
  runNumber: number;
  createdAt: string;
  updatedAt: string;
};

export type DashboardData = {
  checkedAt: string;
  repository: string;
  pageId: string;
  pageName: string;
  ledgerUpdatedAt: string | null;
  counts: {
    published: number;
    failed: number;
    unresolved: number;
    totalTopics: number;
    mirroredTopics: number;
    autoTopics: number;
    postsLast7Days: number;
    postsPrior7Days: number;
  };
  posts: PostRecord[];
  latestPublished: PostRecord | null;
  cadence14Days: CadenceDay[];
  pillarBreakdown: PillarShare[];
  weeklyRunSheet: RunSheetSlot[];
  instagramSync: {
    sourceRepo: string;
    latestTopic: string | null;
    latestPillar: string | null;
    latestGeneratedAt: string | null;
    alreadyMirrored: boolean;
  };
  workflows: WorkflowRunItem[];
  system: {
    github: "ok" | "rate_limited" | "degraded";
    workflowsNote?: string;
    latestWorkflow: WorkflowRunItem | null;
  };
};

type RawLedgerEntry = {
  content_fingerprint?: string;
  source_topic?: string;
  generated_at?: string;
  platforms?: {
    facebook?: {
      status?: string;
      attempts?: number;
      claimed_at?: string;
      updated_at?: string;
      run_url?: string;
      external_id?: string;
      photo_id?: string;
      permalink?: string;
      error?: string;
    };
  };
};

type RawLedgerDoc = {
  updated_at?: string;
  items?: Record<string, RawLedgerEntry>;
};

type RawHistoryEntry = {
  generated_at?: string;
  topic_title?: string;
  title?: string;
  content_pillar?: string;
  pillar?: string;
  theme?: string;
  mirrored_from_instagram?: boolean;
  source_urls?: string[];
};

type GitHubWorkflowRun = {
  id: number;
  name: string;
  event: string;
  status: string;
  conclusion: string | null;
  html_url: string;
  head_branch: string;
  run_number: number;
  created_at: string;
  updated_at: string;
};

export const OWNER_REPO =
  process.env.NEXT_PUBLIC_GITHUB_REPOSITORY ||
  "jayarajt150-creator/facebook-automation-cloud";
export const INSTAGRAM_REPO =
  process.env.NEXT_PUBLIC_INSTAGRAM_REPOSITORY ||
  "jayarajt150-creator/social-media-automation-cloud";
const BRANCH = process.env.NEXT_PUBLIC_GITHUB_BRANCH || "main";
const FB_PAGE_ID = process.env.NEXT_PUBLIC_FB_PAGE_ID || "967251419812491";
const FB_PAGE_NAME = process.env.NEXT_PUBLIC_FB_PAGE_NAME || "JayWorks";

const FB_RAW_BASE = `https://raw.githubusercontent.com/${OWNER_REPO}/${BRANCH}`;
const IG_RAW_BASE = `https://raw.githubusercontent.com/${INSTAGRAM_REPO}/${BRANCH}`;
const API_BASE = `https://api.github.com/repos/${OWNER_REPO}`;

const IST_OFFSET_MS = (5 * 60 + 30) * 60 * 1000;
const DAY_MS = 24 * 60 * 60 * 1000;
const SHORT_DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const FULL_DAYS = [
  "Sunday",
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
];
const SHORT_MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

function normalizeTitle(value: string): string {
  return value
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
}

function normalizeHistory(raw: unknown): RawHistoryEntry[] {
  if (Array.isArray(raw)) {
    return raw.filter((item): item is RawHistoryEntry => Boolean(item && typeof item === "object"));
  }
  if (
    raw &&
    typeof raw === "object" &&
    Array.isArray((raw as { topics?: unknown }).topics)
  ) {
    return (raw as { topics: unknown[] }).topics.filter(
      (item): item is RawHistoryEntry => Boolean(item && typeof item === "object"),
    );
  }
  return [];
}

function toIstDate(tsMs: number): Date {
  return new Date(tsMs + IST_OFFSET_MS);
}

function istDateKey(tsMs: number): string {
  const d = toIstDate(tsMs);
  const y = d.getUTCFullYear();
  const m = String(d.getUTCMonth() + 1).padStart(2, "0");
  const day = String(d.getUTCDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function istDayLabel(tsMs: number): string {
  const d = toIstDate(tsMs);
  return `${SHORT_MONTHS[d.getUTCMonth()]} ${d.getUTCDate()}`;
}

export function formatIstTimestamp(iso: string | null | undefined): string {
  if (!iso) return "—";
  const ms = Date.parse(iso);
  if (Number.isNaN(ms)) return "—";
  const d = toIstDate(ms);
  const month = SHORT_MONTHS[d.getUTCMonth()];
  const day = d.getUTCDate();
  const hh = String(d.getUTCHours()).padStart(2, "0");
  const mm = String(d.getUTCMinutes()).padStart(2, "0");
  return `${month} ${day}, ${hh}:${mm} IST`;
}

function normalizeStatus(raw: string | undefined): PostStatus {
  const val = (raw || "").toLowerCase();
  if (
    val === "submitted" ||
    val === "succeeded" ||
    val === "failed" ||
    val === "unknown" ||
    val === "in_progress" ||
    val === "pending"
  ) {
    return val;
  }
  return "history_only";
}

function cleanError(err: string | undefined | null): string | null {
  if (!err) return null;
  return err.replace(/\s+/g, " ").trim().slice(0, 260) || null;
}

async function fetchJsonSafe<T>(url: string): Promise<T | null> {
  try {
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch {
    return null;
  }
}

export async function fetchDashboardData(): Promise<DashboardData> {
  const checkedAt = new Date().toISOString();

  const [ledgerDoc, fbHistoryRaw, igHistoryRaw] = await Promise.all([
    fetchJsonSafe<RawLedgerDoc>(`${FB_RAW_BASE}/data/publishing/publishing_ledger.json`),
    fetchJsonSafe<unknown>(`${FB_RAW_BASE}/data/publishing/content_history.json`),
    fetchJsonSafe<unknown>(`${IG_RAW_BASE}/data/publishing/content_history.json`),
  ]);

  let githubStatus: "ok" | "rate_limited" | "degraded" = "ok";
  let workflowsNote: string | undefined;
  let rawRuns: GitHubWorkflowRun[] = [];

  try {
    const runRes = await fetch(`${API_BASE}/actions/runs?per_page=20`, {
      cache: "no-store",
      headers: { Accept: "application/vnd.github+json" },
    });
    if (runRes.status === 403 || runRes.status === 429) {
      githubStatus = "rate_limited";
      workflowsNote =
        "GitHub Actions API rate limit reached for this IP; ledger and topic history remain live";
    } else if (!runRes.ok) {
      githubStatus = "degraded";
      workflowsNote = `GitHub Actions returned HTTP ${runRes.status}; ledger and topic history remain live`;
    } else {
      const json = (await runRes.json()) as { workflow_runs?: GitHubWorkflowRun[] };
      rawRuns = json.workflow_runs || [];
    }
  } catch {
    githubStatus = "degraded";
    workflowsNote =
      "GitHub Actions API could not be reached; ledger and topic history remain live";
  }

  const fbHistory = normalizeHistory(fbHistoryRaw);
  const igHistory = normalizeHistory(igHistoryRaw);

  const historyByTopic = new Map<string, RawHistoryEntry>();
  for (const h of fbHistory) {
    const title = (h.topic_title || h.title || "").trim();
    if (title) {
      historyByTopic.set(normalizeTitle(title), h);
    }
  }

  const postsMap = new Map<string, PostRecord>();

  for (const [fp, item] of Object.entries(ledgerDoc?.items || {})) {
    const topic = (item.source_topic || "Untitled post").trim();
    const norm = normalizeTitle(topic);
    const hist = historyByTopic.get(norm);
    const fb = item.platforms?.facebook;
    const status = normalizeStatus(fb?.status);
    const generatedAt = item.generated_at || hist?.generated_at || "";
    const updatedAt = fb?.updated_at || fb?.claimed_at || generatedAt;

    postsMap.set(norm || fp, {
      key: fp,
      fingerprint: item.content_fingerprint || fp,
      topic,
      pillar: (hist?.content_pillar || hist?.pillar || "General").trim(),
      theme: hist?.theme || null,
      mirroredFromInstagram: Boolean(hist?.mirrored_from_instagram),
      status,
      attempts: Number(fb?.attempts || 0),
      generatedAt,
      updatedAt,
      externalId: fb?.external_id || null,
      photoId: fb?.photo_id || null,
      permalink: fb?.permalink || null,
      runUrl: fb?.run_url || null,
      error: cleanError(fb?.error),
      sourceUrls: Array.isArray(hist?.source_urls) ? hist.source_urls : [],
    });
  }

  for (const hist of fbHistory) {
    const topic = (hist.topic_title || hist.title || "").trim();
    if (!topic) continue;
    const norm = normalizeTitle(topic);
    if (postsMap.has(norm)) continue;
    const generatedAt = hist.generated_at || "";
    postsMap.set(norm, {
      key: `hist:${norm}:${generatedAt}`,
      fingerprint: null,
      topic,
      pillar: (hist.content_pillar || hist.pillar || "General").trim(),
      theme: hist.theme || null,
      mirroredFromInstagram: Boolean(hist.mirrored_from_instagram),
      status: "history_only",
      attempts: 0,
      generatedAt,
      updatedAt: generatedAt,
      externalId: null,
      photoId: null,
      permalink: null,
      runUrl: null,
      error: null,
      sourceUrls: Array.isArray(hist.source_urls) ? hist.source_urls : [],
    });
  }

  const posts = [...postsMap.values()].sort(
    (a, b) => Date.parse(b.updatedAt || b.generatedAt || "") - Date.parse(a.updatedAt || a.generatedAt || ""),
  );

  const publishedStatuses = new Set<PostStatus>(["submitted", "succeeded"]);
  const unresolvedStatuses = new Set<PostStatus>(["in_progress", "unknown"]);

  const published = posts.filter((p) => publishedStatuses.has(p.status)).length;
  const failed = posts.filter((p) => p.status === "failed").length;
  const unresolved = posts.filter((p) => unresolvedStatuses.has(p.status)).length;
  const mirroredTopics = posts.filter((p) => p.mirroredFromInstagram).length;
  const autoTopics = posts.length - mirroredTopics;

  const nowMs = Date.now();
  const sevenDaysAgo = nowMs - 7 * DAY_MS;
  const fourteenDaysAgo = nowMs - 14 * DAY_MS;

  const postsLast7Days = posts.filter((p) => {
    if (!publishedStatuses.has(p.status)) return false;
    const ms = Date.parse(p.updatedAt || p.generatedAt || "");
    return !Number.isNaN(ms) && ms >= sevenDaysAgo;
  }).length;

  const postsPrior7Days = posts.filter((p) => {
    if (!publishedStatuses.has(p.status)) return false;
    const ms = Date.parse(p.updatedAt || p.generatedAt || "");
    return !Number.isNaN(ms) && ms >= fourteenDaysAgo && ms < sevenDaysAgo;
  }).length;

  const latestPublished =
    posts.find((p) => publishedStatuses.has(p.status)) || posts[0] || null;

  // 14-day cadence buckets (IST)
  const dayBuckets = new Map<string, CadenceDay>();
  const orderedKeys: string[] = [];
  for (let offset = 13; offset >= 0; offset -= 1) {
    const ts = nowMs - offset * DAY_MS;
    const key = istDateKey(ts);
    orderedKeys.push(key);
    dayBuckets.set(key, {
      isoDate: key,
      label: istDayLabel(ts),
      mirroredCount: 0,
      autoCount: 0,
      publishedCount: 0,
      topTopic: null,
    });
  }

  for (const post of posts) {
    const ms = Date.parse(post.generatedAt || post.updatedAt || "");
    if (Number.isNaN(ms)) continue;
    const key = istDateKey(ms);
    const bucket = dayBuckets.get(key);
    if (!bucket) continue;
    if (post.mirroredFromInstagram) {
      bucket.mirroredCount += 1;
    } else {
      bucket.autoCount += 1;
    }
    if (publishedStatuses.has(post.status)) {
      bucket.publishedCount += 1;
    }
    if (!bucket.topTopic) {
      bucket.topTopic = post.topic;
    }
  }
  const cadence14Days = orderedKeys.map((k) => dayBuckets.get(k)!);

  // Pillar breakdown
  const pillarCounts = new Map<string, number>();
  for (const post of posts) {
    const label = formatPillarName(post.pillar);
    pillarCounts.set(label, (pillarCounts.get(label) || 0) + 1);
  }
  const totalForPillars = Math.max(1, posts.length);
  const pillarBreakdown: PillarShare[] = [...pillarCounts.entries()]
    .map(([pillar, count]) => ({
      pillar,
      count,
      percent: Math.round((count / totalForPillars) * 100),
    }))
    .sort((a, b) => b.count - a.count)
    .slice(0, 6);

  // 7-day weekly broadcast run sheet (Sun..Sat at 09:00 + 17:00 IST)
  const nowIst = toIstDate(nowMs);
  const currentIstDay = nowIst.getUTCDay();
  const currentMinutes = nowIst.getUTCHours() * 60 + nowIst.getUTCMinutes();
  const nextWeekdayIndex =
    currentMinutes < 9 * 60 ? currentIstDay : (currentIstDay + 1) % 7;

  const latestByWeekday = new Map<number, PostRecord>();
  for (const post of posts) {
    if (!publishedStatuses.has(post.status)) continue;
    const ms = Date.parse(post.updatedAt || post.generatedAt || "");
    if (Number.isNaN(ms) || ms < sevenDaysAgo) continue;
    const dayIdx = toIstDate(ms).getUTCDay();
    if (!latestByWeekday.has(dayIdx)) {
      latestByWeekday.set(dayIdx, post);
    }
  }

  const syncDays = new Set([0, 2, 4]); // Sun, Tue, Thu
  const weeklyRunSheet: RunSheetSlot[] = SHORT_DAYS.map((dayShort, idx) => ({
    weekdayIndex: idx,
    dayShort,
    dayFull: FULL_DAYS[idx],
    timeIst: "09:00 + 17:00 IST",
    syncType: syncDays.has(idx) ? "instagram" : "auto",
    isNextSlot: idx === nextWeekdayIndex,
    lastPost: latestByWeekday.get(idx) || null,
  }));

  // Latest Instagram topic status
  const latestIg = igHistory.length > 0 ? igHistory[igHistory.length - 1] : null;
  const igTopic = latestIg ? (latestIg.topic_title || latestIg.title || "").trim() : null;
  const alreadyMirrored = igTopic
    ? posts.some((p) => normalizeTitle(p.topic) === normalizeTitle(igTopic))
    : false;

  const workflows: WorkflowRunItem[] = rawRuns.map((run) => ({
    id: run.id,
    name: run.name,
    event: run.event,
    status: run.status,
    conclusion: run.conclusion,
    url: run.html_url,
    branch: run.head_branch,
    runNumber: run.run_number,
    createdAt: run.created_at,
    updatedAt: run.updated_at,
  }));

  return {
    checkedAt,
    repository: OWNER_REPO,
    pageId: FB_PAGE_ID,
    pageName: FB_PAGE_NAME,
    ledgerUpdatedAt: ledgerDoc?.updated_at || null,
    counts: {
      published,
      failed,
      unresolved,
      totalTopics: posts.length,
      mirroredTopics,
      autoTopics,
      postsLast7Days,
      postsPrior7Days,
    },
    posts,
    latestPublished,
    cadence14Days,
    pillarBreakdown,
    weeklyRunSheet,
    instagramSync: {
      sourceRepo: INSTAGRAM_REPO,
      latestTopic: igTopic,
      latestPillar: latestIg
        ? formatPillarName(latestIg.content_pillar || latestIg.pillar || "General")
        : null,
      latestGeneratedAt: latestIg?.generated_at || null,
      alreadyMirrored,
    },
    workflows,
    system: {
      github: githubStatus,
      workflowsNote,
      latestWorkflow: workflows[0] || null,
    },
  };
}

export function formatPillarName(raw: string): string {
  const clean = (raw || "General").split(":")[0].trim();
  if (!clean) return "General";
  const lower = clean.toLowerCase();
  if (lower.startsWith("ai ")) {
    return "AI " + lower.slice(3).replace(/\b\w/g, (c) => c.toUpperCase());
  }
  return lower.charAt(0).toUpperCase() + lower.slice(1);
}
