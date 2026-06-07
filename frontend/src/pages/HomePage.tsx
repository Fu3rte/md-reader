import { useDocuments } from "@/api/documents";
import { DocumentCard } from "@/components/DocumentCard";
import { UploadZone } from "@/components/UploadZone";
import { ApiKeyInput } from "@/components/ApiKeyInput";
import { Link } from "react-router-dom";

export function HomePage() {
  const { data: documents, isLoading } = useDocuments();

  return (
    <div className="min-h-screen bg-canvas">
      {/* Header */}
      <header className="border-b border-hairline px-6 py-8 text-center">
        <h1 className="text-3xl font-semibold text-ink tracking-tight">
          MD Reader
        </h1>
        <p className="mt-2 text-sm text-mute">上传 Markdown · 即刻阅读</p>
      </header>

      {/* Upload */}
      <section className="px-4 py-8">
        <UploadZone />
        <ApiKeyInput />
      </section>

      {/* Document cards */}
      <section className="mx-auto max-w-2xl px-4 pb-20">
        <h2 className="text-xs uppercase tracking-widest text-mute mb-4 pl-1">
          已转换文档
        </h2>

        {isLoading && (
          <p className="text-center text-mute py-10">加载中...</p>
        )}

        {!isLoading && documents && documents.length > 0 && (
          <div className="grid gap-3 sm:grid-cols-2">
            {documents.map((doc) => (
              <DocumentCard key={doc.id} doc={doc} />
            ))}
          </div>
        )}

        {!isLoading && documents && documents.length === 0 && (
          <div className="text-center py-16">
            <p className="text-mute text-sm">
              暂无已转换文档
            </p>
            <p className="text-mute text-xs mt-2">
              上传一份 Markdown 开始使用
            </p>
          </div>
        )}

        {!isLoading && !documents && (
          <div className="text-center py-16">
            <p className="text-mute text-sm">
              无法连接后端服务
            </p>
            <p className="text-mute text-xs mt-2">
              请确保后端已启动（<code className="text-xs bg-canvas-code px-1 py-0.5 rounded">uv run uvicorn app.main:app</code>）
            </p>
          </div>
        )}
      </section>

      {/* Footer */}
      <footer className="text-center py-6 text-xs text-mute border-t border-hairline">
        <Link to="/" className="hover:text-ink transition-colors">
          MD Reader
        </Link>
        <span className="mx-2">·</span>
        <span>移动端优先阅读</span>
      </footer>
    </div>
  );
}
