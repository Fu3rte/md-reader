import { useParams } from "react-router-dom";

export function ReaderPage() {
  const { id } = useParams<{ id: string }>();

  return (
    <div className="min-h-screen bg-canvas">
      <nav className="sticky top-0 z-50 border-b border-hairline bg-canvas/90 px-4 py-3 backdrop-blur">
        <a href="/" className="text-sm text-mute hover:text-ink transition-colors">
          ← 返回
        </a>
      </nav>
      <main className="mx-auto max-w-3xl px-4 py-8">
        <p className="text-center text-mute">
          阅读页开发中 — Task 6 (doc: {id})
        </p>
      </main>
    </div>
  );
}
