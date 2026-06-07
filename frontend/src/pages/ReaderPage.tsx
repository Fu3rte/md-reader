import { useParams } from 'react-router-dom';
import { useDocument, useProgress } from '@/api/documents';
import { useEffect, useRef, useMemo } from 'react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import DOMPurify from 'dompurify';

gsap.registerPlugin(ScrollTrigger);

/* ── Component ── */

export function ReaderPage() {
   const { id } = useParams<{ id: string }>();
   const contentRef = useRef<HTMLDivElement>(null);

   const { data: doc, isLoading, isError, error } = useDocument(id);

   const isProcessing = doc?.status === 'processing';
   const { data: progress } = useProgress(id, isProcessing);

   // Word count from rendered HTML
   const wordCount = useMemo(() => {
      if (!doc?.html) return 0;
      const text = doc.html.replace(/<[^>]+>/g, '');
      const words = text.trim().split(/\s+/);
      return words.filter(Boolean).length;
   }, [doc?.html]);

   // GSAP scroll-triggered fade-in animations on content sections
   useEffect(() => {
      if (doc?.status !== 'done' || !contentRef.current) return;

      const targets = contentRef.current.querySelectorAll(
         'h1, h2, h3, h4, h5, h6, p, blockquote, pre, img, ul, ol, table, figure, hr'
      );

      targets.forEach((el) => {
         gsap.from(el, {
            opacity: 0,
            y: 24,
            duration: 0.7,
            ease: 'power2.out',
            scrollTrigger: {
               trigger: el,
               start: 'top 88%',
               toggleActions: 'play none none none',
            },
         });
      });

      ScrollTrigger.refresh();

      return () => {
         ScrollTrigger.getAll().forEach((st) => st.kill());
      };
   }, [doc?.status, doc?.html]);

   /* ── Loading ── */
   if (isLoading) {
      return (
         <div className='min-h-screen bg-canvas'>
            <HeaderNav title='' wordCount={0} />
            <main className='mx-auto max-w-[720px] px-4 py-24 text-center'>
               <StateMessage icon={<Spinner />} text='加载中...' />
            </main>
         </div>
      );
   }

   /* ── Error / Not Found ── */
   if (isError || !doc) {
      return (
         <div className='min-h-screen bg-canvas'>
            <HeaderNav title='' wordCount={0} />
            <main className='mx-auto max-w-[720px] px-4 py-24 text-center'>
               <div className='mx-auto max-w-sm rounded-lg border border-red-200 bg-red-50 px-6 py-8'>
                  <p className='text-lg font-medium text-red-700'>加载失败</p>
                  <p className='mt-2 text-sm text-red-500'>
                     {error instanceof Error
                        ? error.message
                        : '无法获取文档内容，请确认链接是否正确。'}
                  </p>
               </div>
            </main>
         </div>
      );
   }

   /* ── Pending ── */
   if (doc.status === 'pending') {
      return (
         <div className='min-h-screen bg-canvas'>
            <HeaderNav title={doc.title} wordCount={0} />
            <main className='mx-auto max-w-[720px] px-4 py-24 text-center'>
               <StateMessage icon={<Spinner />} text='等待转换...' />
            </main>
         </div>
      );
   }

   /* ── Processing ── */
   if (doc.status === 'processing') {
      const current = progress?.current_batch ?? 0;
      const total = progress?.total_batches ?? 1;
      const pct =
         total > 0 ? Math.min(Math.round((current / total) * 100), 100) : 0;

      return (
         <div className='min-h-screen bg-canvas'>
            <HeaderNav title={doc.title} wordCount={0} />
            <main className='mx-auto max-w-[720px] px-4 py-24 text-center'>
               <Spinner />
               <p className='mt-4 text-base text-body'>正在转换...</p>
               <p className='mt-1 text-sm text-mute'>
                  第 {current}/{total} 批
               </p>

               {/* Progress bar */}
               <div className='mx-auto mt-6 h-2 w-64 rounded-full bg-hairline overflow-hidden'>
                  <div
                     className='h-full rounded-full bg-accent-dusk transition-all duration-500 ease-out'
                     style={{ width: `${pct}%` }}
                  />
               </div>
            </main>
         </div>
      );
   }

   /* ── Failed ── */
   if (doc.status === 'failed') {
      return (
         <div className='min-h-screen bg-canvas'>
            <HeaderNav title={doc.title} wordCount={0} />
            <main className='mx-auto max-w-[720px] px-4 py-24 text-center'>
               <div className='mx-auto max-w-sm rounded-lg border border-orange-200 bg-orange-50 px-6 py-8'>
                  <p className='text-lg font-medium text-orange-700'>
                     转换失败
                  </p>
                  <p className='mt-2 text-sm text-orange-500'>
                     文档未能成功转换，请重新上传重试。
                  </p>
               </div>
            </main>
         </div>
      );
   }

   /* ── Done ── */
   return (
      <div className='min-h-screen bg-canvas'>
         <HeaderNav title={doc.title} wordCount={wordCount} />
         <main
            ref={contentRef}
            className='mx-auto max-w-[720px] px-6 py-10 reading-content'
            dangerouslySetInnerHTML={{
               __html: DOMPurify.sanitize(doc.html ?? ''),
            }}
         />

         <style>{readingContentStyles}</style>
      </div>
   );
}

