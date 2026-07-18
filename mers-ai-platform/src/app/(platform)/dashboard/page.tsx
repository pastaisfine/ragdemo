"use client";

import dynamic from "next/dynamic";

const Dashboard = dynamic(
  () => import("@/views/Dashboard").then((mod) => ({ default: mod.Dashboard })),
  { ssr: false }
);

export default function DashboardPage() {
  return <Dashboard />;
}
