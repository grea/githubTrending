import { useEffect, useRef, useState } from "react";
import { Plus, Save, X } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type {
  CategoryDefinition,
  UpdateUserNoteRequest,
  UserRepoMeta,
  UserStatus,
} from "../types";
import { STATUS_CONFIG, STATUS_ORDER } from "./StatusBadge";

const PRESET_TAGS = ["#工作可用", "#灵感参考", "#待深入"];

interface UserNotePanelProps {
  initialMeta: UserRepoMeta;
  categories?: CategoryDefinition[];
  onSave: (payload: UpdateUserNoteRequest) => Promise<UserRepoMeta>;
}

export function UserNotePanel({
  initialMeta,
  categories = [],
  onSave,
}: UserNotePanelProps) {
  const [status, setStatus] = useState<UserStatus>(initialMeta.status);
  const [category, setCategory] = useState<string>(initialMeta.category || "");
  const [tags, setTags] = useState<string[]>(initialMeta.custom_tags);
  const [notes, setNotes] = useState<string>(initialMeta.notes_markdown);
  const [tagInput, setTagInput] = useState("");
  const [mode, setMode] = useState<"edit" | "preview">("edit");
  const [saveState, setSaveState] = useState<
    "idle" | "saving" | "saved" | "error"
  >("idle");
  const [saveMessage, setSaveMessage] = useState("");

  const dirtyRef = useRef(false);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    setStatus(initialMeta.status);
    setCategory(initialMeta.category || "");
    setTags(initialMeta.custom_tags);
    setNotes(initialMeta.notes_markdown);
    dirtyRef.current = false;
  }, [initialMeta.repo_full_name]);

  useEffect(() => {
    setCategory(initialMeta.category || "");
  }, [initialMeta.category]);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
    };
  }, []);

  async function persist(next: UpdateUserNoteRequest) {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    setSaveState("saving");
    setSaveMessage("保存中...");
    try {
      await onSave(next);
      dirtyRef.current = false;
      setSaveState("saved");
      setSaveMessage("已保存至本地库");
    } catch (err) {
      setSaveState("error");
      setSaveMessage(err instanceof Error ? err.message : "保存失败");
    }
  }

  function handleStatusChange(nextStatus: UserStatus) {
    setStatus(nextStatus);
    void persist({
      status: nextStatus,
      custom_tags: tags,
      notes_markdown: notes,
    });
  }

  function handleCategoryChange(nextCategory: string) {
    setCategory(nextCategory);
    void persist({
      status,
      custom_tags: tags,
      notes_markdown: notes,
      category: nextCategory || null,
    });
  }

  function addTag(raw: string) {
    const cleaned = raw.trim();
    if (!cleaned || tags.includes(cleaned)) {
      setTagInput("");
      return;
    }
    const nextTags = [...tags, cleaned];
    setTags(nextTags);
    setTagInput("");
    void persist({
      status,
      custom_tags: nextTags,
      notes_markdown: notes,
    });
  }

  function removeTag(tagToRemove: string) {
    const nextTags = tags.filter((t) => t !== tagToRemove);
    setTags(nextTags);
    void persist({
      status,
      custom_tags: nextTags,
      notes_markdown: notes,
    });
  }

  function handleNotesChange(value: string) {
    setNotes(value);
    dirtyRef.current = true;
    setSaveState("idle");
    setSaveMessage("有未保存的改动");
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
    }
    timerRef.current = window.setTimeout(() => {
      if (dirtyRef.current) {
        void persist({
          status,
          custom_tags: tags,
          notes_markdown: value,
        });
      }
    }, 800);
  }

  return (
    <section
      aria-labelledby="user-note-heading"
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2
          id="user-note-heading"
          className="text-base font-semibold text-slate-900"
        >
          个人笔记与状态管理
        </h2>
        <div className="flex items-center gap-3">
          <span
            role="status"
            aria-live="polite"
            className={`text-xs ${
              saveState === "error"
                ? "text-rose-700"
                : saveState === "saved"
                  ? "text-emerald-700"
                  : "text-slate-500"
            }`}
          >
            {saveMessage}
          </span>
          <button
            type="button"
            onClick={() =>
              void persist({
                status,
                custom_tags: tags,
                notes_markdown: notes,
              })
            }
            disabled={saveState === "saving"}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            <Save className="h-3.5 w-3.5" aria-hidden="true" />
            立即保存
          </button>
        </div>
      </div>

      {/* Status quick toggle */}
      <fieldset className="mt-4">
        <legend className="text-xs font-medium text-slate-600">评估状态</legend>
        <div className="mt-2 flex flex-wrap gap-2">
          {STATUS_ORDER.map((key) => {
            const cfg = STATUS_CONFIG[key];
            const Icon = cfg.Icon;
            const active = status === key;
            return (
              <button
                key={key}
                type="button"
                aria-pressed={active}
                onClick={() => handleStatusChange(key)}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-sm font-medium transition ${
                  active
                    ? "border-blue-600 bg-blue-600 text-white shadow-sm"
                    : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
                }`}
              >
                <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                {cfg.label}
              </button>
            );
          })}
        </div>
      </fieldset>

      {categories.length > 0 && (
        <div className="mt-4">
          <label
            htmlFor="repo-category-select"
            className="block text-xs font-medium text-slate-600"
          >
            功能分类
            {initialMeta.category_source && (
              <span className="ml-1.5 font-normal text-slate-400">
                （来源：{initialMeta.category_source === "manual"
                  ? "手动指定"
                  : initialMeta.category_source === "llm"
                    ? "LLM 复核"
                    : initialMeta.category_source === "embedding"
                      ? "bge-m3 语义"
                      : "规则兜底"}）
              </span>
            )}
          </label>
          <select
            id="repo-category-select"
            value={category}
            onChange={(e) => handleCategoryChange(e.target.value)}
            className="mt-1.5 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900"
          >
            <option value="">未分类</option>
            {categories.map((cat) => (
              <option key={cat.key} value={cat.key}>
                {cat.label}
              </option>
            ))}
          </select>
        </div>
      )}

      {/* Custom tags */}
      <div className="mt-5">
        <label
          htmlFor="custom-tag-input"
          className="block text-xs font-medium text-slate-600"
        >
          自定义标签
        </label>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <input
            id="custom-tag-input"
            type="text"
            value={tagInput}
            onChange={(e) => setTagInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                if (e.nativeEvent.isComposing) return;
                e.preventDefault();
                addTag(tagInput);
              }
            }}
            placeholder="输入标签后按 Enter（如 #工作可用）"
            autoCorrect="off"
            autoCapitalize="none"
            spellCheck={false}
            className="w-64 max-w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-900 placeholder:text-slate-400"
          />
          <button
            type="button"
            onClick={() => addTag(tagInput)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            添加
          </button>

          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <span className="text-slate-400">快捷：</span>
            {PRESET_TAGS.map((preset) => (
              <button
                key={preset}
                type="button"
                onClick={() => addTag(preset)}
                disabled={tags.includes(preset)}
                className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-slate-600 hover:bg-slate-100 disabled:opacity-40"
              >
                {preset}
              </button>
            ))}
          </div>
        </div>

        {tags.length > 0 && (
          <ul className="mt-2.5 flex flex-wrap gap-1.5" aria-label="已添加标签">
            {tags.map((tag) => (
              <li
                key={tag}
                className="inline-flex items-center gap-1 rounded-full bg-blue-50 px-2.5 py-0.5 text-xs font-medium text-blue-700"
              >
                <span>{tag}</span>
                <button
                  type="button"
                  onClick={() => removeTag(tag)}
                  aria-label={`移除标签 ${tag}`}
                  className="rounded-full p-0.5 text-blue-600 hover:bg-blue-100"
                >
                  <X className="h-3 w-3" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {/* Markdown notes */}
      <div className="mt-5">
        <div className="flex items-center justify-between gap-2">
          <label
            htmlFor="notes-markdown-input"
            className="text-xs font-medium text-slate-600"
          >
            个人备注（支持 Markdown，输入停止 0.8s 自动保存）
          </label>
          <div
            role="group"
            aria-label="备注编辑与预览切换"
            className="inline-flex rounded-md border border-slate-200 bg-slate-50 p-0.5 text-xs"
          >
            <button
              type="button"
              aria-pressed={mode === "edit"}
              onClick={() => setMode("edit")}
              className={`rounded px-2 py-0.5 font-medium ${
                mode === "edit"
                  ? "bg-white text-slate-900 shadow-sm"
                  : "text-slate-600"
              }`}
            >
              编辑
            </button>
            <button
              type="button"
              aria-pressed={mode === "preview"}
              onClick={() => setMode("preview")}
              className={`rounded px-2 py-0.5 font-medium ${
                mode === "preview"
                  ? "bg-white text-slate-900 shadow-sm"
                  : "text-slate-600"
              }`}
            >
              预览
            </button>
          </div>
        </div>

        {mode === "edit" ? (
          <textarea
            id="notes-markdown-input"
            rows={5}
            value={notes}
            onChange={(e) => handleNotesChange(e.target.value)}
            placeholder="记录项目亮点、试用步骤、与现有工作流的结合方式..."
            className="mt-2 w-full resize-y rounded-lg border border-slate-300 px-3 py-2 text-sm leading-relaxed text-slate-900 placeholder:text-slate-400"
          />
        ) : (
          <div className="prose prose-sm prose-slate mt-2 min-h-[7.5rem] max-w-none rounded-lg border border-slate-200 bg-slate-50 p-3">
            {notes.trim() ? (
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{notes}</ReactMarkdown>
            ) : (
              <p className="text-slate-400">暂无备注内容</p>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
