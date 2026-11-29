// Humano en el bucle: guarda tus marcas y el seguimiento de aplicaciones en el repo.
//
// Función de Vercel (Node 18+). Variables de entorno en Vercel → Settings → Environment Variables:
//   GITHUB_TOKEN  token fine-grained con permiso Contents: Read and write SOLO sobre este repo
//   GITHUB_REPO   EdwinPuertas/ai-funding-scanner
//   PANEL_TOKEN   clave que escribes en el panel para poder guardar
//
// GET  /api/feedback          → {marks, applications} leídos del repo (lo más reciente)
// POST /api/feedback          → body {token, action: "mark", id, mark, snapshot}
//                                o {token, action: "application", application: {...}}
// Cada POST es un commit en site/data/*.json; el workflow Entrenar lee marks.json.

const API = "https://api.github.com";
const FILES = { marks: "site/data/marks.json", applications: "site/data/applications.json" };
const MARKS = ["aplicare", "no_aplica", "datos_incorrectos"];
const STATES = ["preparando", "enviada", "en_evaluacion", "aprobada", "rechazada", "desistida"];

function gh(path, init = {}) {
  return fetch(`${API}/repos/${process.env.GITHUB_REPO}/contents/${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${process.env.GITHUB_TOKEN}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "ai-funding-scanner",
      ...(init.headers || {}),
    },
  });
}

async function readJson(path, fallback) {
  const r = await gh(`${path}?ref=main`);
  if (r.status === 404) return { data: fallback, sha: null };
  if (!r.ok) throw new Error(`GitHub ${r.status} leyendo ${path}`);
  const j = await r.json();
  return { data: JSON.parse(Buffer.from(j.content, "base64").toString("utf8")), sha: j.sha };
}

async function writeJson(path, data, sha, message) {
  const body = { message, content: Buffer.from(JSON.stringify(data, null, 1) + "\n").toString("base64"), branch: "main" };
  if (sha) body.sha = sha;
  return gh(path, { method: "PUT", body: JSON.stringify(body), headers: { "Content-Type": "application/json" } });
}

async function update(path, fallback, mutate, message) {
  for (let i = 0; i < 3; i++) {        // reintento si otro commit cambió el archivo (409)
    const { data, sha } = await readJson(path, fallback);
    const next = mutate(data);
    const r = await writeJson(path, next, sha, message);
    if (r.ok) return next;
    if (r.status !== 409 && r.status !== 422) throw new Error(`GitHub ${r.status} escribiendo ${path}`);
  }
  throw new Error("conflicto persistente al escribir");
}

const clean = (s, n = 300) => (typeof s === "string" ? s.slice(0, n) : null);

module.exports = async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  if (!process.env.GITHUB_TOKEN || !process.env.GITHUB_REPO) {
    return res.status(503).json({ error: "Falta configurar GITHUB_TOKEN y GITHUB_REPO en Vercel" });
  }
  try {
    if (req.method === "GET") {
      const [m, a] = await Promise.all([readJson(FILES.marks, { marks: [] }), readJson(FILES.applications, { applications: [] })]);
      return res.status(200).json({ marks: m.data.marks || [], applications: a.data.applications || [] });
    }
    if (req.method !== "POST") return res.status(405).json({ error: "Método no permitido" });
    const b = typeof req.body === "string" ? JSON.parse(req.body || "{}") : req.body || {};
    if (!process.env.PANEL_TOKEN || b.token !== process.env.PANEL_TOKEN) {
      return res.status(401).json({ error: "Clave del panel incorrecta" });
    }
    const now = new Date().toISOString();
    if (b.action === "mark") {
      if (!MARKS.includes(b.mark) || !clean(b.id)) return res.status(400).json({ error: "Marca inválida" });
      const entry = { id: clean(b.id), mark: b.mark, at: now, note: clean(b.note),
        snapshot: { funder: clean(b.snapshot?.funder), program: clean(b.snapshot?.program), url: clean(b.snapshot?.url, 500),
                    text: clean(b.snapshot?.text, 3000) } };
      const data = await update(FILES.marks, { marks: [] }, (d) => ({ marks: [...(d.marks || []), entry] }),
        `panel: marca ${entry.mark} en ${entry.id}`);
      if (b.mark === "aplicare") {
        await update(FILES.applications, { applications: [] }, (d) => {
          const apps = d.applications || [];
          if (!apps.some((x) => x.id === entry.id)) {
            apps.push({ id: entry.id, funder: entry.snapshot.funder, program: entry.snapshot.program, url: entry.snapshot.url,
                        status: "preparando", submitted_at: null, result: null, notes: null, created_at: now, updated_at: now });
          }
          return { applications: apps };
        }, `panel: seguimiento de ${entry.id}`);
      }
      return res.status(200).json({ ok: true, marks: data.marks.length });
    }
    if (b.action === "application") {
      const a = b.application || {};
      if (!clean(a.id) || (a.status && !STATES.includes(a.status))) return res.status(400).json({ error: "Aplicación inválida" });
      const data = await update(FILES.applications, { applications: [] }, (d) => {
        const apps = d.applications || [];
        const i = apps.findIndex((x) => x.id === a.id);
        const prev = i >= 0 ? apps[i] : { id: a.id, created_at: now };
        const next = { ...prev, funder: clean(a.funder) ?? prev.funder, program: clean(a.program) ?? prev.program,
                       url: clean(a.url, 500) ?? prev.url, status: a.status || prev.status || "preparando",
                       submitted_at: clean(a.submitted_at, 30) ?? prev.submitted_at ?? null,
                       result: clean(a.result) ?? prev.result ?? null, notes: clean(a.notes, 1000) ?? prev.notes ?? null, updated_at: now };
        if (i >= 0) apps[i] = next; else apps.push(next);
        return { applications: apps };
      }, `panel: aplicación ${a.id} → ${a.status || "actualizada"}`);
      return res.status(200).json({ ok: true, applications: data.applications.length });
    }
    return res.status(400).json({ error: "Acción desconocida" });
  } catch (e) {
    return res.status(500).json({ error: String(e.message || e) });
  }
};
