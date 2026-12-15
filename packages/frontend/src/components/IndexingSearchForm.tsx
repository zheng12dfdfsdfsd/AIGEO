import { Search } from "lucide-react";

interface Props {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  loading: boolean;
}

export function IndexingSearchForm({ value, onChange, onSubmit, loading }: Props) {
  return (
    <form
      className="inline-form"
      onSubmit={(event) => {
        event.preventDefault();
        onSubmit();
      }}
    >
      <label className="sr-only" htmlFor="indexing-site">
        待检查站点地址
      </label>
      <input
        id="indexing-site"
        type="text"
        inputMode="url"
        placeholder="https://example.com"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        disabled={loading}
      />
      <button type="submit" className="primary-button" disabled={loading || !value.trim()}>
        <Search className="icon" aria-hidden="true" />
        {loading ? "检查中…" : "开始检查"}
      </button>
    </form>
  );
}
