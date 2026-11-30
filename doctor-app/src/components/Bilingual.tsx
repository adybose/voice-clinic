/** English first, the patient's own words below. */
export default function Bilingual({ en, original, lang }: { en: string | null | undefined; original: string | null | undefined; lang: string }) {
  if (!en && !original) return <span className="muted">—</span>;
  return (
    <span className="bilingual">
      <span className="bi-en">{en ?? <span className="muted">English not available</span>}</span>
      {original && original !== en && (
        <span className="bi-orig" lang={lang}>
          {original}
        </span>
      )}
    </span>
  );
}