/* ── Sub-components ── */

function HeaderNav({ title, wordCount }: { title: string; wordCount: number }) {
   return (
      <nav className='sticky top-0 z-50 border-b border-hairline bg-canvas/90 px-4 py-3 backdrop-blur supports-backdrop-filter:bg-canvas/80'>
         <div className='mx-auto flex max-w-[720px] items-center gap-3'>
            <a
               href='/'
               className='shrink-0 text-sm text-mute hover:text-ink transition-colors'
            >
               ← 返回
            </a>

            {title && (
               <>
                  <span className='text-sm font-medium text-ink truncate'>
                     {title}
                  </span>
                  <span className='ml-auto shrink-0 text-xs text-mute whitespace-nowrap'>
                     {wordCount > 0
                        ? `${wordCount.toLocaleString('zh-CN')} 字`
                        : ''}
                  </span>
               </>
            )}
         </div>
      </nav>
   );
}

function Spinner() {
   return (
      <span className='inline-block h-5 w-5 animate-spin rounded-full border-2 border-hairline border-t-accent-dusk' />
   );
}

function StateMessage({ icon, text }: { icon: React.ReactNode; text: string }) {
   return (
      <div className='flex items-center justify-center gap-3 text-mute'>
         {icon}
         <span>{text}</span>
      </div>
   );
}

/* ── Reading-content typography (embedded <style>) ── */

const readingContentStyles = `
.reading-content {
  color: var(--color-body);
  line-height: 1.8;
  font-size: 1.0625rem;
  word-break: break-word;
}

.reading-content h1,
.reading-content h2,
.reading-content h3,
.reading-content h4,
.reading-content h5,
.reading-content h6 {
  color: var(--color-ink);
  font-weight: 600;
  line-height: 1.35;
  margin-top: 2em;
  margin-bottom: 0.6em;
}

.reading-content h1 { font-size: 1.75rem; }
.reading-content h2 { font-size: 1.45rem; border-bottom: 1px solid var(--color-hairline); padding-bottom: 0.3em; }
.reading-content h3 { font-size: 1.2rem; }

.reading-content p {
  margin-bottom: 1.25em;
}

.reading-content a {
  color: var(--color-accent-breeze);
  text-decoration: underline;
  text-underline-offset: 2px;
}

.reading-content a:hover {
  opacity: 0.8;
}

.reading-content blockquote {
  border-left: 4px solid var(--color-accent-dusk);
  padding: 0.5em 1em;
  margin: 1.25em 0;
  background: var(--color-canvas-soft);
  border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
  color: var(--color-mute);
}

.reading-content pre {
  background: var(--color-canvas-code);
  border: 1px solid var(--color-hairline);
  border-radius: var(--radius-sm);
  padding: 1em 1.25em;
  overflow-x: auto;
  font-size: 0.875rem;
  line-height: 1.6;
  margin: 1.25em 0;
}

.reading-content code {
  font-family: var(--font-mono);
  font-size: 0.875em;
  background: var(--color-canvas-code);
  padding: 0.2em 0.4em;
  border-radius: 4px;
}

.reading-content pre code {
  background: none;
  padding: 0;
  border-radius: 0;
}

.reading-content img {
  max-width: 100%;
  height: auto;
  border-radius: var(--radius-sm);
  margin: 1.5em auto;
  display: block;
}

.reading-content ul,
.reading-content ol {
  padding-left: 1.5em;
  margin-bottom: 1.25em;
}

.reading-content li {
  margin-bottom: 0.35em;
}

.reading-content table {
  width: 100%;
  border-collapse: collapse;
  margin: 1.25em 0;
  font-size: 0.9375rem;
}

.reading-content th,
.reading-content td {
  border: 1px solid var(--color-hairline);
  padding: 0.5em 0.75em;
  text-align: left;
}

.reading-content th {
  background: var(--color-canvas-soft);
  font-weight: 600;
  color: var(--color-ink);
}

.reading-content hr {
  border: none;
  border-top: 1px solid var(--color-hairline);
  margin: 2em 0;
}

.reading-content figure {
  margin: 1.5em 0;
}

.reading-content figcaption {
  text-align: center;
  font-size: 0.875rem;
  color: var(--color-mute);
  margin-top: 0.5em;
}
`;
