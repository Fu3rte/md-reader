import { useCallback, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useUpload } from "@/api/documents";

export function UploadZone() {
  const navigate = useNavigate();
  const upload = useUpload();
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragOver, setDragOver] = useState(false);

  const handleFile = useCallback(
    async (file: File) => {
      if (!file.name.endsWith(".md") && !file.name.endsWith(".markdown")) {
        alert("请上传 .md 或 .markdown 文件");
        return;
      }
      try {
        const result = await upload.mutateAsync(file);
        navigate(`/reader/${result.document_id}`);
      } catch (err: unknown) {
        let msg = "上传失败，请检查 API Key 和后端服务是否正常";
        if (err && typeof err === "object" && "response" in err) {
          const response = (err as { response: { status: number; data?: { detail?: string } } }).response;
          if (response.status === 422) {
            msg = "上传失败：请先在设置中配置 DeepSeek API Key";
          } else if (response.data?.detail) {
            msg = `上传失败: ${response.data.detail}`;
          }
        }
        alert(msg);
      }
    },
    [upload, navigate],
  );

  const onDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      setDragOver(false);
      const file = e.dataTransfer.files[0];
      if (file) handleFile(file);
    },
    [handleFile],
  );

  return (
    <div
      className={`mx-auto max-w-xl rounded-xl border-2 border-dashed p-10 text-center 
        cursor-pointer transition-colors
        ${dragOver ? "border-accent-dusk bg-accent-dusk/5" : "border-hairline hover:border-accent-dusk/50"}`}
      onClick={() => inputRef.current?.click()}
      onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
      onDragLeave={() => setDragOver(false)}
      onDrop={onDrop}
      role="button"
      tabIndex={0}
      aria-label="上传 Markdown 文件"
      onKeyDown={(e) => {
        if (e.key === "Enter") inputRef.current?.click();
      }}
    >
      <div className="text-3xl mb-3">📄</div>
      <h3 className="text-base font-semibold text-ink mb-1">
        {upload.isPending ? "上传中..." : "点击或拖拽上传 .md 文件"}
      </h3>
      <p className="text-sm text-mute">
        支持 Markdown · 最大 10MB
      </p>
      <input
        ref={inputRef}
        type="file"
        accept=".md,.markdown,text/markdown"
        className="hidden"
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) handleFile(file);
          e.target.value = "";
        }}
      />
    </div>
  );
}
