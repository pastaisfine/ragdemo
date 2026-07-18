import { useState } from 'react';
import { Layout } from './components/Layout';
import { Dashboard } from './views/Dashboard';
import { Reports } from './views/Reports';
import { Documentation } from './views/Documentation';

export default function App() {
  const [activeTab, setActiveTab] = useState('dashboard');
  return (
    <Layout activeTab={activeTab} setActiveTab={setActiveTab}>
      {activeTab === 'dashboard' && <Dashboard />}
      {activeTab === 'reports' && <Reports />}
      {activeTab === 'documentation' && <Documentation />}
    </Layout>
  );
}
