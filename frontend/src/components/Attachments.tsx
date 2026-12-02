import { useCallback, useEffect, useRef, useState } from "react";
import { useSession } from "../App";
import { api, Attachment } from "../api";
import { T, useT } from "../i18n";
import type { ProjectData } from "../pages/ProjectView";
import { timeAgo } from "./bits";

export function formatSize(t: T, bytes: number): string {
  if (bytes < 1024) return t("att.b", { n: bytes });
  if (bytes < 1024 * 1024) return t("att.kb", { n: Math.round(bytes / 1024) });
  return t("att.mb", { n: (bytes / 1024 / 1024).toFixed(1) });
}

/** A pasted screenshot is called "image.png" by every browser; give it a name that says when it was taken. */
function nameOf(f: File): string {
  if (f.name && f.name !== "image.png") return f.name;
  const d = new Date();
  const p = (n: number) => String(n).padStart(2, "0");
  const ext = (f.type.split("/")[1] || "png").replace("jpeg", "jpg");
  return `screenshot-${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}.${ext}`;
}

export function markdownFor(a: Attachment): string {
  const label = a.name.replace(/[[\]]/g, "");
  return a.is_image ? `![${label}](${a.url})` : `[${label}](${a.url})`;
}

/** Files of an issue: list, upload (several at once), delete. Shared by the section and by paste in text fields. */
export function useAttachments(issueKey: string, onChanged?: () => void) {
  const { t } = useT();
  const [items, setItems] = useState<Attachment[]>([]);
  const [busy, setBusy] = useState(0);
  const [error, setError] = useState("");
  useEffect(() => { api.attachments(issueKey).then(setItems).catch(() => setItems([])); }, [issueKey]);

  const upload = useCallback(async (files: File[]): Promise<Attachment[]> => {
    setError("");
    setBusy((n) => n + files.length);
    const done: Attachment[] = [];
    for (const f of files) {
      try {
        const a = await api.uploadAttachment(issueKey, f, nameOf(f));
        done.push(a);
        setItems((xs) => [...xs, a]);
      } catch (e) {
        setError(`${nameOf(f)}: ${e instanceof Error ? e.message : t("err.generic")}`);
      } finally {
        setBusy((n) => n - 1);
      }
    }
    if (done.length) onChanged?.();
    return done;
  }, [issueKey, onChanged, t]);

  const remove = useCallback(async (a: Attachment) => {
    if (!confirm(t("att.deleteConfirm", { name: a.name }))) return;
    try {
      await api.deleteAttachment(a.id);
      setItems((xs) => xs.filter((x) => x.id !== a.id));
      onChanged?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : t("err.generic"));
    }
  }, [onChanged, t]);

  return { items, upload, remove, busy, error };
}

export type AttachmentsApi = ReturnType<typeof useAttachments>;

/** onPaste for a textarea: pasted files are uploaded and land in the text as Markdown at the cursor. */
export function pasteFiles(files: AttachmentsApi | null, setText: (fn: (v: string) => string) => void) {
  return (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    const list = Array.from(e.clipboardData?.files ?? []);
    if (!files || !list.length) return;
    e.preventDefault();
    const at = e.currentTarget.selectionStart ?? 0;
    files.upload(list).then((atts) => {
      if (!atts.length) return;
      const md = atts.map(markdownFor).join("\n");
      setText((v) => v.slice(0, at) + md + v.slice(at));
    });
  };
}

function Tile({ a, canDelete, onDelete }: { a: Attachment; canDelete: boolean; onDelete: () => void }) {
  const { t, lang } = useT();
  const ext = a.name.includes(".") ? a.name.split(".").pop()!.slice(0, 5) : "file";
  return (
    <div className="att">
      <a className="att-thumb" href={a.url} target="_blank" rel="noopener" title={a.name}>
        {a.is_image ? <img src={a.url} alt={a.name} loading="lazy" /> : <span className="att-ext">{ext}</span>}
      </a>
      <div className="att-meta">
        <a className="att-name" href={`${a.url}?download=true`} title={t("att.download")}>{a.name}</a>
        <span className="hint num">
          {formatSize(t, a.size)} · <time dateTime={a.created_at} title={new Date(a.created_at).toLocaleString(lang)}>{timeAgo(a.created_at, lang)}</time>
        </span>
      </div>
      {canDelete && (
        <button className="btn ghost sm danger att-del" onClick={onDelete} aria-label={t("att.delete", { name: a.name })}>✕</button>
      )}
    </div>
  );
}

/** The "Attachments" section of the issue panel: tiles, a button, and a drop zone. */
export default function Attachments({ files, ctx }: { files: AttachmentsApi; ctx: ProjectData }) {
  const { t } = useT();
  const { user } = useSession();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const canUpload = ctx.can("attachments.upload");
  const canDelete = (a: Attachment) => ctx.can("issues.delete") || (canUpload && a.uploaded_by?.id === user.id);

  const drop = canUpload ? {
    onDragOver: (e: React.DragEvent) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); setOver(true); } },
    onDragLeave: (e: React.DragEvent) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(false); },
    onDrop: (e: React.DragEvent) => { e.preventDefault(); setOver(false); files.upload(Array.from(e.dataTransfer.files)); },
  } : {};

  if (!files.items.length && !canUpload) return null;
  return (
    <div {...drop} className={`att-section${over ? " over" : ""}`}>
      <div className="section-h">
        {t("att.section")} <span className="n num">{files.items.length || ""}</span>
        <span style={{ flex: 1 }} />
        {files.busy > 0 && <span className="hint">{t("att.uploading", { n: files.busy })}</span>}
        {canUpload && (
          <>
            <button className="btn ghost sm" onClick={() => input.current?.click()}>{t("att.add")}</button>
            <input ref={input} type="file" multiple hidden
                   onChange={(e) => { files.upload(Array.from(e.target.files ?? [])); e.target.value = ""; }} />
          </>
        )}
      </div>
      {files.error && <div className="banner" role="alert" style={{ marginBottom: 8 }}>{files.error}</div>}
      {files.items.length > 0 ? (
        <div className="att-grid">
          {files.items.map((a) => <Tile key={a.id} a={a} canDelete={canDelete(a)} onDelete={() => files.remove(a)} />)}
        </div>
      ) : (
        <div className="att-empty hint" role="button" tabIndex={0} onClick={() => input.current?.click()}
             onKeyDown={(e) => e.key === "Enter" && input.current?.click()}>{t("att.empty")}</div>
      )}
    </div>
  );
}
