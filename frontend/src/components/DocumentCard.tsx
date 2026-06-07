import type { DocumentSummary } from "@/api/types";
import { useNavigate } from "react-router-dom";

export function DocumentCard({ doc }: { doc: DocumentSummary }) {
  const navigate = useNavigate();

  return (
    <article
      onClick={() => navigate(`/reader/${doc.id}`)}
      className="cursor-pointer rounded-lg border border-hairline bg-canvas-card p-5 
                 transition-all hover:-translate-y-0.5 hover:shadow-md active:scale-[0.98]"
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "Enter") navigate(`/reader/${doc.id}`);
      }}
    >
      <h3 className="text-lg font-semibold text-ink leading-snug mb-1.5">
        {doc.title}
      </h3>
      <p className="text-sm text-mute line-clamp-2 mb-3">
        {doc.summary}
      </p>
      <div className="flex items-center gap-2 flex-wrap">
        <span className="text-xs text-mute">
          {new Date(doc.created_at).toLocaleDateString("zh-CN")}
        </span>
        <span className="text-xs text-mute">·</span>
        <span className="text-xs text-mute">{doc.section_count} 章</span>
        {doc.tags.map((tag) => (
          <span
            key={tag}
            className="text-xs px-2 py-0.5 rounded-full bg-accent-dusk/10 text-accent-dusk font-medium"
          >
            {tag}
          </span>
        ))}
      </div>
    </article>
  );
}
