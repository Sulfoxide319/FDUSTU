import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  AlertCircle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  Clipboard,
  FileText,
  FolderOpen,
  Loader2,
  Play,
  RefreshCw,
  Search,
  Settings,
  Sparkles,
  TerminalSquare
} from "lucide-react";
import "./styles.css";

type Health = {
  ok: boolean;
  python: string;
  platform: string;
  deepseek_key_present: boolean;
  default_model: string;
};

type Lesson = {
  lesson_no: string;
  sub_id: string;
  title: string;
  transcript_path: string;
  modified_at: number;
};

type Courseware = {
  path: string;
  name: string;
  suffix: string;
  size: number;
  modified_at: number;
};

type ChunkPreview = {
  transcript_chunk_count: number;
  courseware_chunk_count: number;
  estimated_prompt_chars: number;
  transcript_chunks: Chunk[];
  courseware_chunks: Chunk[];
  has_extra_key_prompt: boolean;
};

type Chunk = {
  chunk_id: string;
  source: string;
  kind: string;
  text: string;
  char_count: number;
  start_time?: string;
  end_time?: string;
};

type StudyRunResult = {
  prompt_preview: string;
  meta: Record<string, unknown>;
  output_path: string;
  meta_path: string;
  stats: Record<string, unknown>;
};

type StudyRunStatus = {
  run_id: string;
  status: "queued" | "running" | "succeeded" | "failed";
  logs: string[];
  result?: StudyRunResult | null;
  error?: string | null;
};

type NoteItem = {
  note_id: string;
  title: string;
  path: string;
  meta_path?: string | null;
  modified_at: number;
  size: number;
};

type NoteDetail = {
  note_id: string;
  title: string;
  path: string;
  markdown: string;
  meta?: Record<string, unknown> | null;
};

type StudyPayload = {
  transcript_path: string;
  courseware_paths: string[];
  focus: string;
  key_prompt: string;
  model: string;
  chunk_chars: number;
  overlap_chars: number;
  min_chunk_chars: number;
  max_pdf_pages: number | null;
};

const DEFAULT_FOCUS = "期末复习、理解概念、整理考试重点";
const DEFAULT_KEYNESS = [
  "老师明确说重点、重要、考试、会考的内容",
  "课件中的定义、公式、模型假设和图表结论",
  "课堂反复出现、被追问、容易混淆的概念边界",
  "习题、作业、往年考试风格和答题方式线索"
];

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {})
    }
  });
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      detail = body.detail ?? detail;
    } catch {
      detail = await response.text();
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

function formatBytes(size: number): string {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
}

function formatDate(value: number): string {
  return new Date(value * 1000).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit"
  });
}

