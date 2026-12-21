import { Flame } from "lucide-react";
import { BrowserRouter, Link, Route, Routes } from "react-router-dom";
import { RepoDetail } from "./pages/RepoDetail";
import { TrendingList } from "./pages/TrendingList";

export function App() {
  return (
    <BrowserRouter>
      <div className="min-h-screen bg-slate-50 text-slate-900">
        <header className="sticky top-0 z-10 border-b border-slate-200 bg-white/95 backdrop-blur">
          <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3 sm:px-6">
            <Link
              to="/"
              className="inline-flex items-center gap-2 text-base font-semibold text-slate-900 hover:text-blue-700"
            >
              <Flame className="h-5 w-5 text-orange-500" aria-hidden="true" />
              <span>GitHub Trending 追踪器</span>
            </Link>
            <nav aria-label="主导航" className="text-xs text-slate-500">
              <span>双 SQLite 零冲突 · 本地 AI 速览</span>
            </nav>
          </div>
        </header>

        <main className="mx-auto max-w-5xl px-4 py-6 sm:px-6">
          <Routes>
            <Route path="/" element={<TrendingList />} />
            <Route path="/repos/:owner/:repo" element={<RepoDetail />} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  );
}

export default App;
