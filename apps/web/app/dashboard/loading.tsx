export default function DashboardLoading() {
  return (
    <div className="min-h-screen">
      {/* Header Skeleton */}
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-6 pb-2">
        <div className="glass-panel p-6 space-y-2.5">
          <div className="h-7 w-64 rounded-xl mony-shimmer" />
          <div className="h-4 w-48 rounded-lg mony-shimmer" />
        </div>
      </div>

      {/* Main Content Skeleton */}
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 space-y-6">
        {/* Hero / Summary Cards Skeleton */}
        <section className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
          {[...Array(4)].map((_, i) => (
            <div key={i} className="glass-card p-5 space-y-3">
              <div className="h-3.5 w-24 rounded mony-shimmer" />
              <div className="h-8 w-36 rounded-lg mony-shimmer" />
              <div className="h-3 w-28 rounded mony-shimmer" />
            </div>
          ))}
        </section>

        {/* Charts / Filters Skeleton */}
        <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="glass-card p-6 h-64 mony-shimmer rounded-2xl" />
          <div className="glass-card p-6 h-64 mony-shimmer rounded-2xl" />
        </section>

        {/* Transaction List Skeleton */}
        <section className="glass-card p-5 space-y-3">
          {[...Array(5)].map((_, i) => (
            <div key={i} className="h-14 rounded-xl mony-shimmer" />
          ))}
        </section>
      </div>
    </div>
  )
}
