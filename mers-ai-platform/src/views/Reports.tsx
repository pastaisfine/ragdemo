"use client";

import { FileSpreadsheet, Activity, Gavel, ShieldCheck, Download, Printer } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';

export function Reports() {
  return (
    <div className="p-8 bg-gray-50 min-h-[calc(100vh-64px)] overflow-y-auto">
      <div className="max-w-4xl mx-auto bg-white border border-black p-12 shadow-[8px_8px_0px_0px_rgba(0,0,0,1)]">
        
        {/* Report Header */}
        <div className="flex justify-between items-start border-b-2 border-black pb-8 mb-10">
          <div>
            <span className="bg-black text-white px-3 py-1 text-[10px] font-bold uppercase tracking-widest mb-4 inline-block">Official Record</span>
            <h1 className="font-sans text-4xl font-bold uppercase tracking-tighter mb-2">Post-Incident Report</h1>
            <p className="font-mono text-sm text-gray-500">CASE REF: MERS-2024-0892-A</p>
          </div>
          <div className="text-right">
            <p className="font-sans text-[10px] font-bold uppercase text-black">Date of Issue</p>
            <p className="font-mono text-sm mt-0.5">2024.05.22</p>
            <p className="font-sans text-[10px] font-bold uppercase text-black mt-5">Classification</p>
            <p className="font-mono text-sm font-bold text-red-600 mt-0.5">LEVEL 4 - CRITICAL</p>
          </div>
        </div>

        {/* Executive Summary Section */}
        <section className="mb-12">
          <div className="flex items-center gap-3 mb-8">
            <FileSpreadsheet className="w-6 h-6 text-black" strokeWidth={1.5} />
            <h3 className="font-sans text-xl font-bold uppercase tracking-tighter">01. Executive Summary</h3>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-8 mb-10">
            <div className="border-l-[3px] border-black pl-5">
              <p className="font-sans text-[10px] font-bold uppercase text-gray-500 mb-1">Incident Type</p>
              <p className="font-sans text-sm font-bold">Grid Failure Delta-9</p>
            </div>
            <div className="border-l-[3px] border-black pl-5">
              <p className="font-sans text-[10px] font-bold uppercase text-gray-500 mb-1">Duration</p>
              <p className="font-sans text-sm font-bold">42m 12s</p>
            </div>
            <div className="border-l-[3px] border-black pl-5">
              <p className="font-sans text-[10px] font-bold uppercase text-gray-500 mb-1">Status</p>
              <p className="font-sans text-sm font-bold text-red-600">CONTAINED</p>
            </div>
          </div>
          <p className="font-sans text-base text-black leading-relaxed border-t border-gray-200 pt-8">
            At 14:22:04 UTC, a cascading feedback loop was detected in the primary cooling array of Sector 7. The MERS-AI automated response protocol initiated Phase 1 containment within 1.4 seconds. This report details the mitigation strategies employed, the manual overrides authorized by Chief Engineer Aris Thorne, and the ultimate recovery of system equilibrium. No data loss occurred, though hardware degradation is estimated at 4.2%.
          </p>
        </section>

        {/* Visual Evidence Placeholder */}
        <section className="mb-12">
          <div className="w-full h-64 bg-gray-100 border border-black relative overflow-hidden group mix-blend-luminosity">
            <img 
              src="https://images.unsplash.com/photo-1620023412351-4f186c5148f3?auto=format&fit=crop&q=80&w=2938" 
              alt="Incident Visual Log" 
              className="w-full h-full object-cover grayscale contrast-125"
            />
            <div className="absolute bottom-0 left-0 right-0 bg-black text-white p-4 font-mono text-[10px] tracking-widest flex justify-between">
              <span>IMG_REF: SENSOR_ARRAY_DELTA_COLLAPSE</span>
              <span>TS: 14:22:15 UTC</span>
            </div>
          </div>
        </section>

        {/* Timeline Section */}
        <section className="mb-16">
          <div className="flex items-center gap-3 mb-8">
            <Activity className="w-6 h-6 text-black" strokeWidth={1.5} />
            <h3 className="font-sans text-xl font-bold uppercase tracking-tighter">02. Event Timeline</h3>
          </div>
          <div className="space-y-0 border-t border-gray-200">
            <div className="flex gap-8 border-b border-gray-200 py-6">
              <div className="w-24 shrink-0 font-mono text-sm text-black font-bold mt-1">14:22:04</div>
              <div className="flex-1">
                <h4 className="font-sans text-xs font-bold uppercase text-black mb-2">Anomaly Detected</h4>
                <p className="text-sm text-gray-700 leading-relaxed">Thermal variance exceeds ±15% threshold in Sector 7 Core.</p>
              </div>
            </div>
            <div className="flex gap-8 border-b border-gray-200 py-6">
              <div className="w-24 shrink-0 font-mono text-sm text-black font-bold mt-1">14:22:18</div>
              <div className="flex-1">
                <h4 className="font-sans text-xs font-bold uppercase text-black mb-2">AI Protocol 4-A</h4>
                <p className="text-sm text-gray-700 leading-relaxed">Automated coolant redirection initiated. Power grid load balanced to auxiliary buffers.</p>
              </div>
            </div>
            <div className="flex gap-8 border-b border-black py-6 bg-red-50/30 px-4 -mx-4">
              <div className="w-24 shrink-0 font-mono text-sm text-red-600 font-bold mt-1">14:25:50</div>
              <div className="flex-1">
                <h4 className="font-sans text-xs font-bold uppercase text-red-600 mb-2">Manual Override</h4>
                <p className="text-sm text-black font-bold leading-relaxed">Chief Engineer authorized bypass of safety valve 09 to prevent core breach.</p>
              </div>
            </div>
          </div>
        </section>

        {/* Decision Log Section */}
        <section className="mb-20">
          <div className="flex items-center gap-3 mb-8">
            <Gavel className="w-6 h-6 text-black" strokeWidth={1.5} />
            <h3 className="font-sans text-xl font-bold uppercase tracking-tighter">03. Decision Log</h3>
          </div>
          <div className="overflow-x-auto border border-black">
            <Table>
              <TableHeader className="bg-black">
                <TableRow className="hover:bg-black">
                  <TableHead className="text-white font-sans text-[10px] font-bold uppercase tracking-widest h-auto py-4">Decision ID</TableHead>
                  <TableHead className="text-white font-sans text-[10px] font-bold uppercase tracking-widest h-auto py-4">Actor</TableHead>
                  <TableHead className="text-white font-sans text-[10px] font-bold uppercase tracking-widest h-auto py-4">Action Taken</TableHead>
                  <TableHead className="text-white font-sans text-[10px] font-bold uppercase tracking-widest h-auto py-4">Outcome</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody className="font-mono text-xs">
                <TableRow>
                  <TableCell className="py-4">DEC-01</TableCell>
                  <TableCell className="py-4">MERS-AI</TableCell>
                  <TableCell className="py-4">Auto-Containment</TableCell>
                  <TableCell className="py-4 text-gray-600">SUCCESS</TableCell>
                </TableRow>
                <TableRow>
                  <TableCell className="py-4">DEC-02</TableCell>
                  <TableCell className="py-4">USER:A_THORNE</TableCell>
                  <TableCell className="py-4">Valve 09 Bypass</TableCell>
                  <TableCell className="py-4 font-bold">CRITICAL MITIGATION</TableCell>
                </TableRow>
                <TableRow>
                  <TableCell className="py-4">DEC-03</TableCell>
                  <TableCell className="py-4">MERS-AI</TableCell>
                  <TableCell className="py-4">Grid Resynchronization</TableCell>
                  <TableCell className="py-4 text-gray-600">STABLE</TableCell>
                </TableRow>
              </TableBody>
            </Table>
          </div>
        </section>

        {/* Sign-off */}
        <section className="flex justify-between items-end border-t-2 border-black pt-8">
          <div className="w-64">
            <p className="font-sans text-[10px] font-bold uppercase text-black mb-4">Reviewing Authority</p>
            <p className="font-sans text-base font-medium">Commander Elias Vance</p>
            <p className="font-sans text-xs text-gray-500 uppercase mt-1">Director of Operations</p>
          </div>
          <div className="text-right">
            <div className="mb-6 flex justify-end">
              <ShieldCheck className="w-16 h-16 text-gray-200" strokeWidth={1} />
            </div>
            <p className="font-mono text-[10px] text-gray-500 mb-1">DIGITALLY SIGNED AT 15:30:00 UTC</p>
            <p className="font-mono text-[10px] text-black font-bold">SHA-256: 8f92b...3c1e0</p>
          </div>
        </section>

      </div>

      <div className="max-w-4xl mx-auto mt-8 flex justify-end gap-4 pb-12">
        <Button variant="outline" className="rounded-none font-bold uppercase tracking-widest text-xs h-12 px-8">
          <Download className="w-4 h-4 mr-3" /> Download PDF
        </Button>
        <Button className="rounded-none font-bold uppercase tracking-widest text-xs h-12 px-8">
          <Printer className="w-4 h-4 mr-3" /> Print Report
        </Button>
      </div>

    </div>
  );
}