function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [lessons, setLessons] = useState<Lesson[]>([]);
  const [courseware, setCourseware] = useState<Courseware[]>([]);
  const [notes, setNotes] = useState<NoteItem[]>([]);
  const [selectedLessonPath, setSelectedLessonPath] = useState("");
  const [selectedCourseware, setSelectedCourseware] = useState<string[]>([]);
  const [query, setQuery] = useState("");
  const [focus, setFocus] = useState(DEFAULT_FOCUS);
  const [keyPrompt, setKeyPrompt] = useState("");
  const [model, setModel] = useState("deepseek-v4-pro");
  const [chunkChars, setChunkChars] = useState(6000);
  const [overlapChars, setOverlapChars] = useState(700);
  const [minChunkChars, setMinChunkChars] = useState(1200);
  const [maxPdfPages, setMaxPdfPages] = useState<number | "">("");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [preview, setPreview] = useState<ChunkPreview | null>(null);
  const [dryRun, setDryRun] = useState<StudyRunResult | null>(null);
  const [runStatus, setRunStatus] = useState<StudyRunStatus | null>(null);
  const [selectedNote, setSelectedNote] = useState<NoteDetail | null>(null);
  const [activeView, setActiveView] = useState<"prompt" | "note" | "meta" | "chunks">("prompt");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [statusText, setStatusText] = useState("正在载入工作区");

  const selectedLesson = lessons.find((lesson) => lesson.transcript_path === selectedLessonPath) ?? null;

  const filteredLessons = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return lessons;
    return lessons.filter((lesson) =>
      [lesson.lesson_no, lesson.sub_id, lesson.title, lesson.transcript_path].some((value) =>
        value.toLowerCase().includes(needle)
      )
    );
  }, [lessons, query]);

  const payload: StudyPayload | null = useMemo(() => {
    if (!selectedLessonPath) return null;
    return {
      transcript_path: selectedLessonPath,
      courseware_paths: selectedCourseware,
      focus,
      key_prompt: keyPrompt,
      model,
      chunk_chars: chunkChars,
      overlap_chars: overlapChars,
      min_chunk_chars: minChunkChars,
      max_pdf_pages: maxPdfPages === "" ? null : maxPdfPages
    };
  }, [selectedLessonPath, selectedCourseware, focus, keyPrompt, model, chunkChars, overlapChars, minChunkChars, maxPdfPages]);

  useEffect(() => {
    void refreshAll();
  }, []);

  useEffect(() => {
    if (!lessons.length || selectedLessonPath) return;
    setSelectedLessonPath(lessons[0].transcript_path);
  }, [lessons, selectedLessonPath]);

  useEffect(() => {
    if (!runStatus || !["queued", "running"].includes(runStatus.status)) return;
    const timer = window.setInterval(async () => {
      try {
        const next = await api<StudyRunStatus>(`/api/study-runs/${runStatus.run_id}`);
        setRunStatus(next);
        if (next.status === "succeeded" && next.result) {
          setDryRun(next.result);
          setActiveView("note");
          await refreshNotes();
          setStatusText(`生成完成：${next.result.output_path}`);
        }
        if (next.status === "failed") {
          setError(next.error ?? "生成失败");
          setStatusText("生成失败");
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      }
    }, 1500);
    return () => window.clearInterval(timer);
  }, [runStatus]);

  async function refreshAll() {
    setError("");
    try {
      const [healthData, lessonsData, coursewareData, notesData] = await Promise.all([
        api<Health>("/api/health"),
        api<Lesson[]>("/api/lessons"),
        api<Courseware[]>("/api/files/courseware"),
        api<NoteItem[]>("/api/notes")
      ]);
      setHealth(healthData);
      setModel(healthData.default_model || "deepseek-v4-pro");
      setLessons(lessonsData);
      setCourseware(coursewareData);
      setNotes(notesData);
      setStatusText(`已载入 ${lessonsData.length} 节课，${coursewareData.length} 个课件文件`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setStatusText("载入失败");
    }
  }

  async function refreshNotes() {
    const notesData = await api<NoteItem[]>("/api/notes");
    setNotes(notesData);
  }

  async function previewChunks() {
    if (!payload) return;
    setBusy(true);
    setError("");
    try {
      const data = await api<ChunkPreview>("/api/chunks/preview", {
        method: "POST",
        body: JSON.stringify(payload)
      });
      setPreview(data);
      setActiveView("chunks");
      setStatusText(`分块预览完成：ASR ${data.transcript_chunk_count} 块，课件 ${data.courseware_chunk_count} 块`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function runDryRun() {
    if (!payload) return;
    setBusy(true);
    setError("");
    try {
      const data = await api<StudyRunResult>("/api/study-runs/dry-run", {
        method: "POST",
        body: JSON.stringify(payload)
      });
      setDryRun(data);
      setPreview({
        transcript_chunk_count: Number(data.stats.transcript_chunk_count ?? 0),
        courseware_chunk_count: Number(data.stats.courseware_chunk_count ?? 0),
        estimated_prompt_chars: Number(data.stats.estimated_prompt_chars ?? 0),
        transcript_chunks: (data.stats.transcript_preview as Chunk[]) ?? [],
        courseware_chunks: (data.stats.courseware_preview as Chunk[]) ?? [],
        has_extra_key_prompt: Boolean(data.stats.has_extra_key_prompt)
      });
      setActiveView("prompt");
      setStatusText(`Dry run 完成：${data.output_path}`);
      await refreshNotes();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function startGeneration() {
    if (!payload) return;
    setBusy(true);
    setError("");
    try {
      const data = await api<{ run_id: string }>("/api/study-runs", {
        method: "POST",
        body: JSON.stringify(payload)
      });
      const status = await api<StudyRunStatus>(`/api/study-runs/${data.run_id}`);
      setRunStatus(status);
      setStatusText(`生成任务已启动：${data.run_id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function openNote(note: NoteItem) {
    setError("");
    try {
      const detail = await api<NoteDetail>(`/api/notes/${note.note_id}`);
      setSelectedNote(detail);
      setActiveView("note");
      setStatusText(`已打开笔记：${detail.path}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  async function copyCurrent() {
    const text =
      activeView === "note"
        ? selectedNote?.markdown ?? ""
        : activeView === "meta"
          ? JSON.stringify(selectedNote?.meta ?? dryRun?.meta ?? {}, null, 2)
          : dryRun?.prompt_preview ?? "";
    if (!text) return;
    await navigator.clipboard.writeText(text);
    setStatusText("已复制当前内容");
  }

  function toggleCourseware(path: string) {
    setSelectedCourseware((current) =>
      current.includes(path) ? current.filter((item) => item !== path) : [...current, path]
    );
  }

  const canGenerate = Boolean(health?.deepseek_key_present && payload && selectedCourseware.length);
  const canDryRun = Boolean(payload && selectedCourseware.length);
  const latestMarkdown = selectedNote?.markdown ?? (dryRun?.output_path ? "生成完成后可从历史记录打开完整笔记。" : "");
  const latestMeta = selectedNote?.meta ?? dryRun?.meta ?? null;

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <BookOpen size={22} />
          <div>
            <strong>课程学习助手</strong>
            <span>本地 Web 工作台</span>
          </div>
        </div>
        <div className="topbar-controls">
          <span className={health?.deepseek_key_present ? "status-pill ok" : "status-pill warn"}>
            {health?.deepseek_key_present ? <CheckCircle2 size={15} /> : <AlertCircle size={15} />}
            {health?.deepseek_key_present ? "DeepSeek 已配置" : "缺少 API Key"}
          </span>
          <label className="model-control">
            <span>模型</span>
            <select value={model} onChange={(event) => setModel(event.target.value)}>
              <option value="deepseek-v4-pro">deepseek-v4-pro</option>
              <option value="deepseek-v4-flash">deepseek-v4-flash</option>
              <option value="deepseek-chat">deepseek-chat</option>
            </select>
          </label>
          <button className="icon-button" title="刷新" onClick={() => void refreshAll()}>
            <RefreshCw size={17} />
          </button>
          <button className="icon-button" title="设置" onClick={() => setSettingsOpen((value) => !value)}>
            <Settings size={17} />
          </button>
        </div>
      </header>

      <main className="workspace">
        <aside className="sidebar">
          <div className="panel-header">
            <span>课时</span>
            <small>{filteredLessons.length}/{lessons.length}</small>
          </div>
          <label className="search-box">
            <Search size={15} />
            <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜索 lesson/sub_id/title" />
          </label>
          <div className="lesson-list">
            {filteredLessons.map((lesson) => (
              <button
                className={lesson.transcript_path === selectedLessonPath ? "lesson-item active" : "lesson-item"}
                key={lesson.transcript_path}
                onClick={() => setSelectedLessonPath(lesson.transcript_path)}
              >
                <span className="lesson-main">{lesson.lesson_no || "?"}. {lesson.title}</span>
                <span className="lesson-meta">sub_id {lesson.sub_id} · {formatDate(lesson.modified_at)}</span>
              </button>
            ))}
          </div>

          <div className="panel-header note-header">
            <span>历史笔记</span>
            <small>{notes.length}</small>
          </div>
          <div className="note-list">
            {notes.slice(0, 18).map((note) => (
              <button className="note-item" key={note.note_id} onClick={() => void openNote(note)}>
                <FileText size={14} />
                <span>{note.title}</span>
              </button>
            ))}
          </div>
        </aside>

        <section className="config-pane">
          <div className="section-title">
            <Sparkles size={18} />
            <div>
              <h1>生成学习笔记</h1>
              <p>{selectedLesson ? `${selectedLesson.lesson_no}. ${selectedLesson.title}` : "选择一节课开始"}</p>
            </div>
          </div>

          <div className="field-grid">
            <label className="field wide">
              <span>ASR 文本</span>
              <input value={selectedLessonPath} onChange={(event) => setSelectedLessonPath(event.target.value)} />
            </label>
            <label className="field wide">
              <span>学习侧重点</span>
              <input value={focus} onChange={(event) => setFocus(event.target.value)} />
            </label>
          </div>

          <div className="courseware-picker">
            <div className="panel-header">
              <span>课件/习题</span>
              <small>已选 {selectedCourseware.length}</small>
            </div>
            <div className="courseware-list">
              {courseware.map((file) => (
                <label className={selectedCourseware.includes(file.path) ? "file-row selected" : "file-row"} key={file.path}>
                  <input
                    type="checkbox"
                    checked={selectedCourseware.includes(file.path)}
                    onChange={() => toggleCourseware(file.path)}
                  />
                  <span className="file-name">{file.path}</span>
                  <span className="file-size">{formatBytes(file.size)}</span>
                </label>
              ))}
            </div>
          </div>

          <div className="keyness-box">
            <label className="field">
              <span>额外“关键性”提示词</span>
              <textarea
                value={keyPrompt}
                onChange={(event) => setKeyPrompt(event.target.value)}
                placeholder="例如：特别关注证明题、老师说会考、和习题相关的部分。"
              />
            </label>
            <div className="default-keyness">
              <strong>默认关键标准</strong>
              {DEFAULT_KEYNESS.map((item) => (
                <span key={item}>{item}</span>
              ))}
            </div>
          </div>

          <button className="settings-toggle" onClick={() => setSettingsOpen((value) => !value)}>
            <ChevronDown size={16} className={settingsOpen ? "rotated" : ""} />
            分块参数
          </button>
          {settingsOpen && (
            <div className="settings-grid">
              <label className="field">
                <span>chunk_chars</span>
                <input type="number" value={chunkChars} onChange={(event) => setChunkChars(Number(event.target.value))} />
              </label>
              <label className="field">
                <span>overlap_chars</span>
                <input type="number" value={overlapChars} onChange={(event) => setOverlapChars(Number(event.target.value))} />
              </label>
              <label className="field">
                <span>min_chunk_chars</span>
                <input type="number" value={minChunkChars} onChange={(event) => setMinChunkChars(Number(event.target.value))} />
              </label>
              <label className="field">
                <span>max_pdf_pages</span>
                <input
                  type="number"
                  value={maxPdfPages}
                  placeholder="全部"
                  onChange={(event) => setMaxPdfPages(event.target.value === "" ? "" : Number(event.target.value))}
                />
              </label>
            </div>
          )}

          <div className="action-row">
            <button className="secondary-button" disabled={!canDryRun || busy} onClick={() => void previewChunks()}>
              <TerminalSquare size={17} />
              分块预览
            </button>
            <button className="secondary-button" disabled={!canDryRun || busy} onClick={() => void runDryRun()}>
              <FileText size={17} />
              Dry Run
            </button>
            <button className="primary-button" disabled={!canGenerate || busy} onClick={() => void startGeneration()}>
              {busy ? <Loader2 size={17} className="spin" /> : <Play size={17} />}
              生成笔记
            </button>
          </div>
        </section>

        <section className="preview-pane">
          <div className="preview-tabs">
            <button className={activeView === "prompt" ? "active" : ""} onClick={() => setActiveView("prompt")}>Prompt</button>
            <button className={activeView === "chunks" ? "active" : ""} onClick={() => setActiveView("chunks")}>Chunks</button>
            <button className={activeView === "note" ? "active" : ""} onClick={() => setActiveView("note")}>笔记</button>
            <button className={activeView === "meta" ? "active" : ""} onClick={() => setActiveView("meta")}>Meta</button>
            <button className="copy-button" title="复制当前内容" onClick={() => void copyCurrent()}>
              <Clipboard size={15} />
            </button>
          </div>

          {preview && (
            <div className="stats-strip">
              <span>ASR {preview.transcript_chunk_count}</span>
              <span>课件 {preview.courseware_chunk_count}</span>
              <span>{preview.estimated_prompt_chars.toLocaleString()} chars</span>
              <span>{preview.has_extra_key_prompt ? "含额外关键提示" : "默认关键标准"}</span>
            </div>
          )}

          <div className="preview-content">
            {activeView === "prompt" && (
              <pre className="prompt-preview">{dryRun?.prompt_preview || "运行 Dry Run 后在这里查看完整 Prompt。"}</pre>
            )}
            {activeView === "chunks" && (
              <div className="chunk-list">
                {[...(preview?.transcript_chunks ?? []), ...(preview?.courseware_chunks ?? [])].map((chunk) => (
                  <article className="chunk-card" key={chunk.chunk_id}>
                    <header>
                      <strong>{chunk.chunk_id}</strong>
                      <span>{chunk.source} · {chunk.kind} · {chunk.char_count} 字</span>
                    </header>
                    <p>{chunk.text.slice(0, 520)}</p>
                  </article>
                ))}
                {!preview && <p className="empty-state">先运行分块预览或 Dry Run。</p>}
              </div>
            )}
            {activeView === "note" && (
              <div className="markdown-body">
                {latestMarkdown ? <ReactMarkdown remarkPlugins={[remarkGfm]}>{latestMarkdown}</ReactMarkdown> : <p className="empty-state">生成或打开历史笔记后在这里预览。</p>}
              </div>
            )}
            {activeView === "meta" && (
              <pre className="prompt-preview">{latestMeta ? JSON.stringify(latestMeta, null, 2) : "暂无 meta。"}</pre>
            )}
          </div>

          <div className="run-log">
            <div className="panel-header">
              <span>生成日志</span>
              {dryRun?.output_path && <small><FolderOpen size={13} /> {dryRun.output_path}</small>}
            </div>
            <div className="log-lines">
              {(runStatus?.logs ?? ["等待任务"]).map((line, index) => (
                <span key={`${line}-${index}`}>{line}</span>
              ))}
            </div>
          </div>
        </section>
      </main>

      <footer className="statusbar">
        <span>{statusText}</span>
        {error && <strong>{error}</strong>}
      </footer>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
