export function Setup() {
  return (
    <main className="mx-auto max-w-xl px-5 py-16">
      <h1 className="text-2xl font-bold">Clipper isn't connected to its database yet</h1>
      <p className="mt-4 text-muted">
        Add two settings to this website and deploy again. You find both in Supabase under Project settings, API.
      </p>
      <dl className="mt-6 space-y-4 rounded-2xl border border-line bg-panel p-5">
        <div>
          <dt className="font-bold">VITE_SUPABASE_URL</dt>
          <dd className="text-muted">The project URL, like https://abcd1234.supabase.co</dd>
        </div>
        <div>
          <dt className="font-bold">VITE_SUPABASE_KEY</dt>
          <dd className="text-muted">The publishable (anon) key. Never the secret service key.</dd>
        </div>
      </dl>
      <p className="mt-6 text-muted">The full steps are in docs/SETUP.md in the Clipper repository.</p>
    </main>
  );
}
