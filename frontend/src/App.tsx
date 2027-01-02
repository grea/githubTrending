import { Bookmark, Flame, LayoutGrid } from "lucide-react";
import { BrowserRouter, Link, NavLink, Route, Routes } from "react-router-dom";
import { CategoryBrowse } from "./pages/CategoryBrowse";
import { CustomRepos } from "./pages/CustomRepos";
import { RepoDetail } from "./pages/RepoDetail";
import { TrendingList } from "./pages/TrendingList";

export function App() {
  return (
    <BrowserRouter>
      <div className="min-h-screen bg-slate-50 text-slate-900">
        <header className="sticky top-0 z-10 border-b border-slate-200 bg-white/95 backdrop-blur">
          <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
            <Link
              to="/"
              className="inline-flex items-center gap-2 text-base font-semibold text-slate-900 hover:text-blue-700"
            >
              <Flame className="h-5 w-5 text-orange-500" aria-hidden="true" />
              <span>GitHub Trending 追踪器</span>
            </Link>
            <nav aria-label="主导航" className="flex items-center gap-1.5">
              <NavLink
                to="/"
                end
                className={({ isActive }) =>
                  `inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition ${
                    isActive
                      ? "bg-slate-900 text-white"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                  }`
                }
              >
                <Flame className="h-4 w-4" aria-hidden="true" />
                <span>每日榜单</span>
              </NavLink>
              <NavLink
                to="/custom"
                className={({ isActive }) =>
                  `inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition ${
                    isActive
                      ? "bg-violet-600 text-white"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                  }`
                }
              >
                <Bookmark className="h-4 w-4" aria-hidden="true" />
                <span>手动收藏</span>
              </NavLink>
              <NavLink
                to="/categories"
                className={({ isActive }) =>
                  `inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition ${
                    isActive
                      ? "bg-indigo-600 text-white"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                  }`
                }
              >
                <LayoutGrid className="h-4 w-4" aria-hidden="true" />
                <span>分类浏览</span>
              </NavLink>
            </nav>
          </div>
        </header>

        <main className="mx-auto max-w-5xl px-4 py-6 sm:px-6">
          <Routes>
            <Route path="/" element={<TrendingList />} />
            <Route path="/custom" element={<CustomRepos />} />
            <Route path="/categories" element={<CategoryBrowse />} />
            <Route path="/repos/:owner/:repo" element={<RepoDetail />} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  );
}

export default App;
