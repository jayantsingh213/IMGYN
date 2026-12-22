export default function App() {
  return (
    <main className="mx-auto flex min-h-screen max-w-5xl items-center px-6 py-16">
      <section className="w-full rounded-2xl border border-slate-200 bg-white p-8 shadow-sm sm:p-12">
        <p className="text-sm font-semibold uppercase tracking-[0.18em] text-indigo-600">
          Phase 1 · Project foundation
        </p>
        <h1 className="mt-4 text-3xl font-bold tracking-tight text-slate-900 sm:text-4xl">
          Batch image processing
        </h1>
        <p className="mt-4 max-w-2xl text-base leading-7 text-slate-600">
          The React and FastAPI development environments are ready. Uploads,
          transformation setup, and concurrent processing will arrive in later phases.
        </p>
        <div className="mt-8 inline-flex items-center gap-2 rounded-full bg-emerald-50 px-4 py-2 text-sm font-medium text-emerald-800">
          <span className="h-2 w-2 rounded-full bg-emerald-500" aria-hidden="true" />
          Frontend is running
        </div>
      </section>
    </main>
  )
}
