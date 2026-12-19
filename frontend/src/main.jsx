import React from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import Collect from './Collect';
import './styles.css';

// /collect is the phone page for recording the test set; everything else is the assistant.
const Page = window.location.pathname.replace(/\/$/, '') === '/collect' ? Collect : App;
createRoot(document.getElementById('root')).render(<React.StrictMode><Page /></React.StrictMode>);
