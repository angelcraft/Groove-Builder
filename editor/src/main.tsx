import {createRoot} from 'react-dom/client';
import App from './App.tsx';
import './index.css';

createRoot(document.getElementById('root')!).render(<App />);

// Refresh the worker script from the server; never clear browser storage or
// reload the page automatically (an unsaved remix may be open).
if('serviceWorker' in navigator){
  void navigator.serviceWorker.getRegistrations().then(rs=>Promise.all(rs.map(r=>r.update()))).catch(()=>{});
}
