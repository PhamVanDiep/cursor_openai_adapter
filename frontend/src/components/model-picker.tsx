import { Search } from "lucide-react"
import { useState } from "react"
import { Input } from "./ui/fields"

export function ModelPicker({
  models, selected, onChange,
}: { models: string[]; selected: string[]; onChange: (models: string[]) => void }) {
  const [query, setQuery] = useState("")
  const options = [...new Set([...models, ...selected])]
  const term = query.trim().toLowerCase()
  const results = options.filter((model) => model.toLowerCase().includes(term))

  return (
    <fieldset className="min-w-0">
      <legend className="text-sm font-medium">Model được phép</legend>
      <p className="mt-0.5 text-xs text-muted-foreground">Để trống để dùng toàn bộ model của tài khoản.</p>
      {options.length > 0 && (
        <>
          <div className="relative mt-2">
            <Search aria-hidden="true" className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              aria-label="Tìm model theo tên" placeholder="Tìm model theo tên" type="search"
              value={query} onChange={(event) => setQuery(event.target.value)} className="pl-8"
            />
          </div>
          <p className="my-1 text-xs text-muted-foreground" aria-live="polite">
            {results.length} / {options.length} model · Đã chọn {selected.length}
          </p>
          {results.length ? (
            <div className="max-h-36 divide-y divide-border overflow-auto rounded-md border border-border">
              {results.map((model) => (
                <label key={model} className="flex min-h-7 items-center gap-2 px-2 text-sm break-all hover:bg-muted pointer-coarse:min-h-11">
                  <input
                    type="checkbox" checked={selected.includes(model)} className="size-3.5 shrink-0 accent-primary"
                    onChange={(event) => onChange(event.target.checked ? [...selected, model] : selected.filter((item) => item !== model))}
                  />
                  <span>{model}</span>
                </label>
              ))}
            </div>
          ) : (
            <p className="rounded-md border border-border px-2 py-1.5 text-xs text-muted-foreground">Không có model phù hợp.</p>
          )}
        </>
      )}
    </fieldset>
  )
}
