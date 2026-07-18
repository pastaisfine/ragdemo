"use client";

import { Search, LogOut, LayoutDashboard, BarChart2, FileText, Menu } from 'lucide-react';
import { cn } from '../lib/utils';
import { useState, type ReactNode } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import Link from 'next/link';
import { usePathname } from 'next/navigation';

interface LayoutProps {
  children: ReactNode;
}

const NAV_ITEMS = [
  { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard, href: '/dashboard' },
  { id: 'reports', label: 'Reports', icon: BarChart2, href: '/reports' },
  { id: 'documentation', label: 'Documentation', icon: FileText, href: '/documentation' },
];

export function Layout({ children }: LayoutProps) {
  const [isSidebarOpen, setIsSidebarOpen] = useState(true);
  const pathname = usePathname();

  const activeTab = NAV_ITEMS.find((item) => pathname.startsWith(item.href))?.id ?? 'dashboard';

  return (
    <div className="min-h-screen flex flex-col bg-[#f8f9fa]">
      {/* Top Navigation Bar */}
      <header className="flex justify-between items-center w-full px-4 sm:px-8 sticky top-0 z-50 bg-white h-16 border-b border-black">
        <div className="flex items-center gap-8 h-full">
          <div className="flex items-center gap-4">
            <Button 
              variant="ghost"
              size="icon"
              onClick={() => setIsSidebarOpen(!isSidebarOpen)}
              aria-label={isSidebarOpen ? "Close navigation menu" : "Open navigation menu"}
              aria-expanded={isSidebarOpen}
              aria-controls="desktop-sidebar"
              className="hidden md:flex -ml-2 hover:bg-gray-100"
            >
              <Menu className="w-5 h-5" />
            </Button>
            <span className="font-sans text-2xl font-bold uppercase tracking-tighter">MERS-AI</span>
          </div>
          
          <nav className="hidden md:flex gap-6 items-center h-full">
            {NAV_ITEMS.map((item) => (
              <Link
                key={item.id}
                href={item.href}
                className={cn(
                  "font-sans text-sm h-full flex items-center px-4 transition-all duration-150",
                  activeTab === item.id 
                    ? "font-bold border-b-2 border-black text-black" 
                    : "text-gray-600 hover:bg-black hover:text-white"
                )}
              >
                {item.label}
              </Link>
            ))}
          </nav>
        </div>

        <div className="flex items-center gap-4">
          <div className="relative hidden lg:block">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500 w-4 h-4" />
            <Input 
              type="text" 
              placeholder="GLOBAL SEARCH..." 
              className="pl-10 pr-4 py-1.5 bg-white border border-black text-xs font-medium uppercase w-64 rounded-none h-9" 
            />
          </div>
          <form action="/auth/signout" method="post">
            <Button type="submit" variant="ghost" size="icon" title="Sign out" className="hover:bg-black hover:text-white rounded-none">
              <LogOut className="w-5 h-5" />
            </Button>
          </form>
        </div>
      </header>

      <div className="flex flex-1">
        {/* Side Navigation Bar */}
        {isSidebarOpen && (
          <aside id="desktop-sidebar" className="fixed left-0 top-16 h-[calc(100vh-64px)] w-64 hidden md:flex flex-col bg-white border-r border-black z-40">
            <div className="p-6 border-b border-gray-200">
              <h2 className="font-sans text-xl font-bold text-black">System Control</h2>
              <p className="font-sans text-xs text-gray-500 uppercase tracking-widest mt-1">V2.0.4-Stable</p>
            </div>
            
            <nav className="flex-1 overflow-y-auto py-4">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                return (
                  <Link
                    key={item.id}
                    href={item.href}
                    className={cn(
                      "w-full flex items-center justify-start px-6 py-4 gap-4 border-b border-gray-100 transition-colors duration-100",
                      activeTab === item.id
                        ? "bg-black text-white"
                        : "text-black hover:bg-gray-100"
                    )}
                  >
                    <Icon className="w-5 h-5" />
                    <span className="font-sans text-sm font-medium">{item.label}</span>
                  </Link>
                );
              })}
            </nav>
            
            <div className="p-4 bg-gray-50 border-t border-black">
              <div className="flex items-center gap-2 mb-2">
                <div className="w-2 h-2 bg-black rounded-full animate-pulse"></div>
                <span className="font-sans text-xs font-bold uppercase tracking-widest">Secure session</span>
              </div>
              <div className="font-mono text-xs text-black">Dispatcher access</div>
            </div>
          </aside>
        )}

        {/* Main Content Area */}
        <main className={cn(
          "flex-1 relative min-h-[calc(100vh-64px)] overflow-x-hidden pb-14 transition-all duration-300 md:pb-0",
          isSidebarOpen ? "md:ml-64" : "md:ml-0"
        )}>
          {children}
        </main>
      </div>
      <nav className="fixed inset-x-0 bottom-0 z-50 grid h-14 grid-cols-3 border-t border-black bg-white md:hidden">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <Link
              key={item.id}
              href={item.href}
              className={cn(
                "flex items-center justify-center gap-2 text-[10px] font-bold uppercase",
                activeTab === item.id ? "bg-black text-white" : "text-black"
              )}
            >
              <Icon className="size-4" />
              <span className="hidden min-[390px]:inline">{item.label}</span>
            </Link>
          );
        })}
      </nav>
    </div>
  );
}
