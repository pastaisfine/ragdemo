import type { Metadata } from "next";

import { VoiceConsole } from "@/components/voice/VoiceConsole";

export const metadata: Metadata = {
  title: "Voice Training Simulation | MERS-AI",
  description: "Run the MERS-AI voice training simulation.",
};

export default function VoicePage() {
  return <VoiceConsole />;
}
