"use client";

import { LayoutDashboard, ArrowRight, BarChart2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Badge } from '@/components/ui/badge';

export function Documentation() {
  return (
    <div className="p-8 md:p-12 bg-[#f8f9fa] min-h-[calc(100vh-64px)] font-sans max-w-7xl mx-auto">
      <header className="mb-16">
        <h1 className="text-4xl font-bold uppercase tracking-tighter border-b-4 border-black inline-block pb-3 mb-6">Features &amp; Documentation</h1>
        <p className="text-lg text-gray-600 max-w-2xl leading-relaxed">
          A comprehensive guide to the MERS-AI ecosystem. Explore technical specifications, integration workflows, and operational protocols for emergency response management.
        </p>
      </header>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 mb-16">
        
        {/* Dashboard Section */}
        <section className="col-span-12 lg:col-span-8 bg-white border border-black p-8 md:p-10 flex flex-col gap-8">
          <div className="flex justify-between items-start">
            <div>
              <LayoutDashboard className="w-10 h-10 mb-4 stroke-[1.5]" />
              <h2 className="text-2xl font-bold uppercase tracking-tight">Mission Control Dashboard</h2>
            </div>
            <span className="bg-black text-white px-4 py-1.5 font-mono text-xs font-bold tracking-widest">MODULE 01</span>
          </div>
          <div className="grid md:grid-cols-2 gap-10 mt-2">
            <div className="space-y-6">
              <h3 className="text-sm font-bold border-l-4 border-black pl-4 uppercase">Real-time Telemetry</h3>
              <p className="text-sm text-gray-600 leading-relaxed">
                The primary interface for monitoring live emergency response data. Features high-frequency updates from field units and automated situational awareness algorithms.
              </p>
              <ul className="space-y-3 font-mono text-xs mt-4">
                <li className="flex items-center gap-3"><span className="w-1.5 h-1.5 bg-black"></span> Resource Allocation Tracking</li>
                <li className="flex items-center gap-3"><span className="w-1.5 h-1.5 bg-black"></span> Dynamic Incident Mapping</li>
                <li className="flex items-center gap-3"><span className="w-1.5 h-1.5 bg-black"></span> Multi-agency Data Silo Integration</li>
              </ul>
            </div>
            <div className="bg-gray-100 p-1 border border-black h-full min-h-[200px] relative">
              <img 
                src="https://images.unsplash.com/photo-1551288049-bebda4e38f71?auto=format&fit=crop&q=80&w=2670" 
                alt="Dashboard UI" 
                className="w-full h-full object-cover grayscale opacity-80"
              />
            </div>
          </div>
        </section>

        {/* Quick Links */}
        <section className="col-span-12 lg:col-span-4 bg-black text-white p-8 md:p-10 flex flex-col justify-between">
          <div>
            <h2 className="text-xl font-bold uppercase tracking-tight mb-8">Support Assets</h2>
            <nav className="flex flex-col gap-5">
              {['API Documentation', 'System Architecture', 'Incident Protocols', 'Training Manuals'].map((item) => (
                <a key={item} href="#" className="group flex justify-between items-center border-b border-white/20 pb-3 hover:border-white transition-colors">
                  <span className="text-sm font-medium">{item}</span>
                  <ArrowRight className="w-4 h-4 transform group-hover:translate-x-1 transition-transform" />
                </a>
              ))}
            </nav>
          </div>
          <div className="mt-16">
            <p className="font-mono text-[10px] text-gray-400 mb-6 leading-relaxed">FOR IMMEDIATE TECHNICAL ASSISTANCE CONTACT THE 24/7 COMMAND CENTER.</p>
            <Button variant="outline" className="w-full bg-white text-black py-6 text-sm font-bold uppercase tracking-widest hover:bg-gray-200 hover:text-black transition-colors rounded-none">
              Request Support
            </Button>
          </div>
        </section>

        {/* Reports Module */}
        <section className="col-span-12 lg:col-span-12 bg-white border border-black p-8 md:p-10">
          <div className="flex items-center gap-4 mb-10">
            <BarChart2 className="w-8 h-8 stroke-[1.5]" />
            <h2 className="text-xl font-bold uppercase tracking-tight">Post-Incident Analytics</h2>
          </div>
          <div className="space-y-8">
            {[
              { id: '01', title: 'Automated Debriefs', desc: 'AI-generated summaries of mission performance, highlighting key decision points and efficiency bottlenecks.' },
              { id: '02', title: 'Efficiency Scoring', desc: 'Quantitative metrics applied to response times and resource utilization against historical benchmarks.' },
              { id: '03', title: 'Compliance Auditing', desc: 'Verify adherence to federal and local emergency protocols with immutable ledger logging.' }
            ].map((item, idx) => (
              <div key={item.id} className={`flex items-start gap-6 ${idx !== 2 ? 'pb-8 border-b border-gray-100' : ''}`}>
                <span className="text-5xl font-bold font-sans text-gray-200 leading-none">{item.id}</span>
                <div>
                  <h3 className="text-sm font-bold uppercase mb-2">{item.title}</h3>
                  <p className="text-sm text-gray-600 leading-relaxed">{item.desc}</p>
                </div>
              </div>
            ))}
          </div>
        </section>
      </div>
      
      {/* Version History Table */}
      <section className="bg-white border border-black mb-16">
        <div className="bg-black text-white px-8 py-5 flex justify-between items-center">
          <h2 className="font-sans text-sm font-bold uppercase tracking-widest">Version History &amp; Patch Notes</h2>
          <span className="font-mono text-xs text-gray-400">UPDATED: 2023.10.24</span>
        </div>
        <div className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow className="border-b border-black">
                {['Version', 'Date', 'Module', 'Changeset', 'Status'].map((h) => (
                  <TableHead key={h} className="px-8 py-5 font-mono text-xs uppercase bg-gray-50 font-medium tracking-wider h-auto text-black">{h}</TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody className="font-mono text-xs">
              <TableRow className="border-b border-gray-100">
                <TableCell className="px-8 py-5">V2.0.4</TableCell>
                <TableCell className="px-8 py-5">OCT 24, 2023</TableCell>
                <TableCell className="px-8 py-5">CORE_SIM</TableCell>
                <TableCell className="px-8 py-5">Optimized pathfinding for urban flood scenarios.</TableCell>
                <TableCell className="px-8 py-5"><Badge variant="outline" className="border-black font-bold tracking-widest rounded-none">STABLE</Badge></TableCell>
              </TableRow>
              <TableRow className="border-b border-gray-100 bg-gray-50/50">
                <TableCell className="px-8 py-5">V2.0.3</TableCell>
                <TableCell className="px-8 py-5">OCT 12, 2023</TableCell>
                <TableCell className="px-8 py-5">DASH_UI</TableCell>
                <TableCell className="px-8 py-5">Refactored high-density telemetry rendering engine.</TableCell>
                <TableCell className="px-8 py-5"><Badge variant="outline" className="border-gray-300 text-gray-500 font-bold tracking-widest rounded-none">LEGACY</Badge></TableCell>
              </TableRow>
              <TableRow>
                <TableCell className="px-8 py-5">V2.0.2</TableCell>
                <TableCell className="px-8 py-5">SEP 28, 2023</TableCell>
                <TableCell className="px-8 py-5">DATA_HUB</TableCell>
                <TableCell className="px-8 py-5">Increased API throughput for satellite downlink.</TableCell>
                <TableCell className="px-8 py-5"><Badge variant="outline" className="border-gray-300 text-gray-500 font-bold tracking-widest rounded-none">LEGACY</Badge></TableCell>
              </TableRow>
            </TableBody>
          </Table>
        </div>
      </section>

    </div>
  );
}
