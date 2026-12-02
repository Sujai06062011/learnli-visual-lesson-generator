export function LessonPreview({ title, src }: { title: string; src: string }) {
  return (
    <iframe
      title={`Preview of ${title}`}
      src={src}
      sandbox="allow-scripts"
      className="h-[920px] w-full rounded-2xl border border-[#e4e8ee] bg-white"
    />
  );
}
